"""Third paper account: copy the top traders NEW trades within a minute (simulated only).

The mirror (Account 2) adopts whatever the traders already hold at our own, later
price. This account never adopts old positions. When we start watching a trader we
note what they hold and leave it alone; from then on, at every check (each minute):

* they open a position (or flip sides)  -> we open the same side, sized to our budget
* they add to a position                -> we add the same share
* they cut a position                   -> we cut ours by the same fraction
* they close                            -> we close
* they leave the watchlist              -> we close what we copied from them

Each trader gets an equal slice of our equity (1/top_n). Inside a slice we match
their exposure: if they put 2x their account into ETH, we put 2x our slice into ETH.
Total exposure is capped at `max_gross`; adds that would break the cap are scaled
down. Fills are at the mark price at the check plus that market's order-book cost and fees, so the
up-to-15-minute delay is paid in full.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import liquidity, scoring

log = logging.getLogger("lcr.copier")

SCHEMA = """
CREATE TABLE IF NOT EXISTS copy_sleeves (
    address TEXT NOT NULL, coin TEXT NOT NULL,
    their_size REAL NOT NULL,   -- their position at the last check
    our_size REAL NOT NULL,     -- what we hold because of them
    PRIMARY KEY (address, coin)
);
CREATE TABLE IF NOT EXISTS copy_traders (address TEXT PRIMARY KEY, since_ms INTEGER);
CREATE TABLE IF NOT EXISTS copy_holdings (
    coin TEXT PRIMARY KEY, size REAL NOT NULL, last_px REAL NOT NULL, last_ms INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS copy_equity (
    ts_ms INTEGER PRIMARY KEY, equity REAL, gross REAL, net REAL, positions INTEGER, traders INTEGER
);
CREATE TABLE IF NOT EXISTS copy_events (
    ts_ms INTEGER NOT NULL, address TEXT NOT NULL, coin TEXT NOT NULL, kind TEXT NOT NULL,
    their_before REAL, their_after REAL, our_before REAL, our_after REAL, px REAL
);
CREATE TABLE IF NOT EXISTS copy_trades (
    ts_ms INTEGER NOT NULL, coin TEXT NOT NULL, size_change REAL, px REAL, notional REAL, cost REAL
);
CREATE TABLE IF NOT EXISTS copy_meta (key TEXT PRIMARY KEY, value REAL);
"""


@dataclass(frozen=True)
class CopyRules:
    starting_equity: float = 500.0
    top_n: int = 25
    lev_cap: float = 7.0          # don't copy new adds from traders above this
    copy_mult: float = 1.0        # match their exposure inside our slice
    max_gross: float = 3.0
    min_change: float = 0.02      # ignore their size changes under 2% of the position
    min_trade_usd: float = 1.0
    fee: float = 0.00045           # Hyperliquid taker fee (was 0.095% Liquid-style until 2026-12-18 20:20 UTC)
    slippage: float = 0.0005


def connect(conn):
    conn.executescript(SCHEMA)
    return conn


def _meta(conn, key, default=None):
    r = conn.execute("SELECT value FROM copy_meta WHERE key=?", (key,)).fetchone()
    return r[0] if r else default


def _set_meta(conn, key, value):
    conn.execute("INSERT OR REPLACE INTO copy_meta VALUES (?,?)", (key, value))


def holdings(conn) -> pd.DataFrame:
    return pd.read_sql("SELECT * FROM copy_holdings", conn)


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
        conn.execute("UPDATE copy_holdings SET last_px=?, last_ms=? WHERE coin=?", (px, now_ms, h.coin))
    _set_meta(conn, "equity", eq)
    return eq


def update_sleeves(conn, watch: list[str], positions: pd.DataFrame, accounts: pd.Series, lev: pd.Series,
                   marks: dict[str, float], eq: float, now_ms: int, rules: CopyRules) -> list[tuple]:
    """Apply each watched trader's changes since the last check to what we hold for them."""
    sl = pd.read_sql("SELECT * FROM copy_sleeves", conn)
    known = {r[0] for r in conn.execute("SELECT address FROM copy_traders")}
    pos = positions[(positions.szi != 0) & ~positions.coin.isin(scoring.EXCLUDED_COINS)]
    now_size = {(a, c): s for a, c, s in zip(pos.address, pos.coin, pos.szi)}
    events = []

    def gross_after(extra_usd: float) -> float:
        tot = sum(abs(s) * marks.get(c, 0.0) for (c, s) in
                  conn.execute("SELECT coin, SUM(our_size) FROM copy_sleeves GROUP BY coin"))
        return (tot + extra_usd) / eq if eq > 0 else np.inf

    # traders who left the watchlist: close what we copied from them
    for a in known - set(watch):
        for coin, our in conn.execute("SELECT coin, our_size FROM copy_sleeves WHERE address=?", (a,)).fetchall():
            if our:
                events.append((now_ms, a, coin, "left watchlist", None, None, our, 0.0, marks.get(coin)))
        conn.execute("DELETE FROM copy_sleeves WHERE address=?", (a,))
        conn.execute("DELETE FROM copy_traders WHERE address=?", (a,))

    for a in watch:
        their_now = {c: s for (aa, c), s in now_size.items() if aa == a}
        if a not in accounts.index and a not in known:
            continue   # couldn't read them this time
        if a not in known:
            # first sight: remember what they hold, copy nothing of it
            conn.execute("INSERT OR REPLACE INTO copy_traders VALUES (?,?)", (a, now_ms))
            conn.executemany("INSERT OR REPLACE INTO copy_sleeves VALUES (?,?,?,0)",
                             [(a, c, s) for c, s in their_now.items()])
            continue
        if a not in accounts.index:
            continue   # read failed this time: leave as is
        av = float(accounts.get(a, 0.0))
        rows = sl[sl.address == a].set_index("coin")
        slice_usd = eq / rules.top_n * rules.copy_mult
        too_levered = float(lev.get(a, 0.0)) > rules.lev_cap
        for coin in sorted(set(their_now) | set(rows.index)):
            s0 = float(rows.their_size.get(coin, 0.0)) if coin in rows.index else 0.0
            our0 = float(rows.our_size.get(coin, 0.0)) if coin in rows.index else 0.0
            s1 = float(their_now.get(coin, 0.0))
            px = marks.get(coin)
            our1, kind = our0, None
            if s1 == 0 and s0 != 0:
                our1, kind = 0.0, "closed"
            elif s1 != 0 and (s0 == 0 or np.sign(s1) != np.sign(s0)):
                kind = "opened" if s0 == 0 else "flipped"
                our1 = 0.0
                if px and av > 0 and not too_levered:
                    our1 = s1 * (slice_usd / av)              # their units scaled to our slice
            elif abs(s1) > abs(s0) * (1 + rules.min_change):
                kind = "added"
                if px and av > 0 and not too_levered:
                    our1 = our0 + (s1 - s0) * (slice_usd / av)
            elif abs(s1) < abs(s0) * (1 - rules.min_change):
                kind = "cut"
                our1 = our0 * s1 / s0
            if kind in ("opened", "flipped", "added") and px and our1 != our0:
                add_usd = (abs(our1) - abs(our0)) * px
                g = gross_after(add_usd if add_usd > 0 else 0.0)
                if g > rules.max_gross and add_usd > 0:
                    room = max(0.0, rules.max_gross * eq - (g * eq - add_usd))
                    our1 = np.sign(our1) * (abs(our0) + room / px) if np.sign(our1) == np.sign(our0) or our0 == 0 \
                        else np.sign(our1) * room / px
                    kind += " (capped)"
            if kind is None:
                continue
            if abs(s1 - s0) > 0 or our1 != our0:
                events.append((now_ms, a, coin, kind, s0, s1, our0, our1, px))
            if s1 == 0 and our1 == 0:
                conn.execute("DELETE FROM copy_sleeves WHERE address=? AND coin=?", (a, coin))
            else:
                conn.execute("INSERT OR REPLACE INTO copy_sleeves VALUES (?,?,?,?)", (a, coin, s1, our1))
    conn.executemany("INSERT INTO copy_events VALUES (?,?,?,?,?,?,?,?,?)", events)
    return events


def execute(conn, marks, now_ms, rules) -> list[tuple]:
    """Trade holdings to the sum of all sleeves."""
    eq = _meta(conn, "equity", rules.starting_equity)
    want = dict(conn.execute("SELECT coin, SUM(our_size) FROM copy_sleeves GROUP BY coin"))
    held = dict(conn.execute("SELECT coin, size FROM copy_holdings"))
    trades = []
    for coin in sorted(set(want) | set(held)):
        px = marks.get(coin)
        if px is None:
            continue
        d = float(want.get(coin, 0.0) or 0.0) - float(held.get(coin, 0.0))
        target = float(want.get(coin, 0.0) or 0.0)
        if abs(d) * px < rules.min_trade_usd and not (target == 0 and coin in held):
            continue
        cost = abs(d) * px * (rules.fee + liquidity.rate_for(conn, coin, abs(d) * px, rules.slippage))
        eq -= cost
        if abs(target) * px < 0.01:
            conn.execute("DELETE FROM copy_holdings WHERE coin=?", (coin,))
        else:
            conn.execute("INSERT OR REPLACE INTO copy_holdings VALUES (?,?,?,?)", (coin, target, px, now_ms))
        trades.append((now_ms, coin, d, px, d * px, cost))
    conn.executemany("INSERT INTO copy_trades VALUES (?,?,?,?,?,?)", trades)
    _set_meta(conn, "equity", eq)
    return trades


def cycle(conn, client, marks: dict[str, float], now_ms: int, watch: list[str] | None = None,
          positions: pd.DataFrame | None = None, accounts: pd.Series | None = None,
          lev: pd.Series | None = None, rules: CopyRules = CopyRules()) -> dict:
    connect(conn)
    eq = mark(conn, client, marks, now_ms, rules)
    events, trades = [], []
    if watch is not None and positions is not None and accounts is not None:
        events = update_sleeves(conn, watch[: rules.top_n], positions, accounts,
                                lev if lev is not None else pd.Series(dtype=float), marks, eq, now_ms, rules)
        trades = execute(conn, marks, now_ms, rules)
        eq = _meta(conn, "equity", eq)
    h = holdings(conn)
    val = h["size"] * h.coin.map(marks).fillna(h.last_px) if len(h) else pd.Series(dtype=float)
    gross = float(val.abs().sum() / eq) if eq > 0 else 0.0
    net = float(val.sum() / eq) if eq > 0 else 0.0
    n_tr = conn.execute("SELECT COUNT(*) FROM copy_traders").fetchone()[0]
    conn.execute("INSERT OR REPLACE INTO copy_equity VALUES (?,?,?,?,?,?)", (now_ms, eq, gross, net, len(h), n_tr))
    conn.commit()
    return {"equity": round(eq, 2), "positions": len(h), "gross": round(gross, 2),
            "events": len(events), "trades": len(trades)}


def load(conn) -> dict[str, pd.DataFrame]:
    connect(conn)
    q = lambda s: pd.read_sql(s, conn)
    return {"holdings": holdings(conn), "equity": q("SELECT * FROM copy_equity ORDER BY ts_ms"),
            "events": q("SELECT * FROM copy_events ORDER BY ts_ms"),
            "trades": q("SELECT * FROM copy_trades ORDER BY ts_ms")}
