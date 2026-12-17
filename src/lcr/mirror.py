"""Second paper account: mirror the top traders' portfolios (simulated only).

Found in the overnight strategy research (scripts/mirror.py): instead of waiting for
several traders to agree, hold a scaled-down blend of what the top traders hold.
It was the only approach that made money in both halves of the 158-day backtest.

Each day the target position in every market, as a share of our equity, is the
score-weighted average of the watchlisted traders' own exposure (their position
value / their account value), times `copy_mult`, with total exposure capped at
`max_gross`. A market is only traded when it is more than `band` of equity away
from target. Between rebalances the account is marked to market and charged
funding every time the checker runs.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import liquidity, scoring

log = logging.getLogger("lcr.mirror")
DAY_MS = 86_400_000

SCHEMA = """
CREATE TABLE IF NOT EXISTS mirror_holdings (
    coin TEXT PRIMARY KEY, size REAL NOT NULL, last_px REAL NOT NULL, last_ms INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS mirror_equity (
    ts_ms INTEGER PRIMARY KEY, equity REAL, gross REAL, net REAL, positions INTEGER
);
CREATE TABLE IF NOT EXISTS mirror_trades (
    ts_ms INTEGER NOT NULL, coin TEXT NOT NULL, size_change REAL, px REAL, notional REAL, cost REAL,
    target_weight REAL
);
CREATE TABLE IF NOT EXISTS mirror_meta (key TEXT PRIMARY KEY, value REAL);
"""


@dataclass(frozen=True)
class MirrorRules:
    starting_equity: float = 500.0
    top_n: int = 25
    lev_cap: float = 7.0          # skip traders running more than this
    copy_mult: float = 0.5        # half their exposure...
    max_gross: float = 3.0        # ...and never more than 3x in total
    band: float = 0.15            # trade a market only when off target by > 15% of equity
    rebalance_hours: int = 24
    fee: float = 0.00095
    slippage: float = 0.0005


def connect(conn):
    conn.executescript(SCHEMA)
    return conn


def _meta(conn, key, default=None):
    r = conn.execute("SELECT value FROM mirror_meta WHERE key=?", (key,)).fetchone()
    return r[0] if r else default


def _set_meta(conn, key, value):
    conn.execute("INSERT OR REPLACE INTO mirror_meta VALUES (?,?)", (key, value))


def targets(watch: pd.DataFrame, positions: pd.DataFrame, accounts: pd.Series,
            rules: MirrorRules) -> pd.Series:
    """Target weight per market (signed share of our equity).
    watch: address, score (best first); positions: address, coin, szi, position_value;
    accounts: account value per address."""
    p = positions[(positions.szi != 0) & ~positions.coin.isin(scoring.EXCLUDED_COINS)].copy()
    p["exposure"] = np.sign(p.szi) * p.position_value.abs()
    chosen, w = [], []
    for r in watch.itertuples():
        av = accounts.get(r.address, np.nan)
        if not av or np.isnan(av) or av <= 0:
            continue
        lev = p.loc[p.address == r.address, "exposure"].abs().sum() / av
        if lev > rules.lev_cap:
            continue
        chosen.append(r.address)
        w.append((r.score if not pd.isna(r.score) else 0) + 1)
        if len(chosen) == rules.top_n:
            break
    if not chosen:
        return pd.Series(dtype=float)
    w = pd.Series(w, index=chosen) / sum(w)
    p = p[p.address.isin(chosen)]
    p["w"] = p.address.map(w) * p.exposure / p.address.map(accounts)
    t = p.groupby("coin").w.sum() * rules.copy_mult
    gross = t.abs().sum()
    if gross > rules.max_gross:
        t *= rules.max_gross / gross
    return t[t != 0]


def holdings(conn) -> pd.DataFrame:
    return pd.read_sql("SELECT * FROM mirror_holdings", conn)


def mark(conn, client, marks: dict[str, float], now_ms: int, rules: MirrorRules) -> float:
    """Mark holdings to market and settle funding since the last mark. Returns equity."""
    eq = _meta(conn, "equity", rules.starting_equity)
    for h in holdings(conn).itertuples():
        px = marks.get(h.coin)
        if px is None:
            continue
        eq += h.size * (px - h.last_px)
        try:
            for f in client.funding_history(h.coin, int(h.last_ms) + 1, now_ms):
                eq -= h.size * px * float(f["fundingRate"])     # longs pay positive funding
        except Exception as e:
            log.warning("funding %s failed: %s", h.coin, e)
        conn.execute("UPDATE mirror_holdings SET last_px=?, last_ms=? WHERE coin=?", (px, now_ms, h.coin))
    _set_meta(conn, "equity", eq)
    return eq


def rebalance(conn, target: pd.Series, marks: dict[str, float], now_ms: int, rules: MirrorRules) -> list[tuple]:
    eq = _meta(conn, "equity", rules.starting_equity)
    held = holdings(conn).set_index("coin")
    trades = []
    for coin in sorted(set(target.index) | set(held.index)):
        px = marks.get(coin)
        if px is None:
            continue
        cur = float(held["size"].get(coin, 0.0)) * px
        tgt = float(target.get(coin, 0.0)) * eq
        diff = tgt - cur
        if abs(diff) <= rules.band * eq and not (tgt == 0 and cur != 0):
            continue
        cost = abs(diff) * (rules.fee + liquidity.rate_for(conn, coin, abs(diff), rules.slippage))
        eq -= cost
        new_size = tgt / px
        if new_size == 0:
            conn.execute("DELETE FROM mirror_holdings WHERE coin=?", (coin,))
        else:
            conn.execute("INSERT OR REPLACE INTO mirror_holdings VALUES (?,?,?,?)", (coin, new_size, px, now_ms))
        trades.append((now_ms, coin, new_size - cur / px, px, diff, cost, float(target.get(coin, 0.0))))
    conn.executemany("INSERT INTO mirror_trades VALUES (?,?,?,?,?,?,?)", trades)
    _set_meta(conn, "equity", eq)
    _set_meta(conn, "last_rebalance_ms", now_ms)
    return trades


def cycle(conn, client, marks: dict[str, float], now_ms: int, rules: MirrorRules = MirrorRules(),
          watch: pd.DataFrame | None = None, positions: pd.DataFrame | None = None,
          accounts: pd.Series | None = None, force_rebalance: bool = False) -> dict:
    connect(conn)
    eq = mark(conn, client, marks, now_ms, rules)
    last = _meta(conn, "last_rebalance_ms", 0)
    trades = []
    due = force_rebalance or now_ms - last >= rules.rebalance_hours * 3_600_000 - 15 * 60_000
    if due and watch is not None and positions is not None and accounts is not None:
        trades = rebalance(conn, targets(watch, positions, accounts, rules), marks, now_ms, rules)
        eq = _meta(conn, "equity", eq)
    h = holdings(conn)
    gross = float((h["size"].abs() * h.coin.map(marks)).sum() / eq) if len(h) and eq > 0 else 0.0
    net = float((h["size"] * h.coin.map(marks)).sum() / eq) if len(h) and eq > 0 else 0.0
    conn.execute("INSERT OR REPLACE INTO mirror_equity VALUES (?,?,?,?,?)", (now_ms, eq, gross, net, len(h)))
    conn.commit()
    return {"equity": round(eq, 2), "positions": len(h), "gross": round(gross, 2), "trades": len(trades)}


def load(conn) -> dict[str, pd.DataFrame]:
    connect(conn)
    return {"holdings": holdings(conn),
            "equity": pd.read_sql("SELECT * FROM mirror_equity ORDER BY ts_ms", conn),
            "trades": pd.read_sql("SELECT * FROM mirror_trades ORDER BY ts_ms", conn)}
