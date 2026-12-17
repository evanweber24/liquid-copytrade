"""Per-market trading cost from the live order book, instead of a flat slippage guess.

For each market we read the order book and work out what it would cost, versus the
mid price, to buy or sell a given dollar amount right now: half the spread plus how
far down the book the order walks. Saved daily in the paper database (table
`liquidity`), so the paper accounts charge each market's own cost and the backtest
can use the same numbers.
"""

from __future__ import annotations

import logging

import numpy as np
import pandas as pd

log = logging.getLogger("lcr.liquidity")

SCHEMA = """
CREATE TABLE IF NOT EXISTS liquidity (
    ts_ms INTEGER NOT NULL, coin TEXT NOT NULL, mid REAL, spread_bps REAL,
    cost_500_bps REAL, cost_5k_bps REAL, cost_50k_bps REAL, depth_usd REAL,
    PRIMARY KEY (ts_ms, coin)
);
"""
SIZES = (500, 5_000, 50_000)
FALLBACK_BPS = 5.0     # used when a market has no snapshot
MAX_BPS = 200.0        # an order bigger than the visible book is charged this


def walk_cost_bps(levels: list[dict], usd: float, mid: float) -> float:
    """Average fill price vs mid, in bps, for a market order of `usd` against one side of the book."""
    left, cost_px = usd, 0.0
    for lv in levels:
        px, sz = float(lv["px"]), float(lv["sz"])
        take = min(left, px * sz)
        cost_px += take * abs(px - mid) / mid
        left -= take
        if left <= 0:
            break
    if left > 0:
        return MAX_BPS
    return cost_px / usd * 1e4


def snapshot(client, coins: list[str], now_ms: int) -> pd.DataFrame:
    rows = []
    for coin in coins:
        try:
            bids, asks = client.l2_book(coin)["levels"]
        except Exception as e:
            log.debug("l2Book %s failed: %s", coin, e)
            continue
        if not bids or not asks:
            continue
        bb, ba = float(bids[0]["px"]), float(asks[0]["px"])
        mid = (bb + ba) / 2
        costs = [max(walk_cost_bps(bids, u, mid), walk_cost_bps(asks, u, mid)) for u in SIZES]
        depth = sum(float(l["px"]) * float(l["sz"]) for l in bids + asks)
        rows.append((now_ms, coin, mid, (ba - bb) / mid * 1e4, *costs, depth))
    return pd.DataFrame(rows, columns=["ts_ms", "coin", "mid", "spread_bps", "cost_500_bps", "cost_5k_bps",
                                       "cost_50k_bps", "depth_usd"])


def save(conn, df: pd.DataFrame) -> None:
    conn.executescript(SCHEMA)
    conn.executemany("INSERT OR REPLACE INTO liquidity VALUES (?,?,?,?,?,?,?,?)",
                     df.itertuples(index=False, name=None))


def latest(conn) -> pd.DataFrame:
    conn.executescript(SCHEMA)
    return pd.read_sql("SELECT * FROM liquidity WHERE ts_ms = (SELECT MAX(ts_ms) FROM liquidity)", conn)


def cost_rate(table: pd.DataFrame | None, coin: str, usd: float) -> float:
    """Slippage as a fraction of notional for an order of `usd` in `coin` (interpolated between sizes)."""
    if table is None or table.empty or coin not in set(table.coin):
        return FALLBACK_BPS / 1e4
    r = table[table.coin == coin].iloc[0]
    xs = np.log(SIZES)
    ys = [r.cost_500_bps, r.cost_5k_bps, r.cost_50k_bps]
    bps = float(np.interp(np.log(max(usd, 1.0)), xs, ys, left=ys[0], right=ys[-1]))
    return min(bps, MAX_BPS) / 1e4


def rate_for(conn, coin: str, usd: float, default: float) -> float:
    """Slippage for one order from the paper database's latest snapshot, or `default` if none."""
    try:
        r = conn.execute("""SELECT cost_500_bps, cost_5k_bps, cost_50k_bps FROM liquidity
                            WHERE coin=? ORDER BY ts_ms DESC LIMIT 1""", (coin,)).fetchone()
    except Exception:
        return default
    if not r or any(v is None for v in r):
        return default
    bps = float(np.interp(np.log(max(usd, 1.0)), np.log(SIZES), r, left=r[0], right=r[-1]))
    return max(min(bps, MAX_BPS) / 1e4, 0.00002)   # at least 0.2 bps


def main(argv=None):
    """Snapshot every listed market's book to a CSV (for research)."""
    import argparse
    import time

    from .hl_api import HyperliquidClient
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/liquidity.csv")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    client = HyperliquidClient()
    coins = []
    for dex in ("", "xyz"):
        uni, _ = client.meta_and_asset_ctxs(dex)
        coins += [u["name"] for u in uni if not u.get("isDelisted")]
    df = snapshot(client, coins, int(time.time() * 1000))
    df.to_csv(a.out, index=False)
    log.info("%d markets -> %s", len(df), a.out)


if __name__ == "__main__":
    main()
