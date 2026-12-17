"""Steps 3 and 4: turn the daily consensus into paper trades, with risk rules.

Runs once a day after `lcr.collect`. Nothing here places real orders: it only
reads public market data and writes simulated trades to the SQLite file.

Each run:
  1. Open positions: check the hourly candles since the last run for a stop-loss
     hit, and charge or credit the hourly funding.
  2. Close a position when the consensus that opened it breaks.
  3. Open new positions only for strong signals (no trade is forced), sized from
     current equity, skipping markets that move with one already held.
  4. Log equity and every decision, including the reason for skipping a signal.

Run:  python -m lcr.paper --db data/hl.sqlite
"""

from __future__ import annotations

import argparse
import logging
import sqlite3
import time
from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import scoring
from .hl_api import HyperliquidClient

log = logging.getLogger("lcr.paper")
DAY_MS = 86_400_000
HOUR_MS = 3_600_000

SCHEMA = """
CREATE TABLE IF NOT EXISTS market_snapshots (
    ts_ms INTEGER NOT NULL, coin TEXT NOT NULL, mark_px REAL, funding REAL,
    PRIMARY KEY (ts_ms, coin)
);
CREATE TABLE IF NOT EXISTS paper_trades (
    trade_id INTEGER PRIMARY KEY AUTOINCREMENT,
    coin TEXT NOT NULL, side TEXT NOT NULL,          -- long | short
    opened_ms INTEGER NOT NULL, entry_px REAL NOT NULL,
    size REAL NOT NULL,                              -- coin units, always positive
    margin REAL NOT NULL, leverage REAL NOT NULL, stop_px REAL NOT NULL,
    holders INTEGER, agreement REAL,                 -- the consensus that opened it
    fees REAL NOT NULL DEFAULT 0,                    -- paid so far (entry + exit)
    funding REAL NOT NULL DEFAULT 0,                 -- + received, - paid
    funding_through_ms INTEGER,                      -- funding charged up to here
    closed_ms INTEGER, exit_px REAL, exit_reason TEXT,
    pnl REAL                                         -- price PnL - fees + funding, once closed
);
CREATE TABLE IF NOT EXISTS paper_equity (
    ts_ms INTEGER PRIMARY KEY, equity REAL, realized REAL, unrealized REAL, open_positions INTEGER
);
CREATE TABLE IF NOT EXISTS paper_decisions (
    ts_ms INTEGER NOT NULL, coin TEXT NOT NULL, side TEXT, holders INTEGER, agreement REAL,
    action TEXT NOT NULL, reason TEXT
);
"""


@dataclass
class PaperRules:
    starting_equity: float = 500.0
    leverage: float = 3.0
    max_positions: int = 3
    # Entry: stricter than a plain consensus "signal", so we only trade when it's worth it.
    min_holders_entry: int = 4
    min_agreement_entry: float = 0.75
    # Exit when the reason for the trade is gone.
    min_holders_hold: int = 2
    min_agreement_hold: float = 0.55
    stop_loss_margin_pct: float = 0.05     # 5% of the position's margin; at 3x that's ~1.7% of price
    taker_fee: float = 0.00095             # Liquid's tier-0 perp taker fee
    slippage: float = 0.0005               # 0.05% worse than mark on every fill
    max_correlation: float = 0.7           # skip a market whose daily returns track an open one this closely
    correlation_days: int = 30
    cooldown_days: int = 3                 # no re-entry into a market for this long after a stop-out
    consensus_top_n: int = 25
    max_holder_leverage: float = 7.0


def connect(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.executescript(SCHEMA)
    return conn


# -- market data ------------------------------------------------------------

def snapshot_markets(conn, client, dexes, now_ms) -> dict[str, float]:
    rows = []
    for dex in dexes:
        universe, ctxs = client.meta_and_asset_ctxs(dex)
        for u, c in zip(universe, ctxs):
            px = c.get("markPx") or c.get("midPx")
            if px is not None:
                rows.append((now_ms, u["name"], float(px), float(c.get("funding") or 0)))
    conn.executemany("INSERT OR REPLACE INTO market_snapshots VALUES (?,?,?,?)", rows)
    return {coin: px for _, coin, px, _ in rows}


def daily_returns(client, coins, now_ms, days) -> pd.DataFrame:
    cols = {}
    for coin in coins:
        try:
            cs = client.candles(coin, "1d", now_ms - (days + 2) * DAY_MS, now_ms)
        except Exception as e:
            log.warning("candles %s failed: %s", coin, e)
            continue
        if cs:
            cols[coin] = pd.Series({int(c["t"]): float(c["c"]) for c in cs})
    return pd.DataFrame(cols).sort_index().pct_change().iloc[1:]


def correlated(a: str, b: str, rets: pd.DataFrame, limit: float) -> tuple[bool, float | None]:
    """True when the two markets move together. Unknown counts as correlated (the safe side)."""
    if a == b:
        return True, 1.0
    if a not in rets or b not in rets:
        return True, None
    pair = rets[[a, b]].dropna()
    if len(pair) < 10:
        return True, None
    c = float(pair[a].corr(pair[b]))
    return (np.isnan(c) or abs(c) >= limit), (None if np.isnan(c) else c)


# -- accounting -------------------------------------------------------------

def _sign(side):
    return 1 if side == "long" else -1


def open_trades(conn) -> pd.DataFrame:
    return pd.read_sql("SELECT * FROM paper_trades WHERE closed_ms IS NULL", conn)


def realized(conn) -> float:
    return conn.execute("SELECT COALESCE(SUM(pnl),0) FROM paper_trades WHERE closed_ms IS NOT NULL").fetchone()[0]


def unrealized(trades: pd.DataFrame, marks: dict[str, float]) -> float:
    total = 0.0
    for t in trades.itertuples():
        px = marks.get(t.coin, t.entry_px)
        total += _sign(t.side) * (px - t.entry_px) * t.size - t.fees + t.funding
    return total


def equity(conn, rules, marks) -> float:
    return rules.starting_equity + realized(conn) + unrealized(open_trades(conn), marks)


def close_trade(conn, t, px, now_ms, reason, rules):
    fill = px * (1 - _sign(t.side) * rules.slippage)       # selling a long / buying back a short costs slippage
    fees = t.fees + fill * t.size * rules.taker_fee
    pnl = _sign(t.side) * (fill - t.entry_px) * t.size - fees + t.funding
    conn.execute("""UPDATE paper_trades SET closed_ms=?, exit_px=?, exit_reason=?, fees=?, pnl=?
                    WHERE trade_id=?""", (now_ms, fill, reason, fees, pnl, int(t.trade_id)))
    log.info("close %s %s at %.6g (%s) pnl=%.2f", t.side, t.coin, fill, reason, pnl)
    return pnl


def check_stops_and_funding(conn, client, now_ms, rules) -> list[tuple]:
    """Walk hourly candles since each open trade was last checked."""
    closed = []
    for t in open_trades(conn).itertuples():
        since = int(t.funding_through_ms or t.opened_ms)
        try:
            candles = client.candles(t.coin, "1h", since, now_ms)
            funding = client.funding_history(t.coin, since, now_ms)
        except Exception as e:
            log.warning("stop/funding check %s failed: %s", t.coin, e)
            continue
        rates = {int(f["time"]) // HOUR_MS: float(f["fundingRate"]) for f in funding}
        paid, stop_hit = 0.0, None
        for c in sorted(candles, key=lambda c: int(c["t"])):
            ct = int(c["t"])
            if ct + HOUR_MS <= since:
                continue
            hi, lo, close = float(c["h"]), float(c["l"]), float(c["c"])
            if (t.side == "long" and lo <= t.stop_px) or (t.side == "short" and hi >= t.stop_px):
                stop_hit = ct + HOUR_MS
                break
            # Longs pay positive funding, shorts receive it.
            paid += -_sign(t.side) * rates.get(ct // HOUR_MS + 1, 0.0) * close * t.size
        conn.execute("UPDATE paper_trades SET funding=funding+?, funding_through_ms=? WHERE trade_id=?",
                     (paid, stop_hit or now_ms, int(t.trade_id)))
        if stop_hit:
            row = next(pd.read_sql("SELECT * FROM paper_trades WHERE trade_id=?", conn,
                                   params=(int(t.trade_id),)).itertuples())
            pnl = close_trade(conn, row, t.stop_px, stop_hit, "stop-loss", rules)
            closed.append((t.coin, t.side, "stop-loss", pnl))
    return closed


def decide(conn, rules: PaperRules, cons: pd.DataFrame, marks: dict[str, float], rets: pd.DataFrame,
           now_ms: int) -> list[tuple]:
    """Consensus exits, then entries. Returns the decision log rows."""
    decisions = []
    by_coin = {r.coin: r for r in cons.itertuples()}

    # Exits: the consensus that justified the trade has faded or flipped.
    for t in open_trades(conn).itertuples():
        c = by_coin.get(t.coin)
        if c is None or c.side != t.side or c.traders < rules.min_holders_hold or c.agreement < rules.min_agreement_hold:
            why = ("no top trader holds it now" if c is None else
                   f"consensus flipped to {c.side}" if c.side != t.side else
                   f"only {c.traders} holders, {c.agreement:.0%} agree")
            if t.coin in marks:
                pnl = close_trade(conn, t, marks[t.coin], now_ms, f"consensus faded: {why}", rules)
                decisions.append((t.coin, t.side, getattr(c, "traders", 0), getattr(c, "agreement", None),
                                  "close", f"consensus faded: {why}; pnl {pnl:+.2f}"))

    # Entries, strongest first. Nothing is forced: no qualifying signal means no trade.
    held = open_trades(conn)
    held_coins = list(held.coin)
    eq = equity(conn, rules, marks)
    cool_since = now_ms - rules.cooldown_days * DAY_MS
    stopped = {r[0] for r in conn.execute(
        "SELECT coin FROM paper_trades WHERE exit_reason='stop-loss' AND closed_ms >= ?", (cool_since,))}
    cands = cons[(cons.traders >= rules.min_holders_entry) & (cons.agreement >= rules.min_agreement_entry)]
    cands = cands.assign(strength=cands.traders * cands.agreement).sort_values("strength", ascending=False)
    for c in cands.itertuples():
        row = (c.coin, c.side, int(c.traders), float(c.agreement))
        if c.coin in held_coins:
            decisions.append((*row, "hold", "already open"))
            continue
        if c.coin in stopped:
            decisions.append((*row, "skip", f"stopped out in the last {rules.cooldown_days} days"))
            continue
        if len(held_coins) >= rules.max_positions:
            decisions.append((*row, "skip", f"already at {rules.max_positions} open positions"))
            continue
        clash = [(h, r) for h in held_coins for hit, r in [correlated(c.coin, h, rets, rules.max_correlation)] if hit]
        if clash:
            h, r = clash[0]
            decisions.append((*row, "skip", f"moves with open {h} (corr {r:.2f})" if r is not None
                              else f"can't confirm it doesn't move with open {h}"))
            continue
        if c.coin not in marks:
            decisions.append((*row, "skip", "no price"))
            continue
        margin = eq / rules.max_positions
        notional = margin * rules.leverage
        fill = marks[c.coin] * (1 + _sign(c.side) * rules.slippage)
        size = notional / fill
        stop = fill * (1 - _sign(c.side) * rules.stop_loss_margin_pct / rules.leverage)
        conn.execute("""INSERT INTO paper_trades(coin, side, opened_ms, entry_px, size, margin, leverage, stop_px,
                        holders, agreement, fees, funding, funding_through_ms) VALUES (?,?,?,?,?,?,?,?,?,?,?,0,?)""",
                     (c.coin, c.side, now_ms, fill, size, margin, rules.leverage, stop, int(c.traders),
                      float(c.agreement), notional * rules.taker_fee, now_ms))
        held_coins.append(c.coin)
        decisions.append((*row, "open", f"${notional:,.0f} at {rules.leverage:g}x, stop {stop:.6g}"))
        log.info("open %s %s $%.0f at %.6g stop %.6g", c.side, c.coin, notional, fill, stop)

    # Strong-ish signals that didn't meet the entry bar, for the record.
    for c in cons[cons.signal.astype(bool) & ~cons.coin.isin(cands.coin)].itertuples():
        decisions.append((c.coin, c.side, int(c.traders), float(c.agreement), "skip",
                          f"below entry bar ({rules.min_holders_entry}+ holders, {rules.min_agreement_entry:.0%}+ agree)"))
    return decisions


def run(db_path: str, client=None, rules: PaperRules = PaperRules(), now_ms: int | None = None,
        dexes=("", "xyz")) -> dict:
    client = client or HyperliquidClient()
    now_ms = now_ms or int(time.time() * 1000)
    conn = connect(db_path)

    marks = snapshot_markets(conn, client, dexes, now_ms)
    stops = check_stops_and_funding(conn, client, now_ms, rules)
    conn.commit()

    data = scoring.load(db_path)
    scored = scoring.score(scoring.wallet_metrics(data, now_ms=now_ms))
    cons = scoring.consensus(scored, data["positions"], top_n=rules.consensus_top_n,
                             max_holder_leverage=rules.max_holder_leverage)
    held = list(open_trades(conn).coin)
    want = list(dict.fromkeys(held + list(cons[cons.traders >= rules.min_holders_entry].coin)))
    rets = daily_returns(client, want, now_ms, rules.correlation_days)

    decisions = [(c, s, None, None, "close", f"stop-loss; pnl {p:+.2f}") for c, s, _, p in stops]
    decisions += decide(conn, rules, cons, marks, rets, now_ms)
    conn.executemany("INSERT INTO paper_decisions VALUES (?,?,?,?,?,?,?)", [(now_ms, *d) for d in decisions])

    ot = open_trades(conn)
    real, unreal = realized(conn), unrealized(ot, marks)
    eq = rules.starting_equity + real + unreal
    conn.execute("INSERT OR REPLACE INTO paper_equity VALUES (?,?,?,?,?)", (now_ms, eq, real, unreal, len(ot)))
    conn.commit()
    conn.close()
    summary = {"equity": round(eq, 2), "open": list(ot.coin), "decisions": len(decisions),
               "opened": sum(d[4] == "open" for d in decisions), "closed": sum(d[4] == "close" for d in decisions)}
    log.info("paper %s", summary)
    return summary


def load_paper(db_path: str) -> dict[str, pd.DataFrame]:
    conn = connect(db_path)
    q = lambda sql: pd.read_sql(sql, conn)
    out = {"trades": q("SELECT * FROM paper_trades ORDER BY opened_ms"),
           "equity": q("SELECT * FROM paper_equity ORDER BY ts_ms"),
           "decisions": q("SELECT * FROM paper_decisions ORDER BY ts_ms, rowid")}
    conn.close()
    return out


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--db", default="data/hl.sqlite")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    run(args.db)


if __name__ == "__main__":
    main()
