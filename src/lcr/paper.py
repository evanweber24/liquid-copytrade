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

The paper account lives in its own small file (data/paper.sqlite) so the
15-minute checker (`lcr.paper --watch`) can run without the big database:
it re-reads only the watchlisted traders' open positions.

Run:  python -m lcr.paper --db data/hl.sqlite --paper-db data/paper.sqlite   (daily, after collect)
      python -m lcr.paper --watch --paper-db data/paper.sqlite              (every 15 minutes)
"""

from __future__ import annotations

import argparse
import logging
import sqlite3
import time
from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import copier, liquidity, lowfee, mirror, scoring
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
-- Who to watch between daily runs: the top passers from the last daily scoring.
CREATE TABLE IF NOT EXISTS watchlist (
    asof_ms INTEGER NOT NULL, address TEXT NOT NULL, score REAL, effective_leverage REAL,
    PRIMARY KEY (asof_ms, address)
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
    stop_loss_margin_pct: float = 0.10     # 10% of the position's margin; at 3x that's ~3.3% of price.
                                           # (5% / 1.7% got hit by ordinary noise in the backtest)
    taker_fee: float = 0.00095             # Liquid's tier-0 perp taker fee
    slippage: float = 0.0005               # 0.05% worse than mark on every fill
    max_correlation: float = 0.7           # skip a market whose daily returns track an open one this closely
    correlation_days: int = 30
    cooldown_days: int = 3                 # no re-entry into a market for this long after a stop-out
    reentry_wait_hours: int = 24           # ...and this long after any other close, so a flickering
                                           # consensus can't churn in and out every 15 minutes
    consensus_top_n: int = 25
    max_holder_leverage: float = 7.0
    # Optional extras (off by default; tried in strategy research)
    trailing_stop_pct: float | None = None   # trail the best price by this fraction of price
    stop_vol_mult: float | None = None       # stop distance = this x the market's daily volatility
    take_profit_pct: float | None = None     # close when price moves this fraction in our favor
    max_hold_days: float | None = None       # close after this long regardless


def connect(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.executescript(SCHEMA)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(paper_trades)")}
    if "best_px" not in cols:   # added later: best price seen, for trailing stops
        conn.execute("ALTER TABLE paper_trades ADD COLUMN best_px REAL")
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
    slip = liquidity.rate_for(conn, t.coin, px * t.size, rules.slippage)   # this market's own book cost
    fill = px * (1 - _sign(t.side) * slip)       # selling a long / buying back a short costs slippage
    fees = t.fees + fill * t.size * rules.taker_fee
    pnl = _sign(t.side) * (fill - t.entry_px) * t.size - fees + t.funding
    conn.execute("""UPDATE paper_trades SET closed_ms=?, exit_px=?, exit_reason=?, fees=?, pnl=?
                    WHERE trade_id=?""", (now_ms, fill, reason, fees, pnl, int(t.trade_id)))
    log.info("close %s %s at %.6g (%s) pnl=%.2f", t.side, t.coin, fill, reason, pnl)
    return pnl


def check_stops_and_funding(conn, client, now_ms, rules) -> list[tuple]:
    """For each open trade, walk the candles since it was last checked (1-minute candles
    for gaps up to 3 days, hourly beyond) for a stop hit, and settle hourly funding."""
    closed = []
    for t in open_trades(conn).itertuples():
        since = int(t.funding_through_ms or t.opened_ms)
        step = 60_000 if now_ms - since <= 3 * DAY_MS else HOUR_MS
        try:
            candles = client.candles(t.coin, "1m" if step == 60_000 else "1h", since, now_ms)
            funding = client.funding_history(t.coin, since + 1, now_ms)
        except Exception as e:
            log.warning("stop/funding check %s failed: %s", t.coin, e)
            continue
        candles = sorted((c for c in candles if int(c["t"]) >= since - step + 1), key=lambda c: int(c["t"]))
        stop_hit, exit_px, reason = None, None, None
        stop = float(t.stop_px)
        best = float(t.best_px) if getattr(t, "best_px", None) is not None and not pd.isna(t.best_px) else t.entry_px
        tp = t.entry_px * (1 + _sign(t.side) * rules.take_profit_pct) if rules.take_profit_pct else None
        for c in candles:
            if int(c["t"]) < since:          # candle straddles the last check: only its close is new
                continue
            hi, lo = float(c["h"]), float(c["l"])
            # stop first (the pessimistic order when both are inside one candle)
            if (t.side == "long" and lo <= stop) or (t.side == "short" and hi >= stop):
                stop_hit, exit_px, reason = int(c["t"]) + step, stop, "stop-loss"
                break
            if tp and ((t.side == "long" and hi >= tp) or (t.side == "short" and lo <= tp)):
                stop_hit, exit_px, reason = int(c["t"]) + step, tp, "take-profit"
                break
            if rules.trailing_stop_pct:
                best = max(best, hi) if t.side == "long" else min(best, lo)
                trail = best * (1 - _sign(t.side) * rules.trailing_stop_pct)
                stop = max(stop, trail) if t.side == "long" else min(stop, trail)
        if rules.trailing_stop_pct:
            conn.execute("UPDATE paper_trades SET stop_px=?, best_px=? WHERE trade_id=?", (stop, best, int(t.trade_id)))
        end = stop_hit or now_ms
        closes = [(int(c["t"]) + step, float(c["c"])) for c in candles]
        paid = 0.0
        for f in funding:
            ft = int(f["time"])
            if since < ft <= end:
                px = next((p for ct, p in reversed(closes) if ct <= ft), t.entry_px)
                # Longs pay positive funding, shorts receive it.
                paid += -_sign(t.side) * float(f["fundingRate"]) * px * t.size
        conn.execute("UPDATE paper_trades SET funding=funding+?, funding_through_ms=? WHERE trade_id=?",
                     (paid, end, int(t.trade_id)))
        if stop_hit:
            row = next(pd.read_sql("SELECT * FROM paper_trades WHERE trade_id=?", conn,
                                   params=(int(t.trade_id),)).itertuples())
            if reason == "stop-loss" and rules.trailing_stop_pct and (exit_px - t.entry_px) * _sign(t.side) > 0:
                reason = "trailing stop"
            pnl = close_trade(conn, row, exit_px, stop_hit, reason, rules)
            closed.append((t.coin, t.side, reason, pnl))
    return closed


def decide(conn, rules: PaperRules, cons: pd.DataFrame, marks: dict[str, float], rets: pd.DataFrame,
           now_ms: int, entry_cons: pd.DataFrame | None = None) -> list[tuple]:
    """Consensus exits, then entries. Returns the decision log rows.
    `entry_cons` (optional) is a different consensus to enter on, e.g. only fresh positions;
    exits always use `cons`, what the traders hold now."""
    decisions = []
    by_coin = {r.coin: r for r in cons.itertuples()}

    if rules.max_hold_days:
        for t in open_trades(conn).itertuples():
            if now_ms - t.opened_ms >= rules.max_hold_days * DAY_MS and t.coin in marks:
                pnl = close_trade(conn, t, marks[t.coin], now_ms, "time limit", rules)
                decisions.append((t.coin, t.side, None, None, "close", f"time limit; pnl {pnl:+.2f}"))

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
    recent = {r[0] for r in conn.execute("SELECT coin FROM paper_trades WHERE closed_ms >= ?",
                                         (now_ms - rules.reentry_wait_hours * HOUR_MS,))}
    ec = cons if entry_cons is None else entry_cons
    cands = ec[(ec.traders >= rules.min_holders_entry) & (ec.agreement >= rules.min_agreement_entry)]
    cands = cands.assign(strength=cands.traders * cands.agreement).sort_values("strength", ascending=False)
    for c in cands.itertuples():
        row = (c.coin, c.side, int(c.traders), float(c.agreement))
        if c.coin in held_coins:
            decisions.append((*row, "hold", "already open"))
            continue
        if c.coin in stopped:
            decisions.append((*row, "skip", f"stopped out in the last {rules.cooldown_days} days"))
            continue
        if c.coin in recent:
            decisions.append((*row, "skip", f"closed in the last {rules.reentry_wait_hours} hours"))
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
        slip = liquidity.rate_for(conn, c.coin, notional, rules.slippage)
        fill = marks[c.coin] * (1 + _sign(c.side) * slip)
        size = notional / fill
        dist = rules.stop_loss_margin_pct / rules.leverage
        if rules.stop_vol_mult and c.coin in rets and rets[c.coin].dropna().size >= 10:
            dist = rules.stop_vol_mult * float(rets[c.coin].dropna().std())
        stop = fill * (1 - _sign(c.side) * dist)
        conn.execute("""INSERT INTO paper_trades(coin, side, opened_ms, entry_px, size, margin, leverage, stop_px,
                        holders, agreement, fees, funding, funding_through_ms) VALUES (?,?,?,?,?,?,?,?,?,?,?,0,?)""",
                     (c.coin, c.side, now_ms, fill, size, margin, rules.leverage, stop, int(c.traders),
                      float(c.agreement), notional * rules.taker_fee, now_ms))
        held_coins.append(c.coin)
        decisions.append((*row, "open", f"${notional:,.0f} at {rules.leverage:g}x, stop {stop:.6g}"))
        log.info("open %s %s $%.0f at %.6g stop %.6g", c.side, c.coin, notional, fill, stop)

    # Strong-ish signals that didn't meet the entry bar, for the record.
    for c in ec[ec.signal.astype(bool) & ~ec.coin.isin(cands.coin)].itertuples():
        decisions.append((c.coin, c.side, int(c.traders), float(c.agreement), "skip",
                          f"below entry bar ({rules.min_holders_entry}+ holders, {rules.min_agreement_entry:.0%}+ agree)"))
    return decisions


def cycle(conn, client, rules: PaperRules, cons: pd.DataFrame, now_ms: int, dexes=("", "xyz"),
          log_all: bool = True, entry_cons: pd.DataFrame | None = None) -> dict:
    """One pass: prices, stops and funding, exits, entries, equity. `log_all=False` records
    only opens and closes (the 15-minute checker would otherwise log the same skips all day)."""
    marks = snapshot_markets(conn, client, dexes, now_ms)
    # Open trades follow the current fixed stop rule, so a rule change applies to them too.
    if not (rules.trailing_stop_pct or rules.stop_vol_mult):
        conn.execute("""UPDATE paper_trades SET stop_px = entry_px * (1 - (CASE side WHEN 'long' THEN 1 ELSE -1 END) * ? / leverage)
                        WHERE closed_ms IS NULL""", (rules.stop_loss_margin_pct,))
    stops = check_stops_and_funding(conn, client, now_ms, rules)
    conn.commit()
    held = list(open_trades(conn).coin)
    ec = cons if entry_cons is None else entry_cons
    want = list(dict.fromkeys(held + list(ec[ec.traders >= rules.min_holders_entry].coin)))
    rets = daily_returns(client, want, now_ms, rules.correlation_days) if want else pd.DataFrame()

    decisions = [(c, s, None, None, "close", f"stop-loss; pnl {p:+.2f}") for c, s, _, p in stops]
    decisions += decide(conn, rules, cons, marks, rets, now_ms, entry_cons=entry_cons)
    if not log_all:
        decisions = [d for d in decisions if d[4] in ("open", "close")]
    conn.executemany("INSERT INTO paper_decisions VALUES (?,?,?,?,?,?,?)", [(now_ms, *d) for d in decisions])

    ot = open_trades(conn)
    real, unreal = realized(conn), unrealized(ot, marks)
    eq = rules.starting_equity + real + unreal
    conn.execute("INSERT OR REPLACE INTO paper_equity VALUES (?,?,?,?,?)", (now_ms, eq, real, unreal, len(ot)))
    conn.commit()
    return {"equity": round(eq, 2), "open": list(ot.coin),
            "opened": [d[0] for d in decisions if d[4] == "open"],
            "closed": [d[0] for d in decisions if d[4] == "close"]}


def _marks(conn, now_ms: int) -> dict[str, float]:
    return dict(conn.execute("SELECT coin, mark_px FROM market_snapshots WHERE ts_ms=?", (now_ms,)).fetchall())


def _adopt_old_tables(conn, main_db: str) -> None:
    """The first version kept the paper account inside the main database. Copy it over once."""
    if conn.execute("SELECT COUNT(*) FROM paper_trades").fetchone()[0]:
        return
    conn.execute("ATTACH DATABASE ? AS old", (main_db,))
    try:
        have = {r[0] for r in conn.execute("SELECT name FROM old.sqlite_master WHERE type='table'")}
        for tbl in ("paper_trades", "paper_equity", "paper_decisions", "market_snapshots"):
            if tbl in have:
                conn.execute(f"INSERT OR IGNORE INTO main.{tbl} SELECT * FROM old.{tbl}")
        conn.commit()
    finally:
        conn.execute("DETACH DATABASE old")


def run(db_path: str, paper_db: str, client=None, rules: PaperRules = PaperRules(),
        now_ms: int | None = None, dexes=("", "xyz")) -> dict:
    """Daily: score from the full database, refresh the watchlist, then trade."""
    client = client or HyperliquidClient()
    now_ms = now_ms or int(time.time() * 1000)
    conn = connect(paper_db)
    _adopt_old_tables(conn, db_path)

    # Today's order books -> per-market trading cost used by all three accounts
    try:
        coins = [r[0] for r in conn.execute(
            "SELECT DISTINCT coin FROM market_snapshots WHERE ts_ms = (SELECT MAX(ts_ms) FROM market_snapshots)")]
        liq = liquidity.snapshot(client, coins, now_ms)
        liquidity.save(conn, liq)
        conn.commit()
        log.info("liquidity snapshot: %d markets", len(liq))
    except Exception as e:
        log.warning("liquidity snapshot failed: %s", e)
    data = scoring.load(db_path)
    scored = scoring.score(scoring.wallet_metrics(data, now_ms=now_ms))
    top = scored[scored.passes].head(rules.consensus_top_n)
    conn.executemany("INSERT OR REPLACE INTO watchlist VALUES (?,?,?,?)",
                     [(now_ms, r.address, float(r.score), None if pd.isna(r.effective_leverage)
                       else float(r.effective_leverage)) for r in top.itertuples()])
    cons = scoring.consensus(scored, data["positions"], top_n=rules.consensus_top_n,
                             max_holder_leverage=rules.max_holder_leverage)
    summary = cycle(conn, client, rules, cons, now_ms, dexes)
    # Second account: mirror the watchlist's portfolios, rebalanced once a day on fresh positions.
    pos, lev, accts = live_positions(client, list(top.address), dexes)
    summary["mirror"] = mirror.cycle(conn, client, _marks(conn, now_ms), now_ms, watch=top[["address", "score"]],
                                     positions=pos, accounts=accts, force_rebalance=True)
    # Third account: copy only new trades, within 15 minutes of seeing them.
    summary["copier"] = copier.cycle(conn, client, _marks(conn, now_ms), now_ms, watch=list(top.address),
                                     positions=pos, accounts=accts, lev=lev)
    # Fourth account: low-fee copy of the stricter picks, sized by each trader's usual book.
    try:
        picks = lowfee.pick(db_path, now_ms)
        if len(picks):
            lowfee.save_watch(conn, picks, now_ms)
        lw = lowfee.watchlist(conn)
        lpos = None
        if len(lw) and lowfee.due(conn, now_ms):
            lpos, _, _ = live_positions(client, list(lw.address), dexes)
        summary["lowfee"] = lowfee.cycle(conn, client, _marks(conn, now_ms), now_ms, positions=lpos)
    except Exception as e:
        log.warning("low-fee account failed: %s", e)
    try:
        summary["tracking"] = record_tracking(conn, data, list(top.address), now_ms)
    except Exception as e:
        log.warning("tracking failed: %s", e)
    conn.close()
    log.info("paper daily %s", summary)
    return summary


TRACKING_SCHEMA = """
CREATE TABLE IF NOT EXISTS tracking (
    ts_ms INTEGER PRIMARY KEY, from_ms INTEGER, traders INTEGER,
    traders_ret REAL, consensus_ret REAL, mirror_ret REAL, copier_ret REAL, lowfee_ret REAL
);
"""


def _acct_return(conn, table: str, start_ms: int, end_ms: int) -> float | None:
    try:
        a = conn.execute(f"SELECT equity FROM {table} WHERE ts_ms <= ? ORDER BY ts_ms DESC LIMIT 1", (start_ms,)).fetchone()
        b = conn.execute(f"SELECT equity FROM {table} WHERE ts_ms <= ? ORDER BY ts_ms DESC LIMIT 1", (end_ms,)).fetchone()
    except sqlite3.OperationalError:
        return None
    return b[0] / a[0] - 1 if a and b and a[0] else None


def record_tracking(conn, data: dict, addresses: list[str], now_ms: int) -> dict:
    """Since the last daily run: what did the traders we follow make (time-weighted, equal
    weight), and what did each paper account make? The gap shows how well we copy."""
    conn.executescript(TRACKING_SCHEMA)
    if "lowfee_ret" not in {r[1] for r in conn.execute("PRAGMA table_info(tracking)")}:
        conn.execute("ALTER TABLE tracking ADD COLUMN lowfee_ret REAL")
    prev = conn.execute("SELECT MAX(ts_ms) FROM tracking").fetchone()[0]
    start = prev or now_ms - 86_400_000
    pnl = scoring.pnl_curve(data["curves"][data["curves"].address.isin(addresses)])
    eq = scoring.equity_curve(data["curves"][data["curves"].address.isin(addresses)])
    rets = []
    for a, g in pnl.groupby("address"):
        g = g.sort_values("t_ms")
        e = eq[eq.address == a].sort_values("t_ms")
        t, v = g.t_ms.to_numpy(), g.value.to_numpy()
        if len(t) < 2 or t[0] > start or e.empty:
            continue
        keep = t >= start
        tt = np.r_[start, t[keep]]
        vv = np.r_[np.interp(start, t, v), v[keep]]
        dt, r = scoring.interval_returns(tt, vv, e.t_ms.to_numpy(), e.value.to_numpy())
        if len(r):
            rets.append(float(np.prod(1 + np.clip(r, -0.99, 5)) - 1))
    row = (now_ms, start, len(rets), float(np.mean(rets)) if rets else None,
           _acct_return(conn, "paper_equity", start, now_ms), _acct_return(conn, "mirror_equity", start, now_ms),
           _acct_return(conn, "copy_equity", start, now_ms), _acct_return(conn, "lf_equity", start, now_ms))
    cols = ["ts_ms", "from_ms", "traders", "traders_ret", "consensus_ret", "mirror_ret", "copier_ret", "lowfee_ret"]
    conn.execute(f"INSERT OR REPLACE INTO tracking ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", row)
    conn.commit()
    return dict(zip(cols, row))


def prune_snapshots(conn, now_ms: int, keep_hours: int = 6) -> None:
    """The checker runs every minute; keep full detail for a few hours, then one snapshot per hour."""
    conn.execute("""DELETE FROM market_snapshots WHERE ts_ms < ? AND ts_ms NOT IN
                    (SELECT MIN(ts_ms) FROM market_snapshots GROUP BY ts_ms / 3600000)""",
                 (now_ms - keep_hours * 3_600_000,))
    conn.commit()


def live_positions(client, addresses, dexes=("", "xyz")) -> tuple[pd.DataFrame, pd.Series, pd.Series]:
    """Current open positions and whole-account leverage for a few wallets (cheap: weight 2 per call)."""
    rows, ntl, acct = [], {}, {}
    for a in addresses:
        for dex in dexes:
            try:
                st = client.clearinghouse_state(a, dex)
            except Exception as e:
                log.warning("positions %s/%s failed: %s", a, dex or "main", e)
                continue
            ms = st.get("marginSummary") or {}
            ntl[a] = ntl.get(a, 0.0) + float(ms.get("totalNtlPos") or 0)
            acct[a] = acct.get(a, 0.0) + float(ms.get("accountValue") or 0)
            for ap in st.get("assetPositions") or []:
                p = ap.get("position") or {}
                rows.append((a, p.get("coin"), float(p.get("szi") or 0), float(p.get("positionValue") or 0),
                             float((p.get("leverage") or {}).get("value") or 0)))
    lev = pd.Series({a: ntl[a] / acct[a] for a in acct if acct[a] > 0}, dtype=float)
    return (pd.DataFrame(rows, columns=["address", "coin", "szi", "position_value", "leverage"]), lev,
            pd.Series(acct, dtype=float))


def watch(paper_db: str, client=None, rules: PaperRules = PaperRules(), now_ms: int | None = None,
          dexes=("", "xyz")) -> dict:
    """Every 15 minutes: re-read the watchlisted traders' positions and trade on the fresh consensus."""
    client = client or HyperliquidClient()
    now_ms = now_ms or int(time.time() * 1000)
    conn = connect(paper_db)
    wl = pd.read_sql("SELECT * FROM watchlist WHERE asof_ms = (SELECT MAX(asof_ms) FROM watchlist)", conn)
    if wl.empty:
        conn.close()
        log.info("no watchlist yet: the daily run creates it")
        return {"skipped": "no watchlist"}
    positions, lev, accts = live_positions(client, list(wl.address), dexes)
    scored = wl.assign(passes=True, effective_leverage=wl.address.map(lev).fillna(wl.effective_leverage))
    scored = scored.sort_values("score", ascending=False)
    cons = scoring.consensus(scored, positions, top_n=rules.consensus_top_n,
                             max_holder_leverage=rules.max_holder_leverage)
    summary = cycle(conn, client, rules, cons, now_ms, dexes, log_all=False)
    summary["mirror"] = mirror.cycle(conn, client, _marks(conn, now_ms), now_ms)   # mark only
    order = list(wl.sort_values("score", ascending=False).address)
    summary["copier"] = copier.cycle(conn, client, _marks(conn, now_ms), now_ms, watch=order,
                                     positions=positions, accounts=accts, lev=lev)
    try:
        lw = lowfee.watchlist(conn)
        lpos = None
        if len(lw) and lowfee.due(conn, now_ms):
            lpos, _, _ = live_positions(client, list(lw.address), dexes)
        summary["lowfee"] = lowfee.cycle(conn, client, _marks(conn, now_ms), now_ms, positions=lpos)
    except Exception as e:
        log.warning("low-fee account failed: %s", e)
    prune_snapshots(conn, now_ms)
    conn.close()
    log.info("paper watch %s", summary)
    return summary


def load_paper(paper_db: str) -> dict[str, pd.DataFrame]:
    conn = connect(paper_db)
    q = lambda sql: pd.read_sql(sql, conn)
    out = {"trades": q("SELECT * FROM paper_trades ORDER BY opened_ms"),
           "equity": q("SELECT * FROM paper_equity ORDER BY ts_ms"),
           "decisions": q("SELECT * FROM paper_decisions ORDER BY ts_ms, rowid")}
    conn.close()
    return out


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--db", default="data/hl.sqlite", help="full database (daily mode)")
    ap.add_argument("--paper-db", default="data/paper.sqlite")
    ap.add_argument("--watch", action="store_true", help="quick check of the watchlist only")
    ap.add_argument("--changed-file", help="write 1 here if a trade opened or closed, else 0")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    summary = watch(args.paper_db) if args.watch else run(args.db, args.paper_db)
    if args.changed_file:
        changed = bool(summary.get("opened") or summary.get("closed")
                       or (summary.get("mirror") or {}).get("trades")
                       or (summary.get("copier") or {}).get("trades")
                       or (summary.get("lowfee") or {}).get("trades"))
        open(args.changed_file, "w").write("1" if changed else "0")


if __name__ == "__main__":
    main()
