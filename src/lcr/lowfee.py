"""Fourth paper account: low-fee copy of the stricter picks (simulated only).

From the real-fills backtest: the picked traders' positions carry an edge, but at
~0.1% per trade the fees eat it. This account tests the cheaper route:

* Picks: curve-only skill filters, stricter version (90-day return >= 20%, drawdown
  <= 10%, PnL up), top 25 by Sharpe. Refreshed by the daily run.
* Sizing: each trader is scaled by their own usual book size (30-day median of their
  total position value, rebuilt from fills), not by account value, which jumps with
  deposits and withdrawals. A trader at their normal size = 1x of their slice.
  Anyone running more than `lev_cap` times their usual size is skipped.
* Target per market = score-weighted blend x `copy_mult`, total capped at `max_gross`.
* Adjusts every `rebalance_hours` (4h), only markets more than `band` off target.
* Costs: Hyperliquid's own taker fee (0.045%) plus each market's order-book cost.
"""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import backtest as bt
from . import liquidity, scoring, skill

log = logging.getLogger("lcr.lowfee")
H, DAY = 3_600_000, 86_400_000

SCHEMA = """
CREATE TABLE IF NOT EXISTS lf_watch (
    asof_ms INTEGER NOT NULL, address TEXT NOT NULL, score REAL, typical REAL,
    ret90 REAL, dd90 REAL, sharpe REAL, PRIMARY KEY (asof_ms, address)
);
CREATE TABLE IF NOT EXISTS lf_holdings (
    coin TEXT PRIMARY KEY, size REAL NOT NULL, last_px REAL NOT NULL, last_ms INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS lf_equity (
    ts_ms INTEGER PRIMARY KEY, equity REAL, gross REAL, net REAL, positions INTEGER
);
CREATE TABLE IF NOT EXISTS lf_trades (
    ts_ms INTEGER NOT NULL, coin TEXT NOT NULL, size_change REAL, px REAL, notional REAL, cost REAL,
    target_weight REAL
);
CREATE TABLE IF NOT EXISTS lf_meta (key TEXT PRIMARY KEY, value REAL);
"""


@dataclass(frozen=True)
class LowFeeRules:
    starting_equity: float = 500.0
    top_n: int = 25
    min_return: float = 0.20
    max_drawdown: float = 0.10
    lev_cap: float = 3.0           # skip a trader whose book is > 3x their usual size
    copy_mult: float = 1.0
    max_gross: float = 3.0
    band: float = 0.03
    rebalance_hours: int = 4
    typical_days: int = 30
    fee: float = 0.00045           # Hyperliquid base taker fee
    slippage: float = 0.0005       # fallback when a market has no order-book snapshot


def connect(conn):
    conn.executescript(SCHEMA)
    return conn


def _meta(conn, key, default=None):
    r = conn.execute("SELECT value FROM lf_meta WHERE key=?", (key,)).fetchone()
    return r[0] if r else default


def _set_meta(conn, key, value):
    conn.execute("INSERT OR REPLACE INTO lf_meta VALUES (?,?)", (key, value))


def typical_sizes(db_path: str, addresses: list[str], now_ms: int, days: int = 30,
                  every_hours: int = 4) -> pd.Series:
    """Median total position value over the past `days`, sampled every few hours, rebuilt from fills."""
    if not addresses:
        return pd.Series(dtype=float)
    con = sqlite3.connect(db_path)
    q = ",".join("?" * len(addresses))
    fills = pd.read_sql(f"SELECT address, time_ms, coin, side, px, sz, start_position FROM fills "
                        f"WHERE address IN ({q}) AND time_ms >= ? AND time_ms <= ?", con,
                        params=(*addresses, now_ms - days * DAY, now_ms))
    allpx = pd.read_sql("SELECT time_ms, coin, px FROM fills WHERE time_ms >= ?", con,
                        params=(now_ms - days * DAY,))
    last_run = con.execute("SELECT MAX(run_id) FROM runs").fetchone()[0]
    snap = pd.read_sql(f"SELECT address, coin, szi FROM position_snapshots WHERE run_id = ? AND address IN ({q})",
                       con, params=(last_run, *addresses))
    con.close()
    if fills.empty and snap.empty:
        return pd.Series(dtype=float)
    t0 = now_ms - days * DAY
    book, _ = bt.build_book(fills, snap, t0=t0)
    prices = bt.hourly_fill_prices(allpx) if len(allpx) else pd.DataFrame()
    out = {}
    for a in addresses:
        vals = []
        for t in range(t0 + every_hours * H, now_ms, every_hours * H):
            pos = book.at([a], t)
            if pos.empty or prices.empty:
                vals.append(0.0)
                continue
            i = prices.index.searchsorted(t, side="right") - 1
            px = prices.iloc[i] if i >= 0 else pd.Series(dtype=float)
            vals.append(float((pos.szi.abs() * pos.coin.map(px)).fillna(0).sum()))
        v = np.array(vals)
        if (v > 0).sum() >= 10:
            out[a] = float(np.median(v[v > 0]))
    return pd.Series(out, dtype=float)


def pick(db_path: str, now_ms: int, rules: LowFeeRules = LowFeeRules()) -> pd.DataFrame:
    """Today's stricter picks with their usual book size. Curve-only, past data only."""
    wallets = skill.load(db_path)
    f = skill.features(wallets, now_ms, skill.Test(min_return=rules.min_return, max_drawdown=rules.max_drawdown))
    p = f[(f.ret >= rules.min_return) & (f.dd <= rules.max_drawdown) & (f.pnl > 0)]
    p = p.sort_values("sharpe", ascending=False).head(rules.top_n * 2)
    typ = typical_sizes(db_path, list(p.address), now_ms, rules.typical_days)
    p = p.assign(typical=p.address.map(typ)).dropna(subset=["typical"])
    p = p[p.typical > 0].head(rules.top_n)
    p["score"] = p.sharpe.rank(pct=True) * 100
    return p[["address", "score", "typical", "ret", "dd", "sharpe"]].reset_index(drop=True)


def save_watch(conn, picks: pd.DataFrame, now_ms: int) -> None:
    connect(conn)
    conn.executemany("INSERT OR REPLACE INTO lf_watch VALUES (?,?,?,?,?,?,?)",
                     [(now_ms, r.address, float(r.score), float(r.typical), float(r.ret), float(r.dd),
                       float(r.sharpe)) for r in picks.itertuples()])
    conn.commit()


def watchlist(conn) -> pd.DataFrame:
    connect(conn)
    return pd.read_sql("SELECT * FROM lf_watch WHERE asof_ms = (SELECT MAX(asof_ms) FROM lf_watch) "
                       "ORDER BY score DESC", conn)


def targets(watch: pd.DataFrame, positions: pd.DataFrame, rules: LowFeeRules) -> pd.Series:
    p = positions[(positions.szi != 0) & ~positions.coin.isin(scoring.EXCLUDED_COINS)].copy()
    p["value"] = np.sign(p.szi) * p.position_value.abs()
    chosen = []
    for r in watch.itertuples():
        mine = p[p.address == r.address]
        if r.typical <= 0 or mine.value.abs().sum() / r.typical > rules.lev_cap:
            continue
        chosen.append((r.address, r.typical, (r.score if not pd.isna(r.score) else 0) + 1))
    if not chosen:
        return pd.Series(dtype=float)
    # Weights over the whole watchlist: a skipped trader's slice stays in cash, not piled on the rest.
    tot = float((watch.score.fillna(0) + 1).sum())
    t: dict[str, float] = {}
    for a, typ, w in chosen:
        for coin, v in zip(p.loc[p.address == a, "coin"], p.loc[p.address == a, "value"]):
            t[coin] = t.get(coin, 0.0) + (w / tot) * v / typ * rules.copy_mult
    s = pd.Series(t, dtype=float)
    g = s.abs().sum()
    if g > rules.max_gross:
        s *= rules.max_gross / g
    return s[s != 0]


def holdings(conn) -> pd.DataFrame:
    return pd.read_sql("SELECT * FROM lf_holdings", conn)


def mark(conn, client, marks, now_ms, rules) -> float:
    eq = _meta(conn, "equity", rules.starting_equity)
    for h in holdings(conn).itertuples():
        px = marks.get(h.coin)
        if px is None:
            continue
        eq += h.size * (px - h.last_px)
        try:
            for f in client.funding_history(h.coin, int(h.last_ms) + 1, now_ms):
                eq -= h.size * px * float(f["fundingRate"])
        except Exception as e:
            log.warning("funding %s failed: %s", h.coin, e)
        conn.execute("UPDATE lf_holdings SET last_px=?, last_ms=? WHERE coin=?", (px, now_ms, h.coin))
    _set_meta(conn, "equity", eq)
    return eq


def rebalance(conn, target: pd.Series, marks, now_ms, rules) -> list[tuple]:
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
        if tgt == 0:
            conn.execute("DELETE FROM lf_holdings WHERE coin=?", (coin,))
        else:
            conn.execute("INSERT OR REPLACE INTO lf_holdings VALUES (?,?,?,?)", (coin, tgt / px, px, now_ms))
        trades.append((now_ms, coin, (tgt - cur) / px, px, diff, cost, float(target.get(coin, 0.0))))
    conn.executemany("INSERT INTO lf_trades VALUES (?,?,?,?,?,?,?)", trades)
    _set_meta(conn, "equity", eq)
    _set_meta(conn, "last_rebalance_ms", now_ms)
    return trades


def due(conn, now_ms: int, rules: LowFeeRules = LowFeeRules()) -> bool:
    connect(conn)
    return now_ms - _meta(conn, "last_rebalance_ms", 0) >= rules.rebalance_hours * H - 2 * 60_000


def cycle(conn, client, marks, now_ms, positions: pd.DataFrame | None = None,
          rules: LowFeeRules = LowFeeRules()) -> dict:
    """Mark every call; rebalance when positions are given (the caller passes them when due)."""
    connect(conn)
    eq = mark(conn, client, marks, now_ms, rules)
    trades = []
    if positions is not None:
        w = watchlist(conn)
        if len(w):
            trades = rebalance(conn, targets(w, positions, rules), marks, now_ms, rules)
            eq = _meta(conn, "equity", eq)
    h = holdings(conn)
    val = h["size"] * h.coin.map(marks).fillna(h.last_px) if len(h) else pd.Series(dtype=float)
    gross = float(val.abs().sum() / eq) if eq > 0 else 0.0
    net = float(val.sum() / eq) if eq > 0 else 0.0
    conn.execute("INSERT OR REPLACE INTO lf_equity VALUES (?,?,?,?,?)", (now_ms, eq, gross, net, len(h)))
    conn.commit()
    return {"equity": round(eq, 2), "positions": len(h), "gross": round(gross, 2), "trades": len(trades)}


def load(conn) -> dict[str, pd.DataFrame]:
    connect(conn)
    q = lambda s: pd.read_sql(s, conn)
    return {"holdings": holdings(conn), "equity": q("SELECT * FROM lf_equity ORDER BY ts_ms"),
            "trades": q("SELECT * FROM lf_trades ORDER BY ts_ms"), "watch": watchlist(conn)}
