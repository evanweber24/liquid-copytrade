"""Fifth paper account: Account 4 as it was backtested (simulated only).

Account 4 (lcr.lowfee) follows the same idea but drifted from its backtest: the daily
pull stops storing trades for busy wallets, so their "usual position size" came from an
old, cut-off history, and its trader data went stale. This account has its own file
(data/paper5.sqlite) and its own data, and never touches Accounts 1-4:

* Pool: once a day, the strict filter (90-day return >= 20%, drawdown <= 10%, PnL up)
  over the whole wide universe, best 75 by Sharpe.
* Usual size: median total position value over 30 days, sampled every 6 hours. The first
  time a wallet is seen it is rebuilt from its trades; the rebuilt book must match what
  the wallet really holds now, or the wallet is left out. After that we sample live.
* Every 4 hours: the first 25 in the pool with at least 10 samples whose book is at most
  3x their usual size, score-weighted over those 25. Same 3% band, 3x cap, 0.045% fee and
  order-book cost as Account 4.
* If any position read fails, the adjustment waits for the next check instead of treating
  the trader as flat.

Run:  python -m lcr.account5 --paper-db data/paper5.sqlite --universe data/universe.sqlite
"""

from __future__ import annotations

import argparse
import logging
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from . import backtest as bt
from . import liquidity, lowfee, scoring, skill
from .hl_api import FILLS_PAGE_SIZE, HyperliquidClient

log = logging.getLogger("lcr.account5")
H, DAY = 3_600_000, 86_400_000
RULES = lowfee.LowFeeRules()
POOL = 3 * RULES.top_n
SAMPLE_H, MIN_SAMPLES, MIN_TRADERS = 6, 10, 10
MAX_PAGES = 8                    # Hyperliquid serves at most 10,000 fills (5 pages)
MATCH_TOL = 0.10                 # rebuilt book vs live positions
DEXES = ("", "xyz")

SCHEMA = """
CREATE TABLE IF NOT EXISTS a5_pool (
    asof_ms INTEGER NOT NULL, address TEXT NOT NULL, score REAL, ret90 REAL, dd90 REAL, sharpe REAL,
    PRIMARY KEY (asof_ms, address)
);
CREATE TABLE IF NOT EXISTS a5_books (      -- a trader's total position value at one moment
    address TEXT NOT NULL, ts_ms INTEGER NOT NULL, gross REAL NOT NULL, live INTEGER NOT NULL,
    PRIMARY KEY (address, ts_ms)
);
CREATE TABLE IF NOT EXISTS a5_used (       -- who each adjustment copied, for checking later
    ts_ms INTEGER NOT NULL, address TEXT NOT NULL, weight REAL, typical REAL, gross REAL,
    PRIMARY KEY (ts_ms, address)
);
"""


def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    lowfee.connect(conn)
    conn.executescript(SCHEMA + liquidity.SCHEMA)
    return conn


# -- the pool ------------------------------------------------------------------

def load_curves(universe_db: str, now_ms: int) -> dict[str, skill.Wallet]:
    """skill.load, limited to the points a 90-day window can use (the file holds years)."""
    con = sqlite3.connect(universe_db)
    df = pd.read_sql("SELECT address, kind, t_ms, value FROM curves WHERE period='allTime' AND t_ms >= ? "
                     "AND t_ms <= ?", con, params=(now_ms - 125 * DAY, now_ms))
    con.close()
    out = {}
    for a, g in df.sort_values("t_ms").groupby("address", sort=False):
        p, e = g[g.kind == "pnl"], g[g.kind == "account_value"]
        if len(p) >= 4 and len(e):
            t = p.t_ms.to_numpy()
            out[a] = skill.Wallet(t, p.value.to_numpy(), np.interp(t, e.t_ms.to_numpy(), e.value.to_numpy()))
    return out


def rank(wallets: dict[str, skill.Wallet], now_ms: int) -> pd.DataFrame:
    """Strict passers, best Sharpe first; score = percentile among all passers (as backtested)."""
    f = skill.features(wallets, now_ms, skill.Test(min_return=RULES.min_return, max_drawdown=RULES.max_drawdown))
    p = f[(f.ret >= RULES.min_return) & (f.dd <= RULES.max_drawdown) & (f.pnl > 0)]
    p = p.sort_values("sharpe", ascending=False)
    return p.assign(score=p.sharpe.rank(pct=True) * 100).head(POOL).reset_index(drop=True)


def pool(conn) -> pd.DataFrame:
    return pd.read_sql("SELECT * FROM a5_pool WHERE asof_ms = (SELECT MAX(asof_ms) FROM a5_pool) "
                       "ORDER BY sharpe DESC", conn)


# -- positions and usual size ----------------------------------------------------

def read_positions(client, address: str) -> pd.DataFrame:
    """One wallet's open positions on every DEX we trade. Raises if any read fails."""
    rows = []
    for dex in DEXES:
        for ap in client.clearinghouse_state(address, dex).get("assetPositions") or []:
            p = ap.get("position") or {}
            rows.append((address, p.get("coin"), float(p.get("szi") or 0), float(p.get("positionValue") or 0)))
    df = pd.DataFrame(rows, columns=["address", "coin", "szi", "position_value"])
    return df[(df.szi != 0) & ~df.coin.isin(scoring.EXCLUDED_COINS)]


def _tradable(coin: pd.Series) -> pd.Series:
    return (~bt._is_spot(coin) & ~coin.isin(scoring.EXCLUDED_COINS)
            & (~coin.str.contains(":", regex=False) | coin.str.startswith("xyz:")))


def fetch_fills(client, address: str, start_ms: int) -> pd.DataFrame | None:
    """All fills from start_ms to now, or None if they don't reach the present."""
    raw, truncated = client.fills_since(address, start_ms, MAX_PAGES)
    if truncated:
        return None
    df = pd.DataFrame([(address, f["time"], f["coin"], f["side"], float(f["px"]), float(f["sz"]),
                        float(f["startPosition"])) for f in raw],
                      columns=["address", "time_ms", "coin", "side", "px", "sz", "start_position"])
    return df[_tradable(df.coin)] if len(df) else df


def rebuild(fills: pd.DataFrame, live: pd.DataFrame, address: str, start_ms: int):
    """(positions over time, known from). The history can be cut off at 10,000 fills, so
    when the first fill comes later than asked, nothing before it is trusted."""
    known = start_ms
    if len(fills) and int(fills.time_ms.min()) > start_ms + DAY:
        known = int(fills.time_ms.min())
    book, _ = bt.build_book(fills, live, t0=start_ms)
    return book.series.get(address, []), known


def matches(series, live: pd.DataFrame, marks: dict[str, float]) -> bool:
    """Does the rebuilt book end where the wallet really is now?"""
    a = {c: s[-1] for c, _, s in series}
    b = dict(zip(live.coin, live.szi))
    val = lambda x, c: x * marks.get(c, 0.0)
    off = sum(abs(val(a.get(c, 0.0) - b.get(c, 0.0), c)) for c in set(a) | set(b))
    size = max(sum(abs(val(v, c)) for c, v in a.items()), sum(abs(val(v, c)) for c, v in b.items()))
    return off <= max(MATCH_TOL * size, 50.0)


def book_values(series, times: np.ndarray, px: dict[str, tuple[np.ndarray, np.ndarray]],
                marks: dict[str, float]) -> np.ndarray:
    out = np.zeros(len(times))
    for coin, t, s in series:
        size = np.abs(np.asarray(s, float)[np.searchsorted(t, times, side="right") - 1])
        if coin in px:
            pt, pv = px[coin]
            price = pv[np.maximum(np.searchsorted(pt, times, side="right") - 1, 0)]
        else:
            price = marks.get(coin, 0.0)
        out += size * price
    return out


def typical(conn, address: str, now_ms: int) -> float | None:
    v = [r[0] for r in conn.execute("SELECT gross FROM a5_books WHERE address=? AND ts_ms>=? AND ts_ms<? AND gross>0",
                                    (address, now_ms - RULES.typical_days * DAY, now_ms))]
    return float(np.median(v)) if len(v) >= MIN_SAMPLES else None


def refresh_pool(conn, client, universe_db: str, marks: dict[str, float], now_ms: int) -> dict:
    """Daily: new pool, then rebuild the size history of wallets we haven't been sampling."""
    p = rank(load_curves(universe_db, now_ms), now_ms)
    if p.empty:
        log.warning("no wallet passes the filter; keeping the old pool")
        return {"pool": 0}
    recent = {r[0] for r in conn.execute("SELECT DISTINCT address FROM a5_books WHERE ts_ms >= ?",
                                         (now_ms - 2 * DAY,))}
    start = now_ms - RULES.typical_days * DAY
    got, stats = {}, {"pool": len(p), "rebuilt": 0, "cut_off": 0, "mismatch": 0, "failed": 0}
    for a in p.address:
        if a in recent:
            continue
        try:
            for _ in range(2):         # they may trade between the two reads: try once more
                fills = fetch_fills(client, a, start)
                if fills is None:
                    stats["cut_off"] += 1
                    break
                live = read_positions(client, a)
                series, known = rebuild(fills, live, a, start)
                if matches(series, live, marks):
                    got[a] = (fills, series, known)
                    break
            else:
                stats["mismatch"] += 1
        except Exception as e:
            stats["failed"] += 1
            log.warning("history %s failed: %s", a, e)
    allf = pd.concat([f for f, _, _ in got.values() if len(f)] or [pd.DataFrame(columns=["coin", "time_ms", "px"])])
    px = {c: (g.time_ms.to_numpy(), g.px.to_numpy(float)) for c, g in allf.sort_values("time_ms").groupby("coin")}
    for a, (_, series, known) in got.items():
        t = np.arange(start + SAMPLE_H * H, now_ms, SAMPLE_H * H)
        t = t[t >= known]
        conn.execute("DELETE FROM a5_books WHERE address=?", (a,))
        conn.executemany("INSERT INTO a5_books VALUES (?,?,?,0)",
                         [(a, int(x), float(v)) for x, v in zip(t, book_values(series, t, px, marks))])
        stats["rebuilt"] += 1
    conn.executemany("INSERT OR REPLACE INTO a5_pool VALUES (?,?,?,?,?,?)",
                     [(now_ms, r.address, float(r.score), float(r.ret), float(r.dd), float(r.sharpe))
                      for r in p.itertuples()])
    conn.commit()
    return stats


# -- trading ---------------------------------------------------------------------

def targets(p: pd.DataFrame, positions: pd.DataFrame, typ: dict[str, float]) -> tuple[pd.Series, list[tuple]]:
    """Target weight per market, and (address, weight, usual size, size now) of the traders used."""
    chosen = []
    for r in p.itertuples():
        t = typ.get(r.address)
        if not t:
            continue
        gross = float(positions.loc[positions.address == r.address, "position_value"].abs().sum())
        if gross / t > RULES.lev_cap:
            continue
        chosen.append((r.address, r.score + 1, t, gross))
        if len(chosen) == RULES.top_n:
            break
    tot = sum(c[1] for c in chosen)
    used = [(a, w / tot, t, g) for a, w, t, g in chosen]
    out: dict[str, float] = {}
    for a, w, t, _ in used:
        for x in positions[positions.address == a].itertuples():
            out[x.coin] = out.get(x.coin, 0.0) + w * np.sign(x.szi) * abs(x.position_value) / t * RULES.copy_mult
    s = pd.Series(out, dtype=float)
    g = s.abs().sum()
    return (s * RULES.max_gross / g if g > RULES.max_gross else s), used


def get_marks(client) -> dict[str, float]:
    out = {}
    for dex in DEXES:
        for u, c in zip(*client.meta_and_asset_ctxs(dex)):
            px = c.get("markPx") or c.get("midPx")
            if px is not None:
                out[u["name"]] = float(px)
    return out


def adjust(conn, client, marks: dict[str, float], now_ms: int) -> int | None:
    """Read the pool, sample their books, trade to target. None = put off to the next check."""
    p = pool(conn)
    if p.empty:
        return None
    try:
        positions = pd.concat([read_positions(client, a) for a in p.address], ignore_index=True)
    except Exception as e:
        log.warning("position read failed (%s); adjustment put off", e)
        return None
    typ = {a: t for a in p.address if (t := typical(conn, a, now_ms))}
    target, used = targets(p, positions, typ)
    gross = positions.groupby("address").position_value.apply(lambda v: float(v.abs().sum()))
    have = {r[0] for r in conn.execute("SELECT DISTINCT address FROM a5_books")}
    conn.executemany("INSERT OR REPLACE INTO a5_books VALUES (?,?,?,1)",
                     [(a, now_ms, float(gross.get(a, 0.0))) for a in p.address if a in have])
    if len(used) < MIN_TRADERS:
        log.warning("only %d usable traders; adjustment put off", len(used))
        conn.commit()
        return None
    trades = lowfee.rebalance(conn, target, marks, now_ms, RULES)
    conn.executemany("INSERT INTO a5_used VALUES (?,?,?,?,?)", [(now_ms, *u) for u in used])
    conn.commit()
    return len(trades)


def step(conn, client, universe_db: str | None, now=lambda: int(time.time() * 1000)) -> dict:
    """One check: mark to market and funding, daily pool, 4-hourly adjustment, equity row."""
    out = {}
    t, marks = now(), get_marks(client)
    last = conn.execute("SELECT MAX(asof_ms) FROM a5_pool").fetchone()[0] or 0
    if universe_db and t - last >= DAY - 10 * 60_000:
        out["pool"] = refresh_pool(conn, client, universe_db, marks, t)
        t = now()
        liquidity.save(conn, liquidity.snapshot(client, list(marks), t))
        conn.commit()
        t, marks = now(), get_marks(client)      # that took a while
    lowfee.mark(conn, client, marks, t, RULES)
    if lowfee.due(conn, t, RULES):
        out["trades"] = adjust(conn, client, marks, t)
    eq = lowfee._meta(conn, "equity", RULES.starting_equity)
    h = lowfee.holdings(conn)
    val = h["size"] * h["last_px"]
    row = (t, eq, float(val.abs().sum() / eq), float(val.sum() / eq), len(h))
    conn.execute("INSERT OR REPLACE INTO lf_equity VALUES (?,?,?,?,?)", row)
    conn.commit()
    return {**out, "equity": round(eq, 2), "gross": round(row[2], 3), "positions": len(h)}


def write_note(conn, path: str) -> None:
    eq = pd.read_sql("SELECT * FROM lf_equity ORDER BY ts_ms", conn)
    if eq.empty:
        return
    tr = pd.read_sql("SELECT * FROM lf_trades", conn)
    n = conn.execute("SELECT COUNT(*) FROM a5_used WHERE ts_ms = (SELECT MAX(ts_ms) FROM a5_used)").fetchone()[0]
    x, s = eq.iloc[-1], RULES.starting_equity
    when = lambda ms: datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = ["---", "tags: [data, paper]", "---", "# Account 5", "",
             "Paper only. Account 4's idea run the way it was backtested: every trader's usual size is checked "
             "against what they really hold, and trader data is refreshed separately. Code: `src/lcr/account5.py`.", "",
             f"**Equity:** ${x.equity:,.2f} ({x.equity / s - 1:+.1%} from ${s:,.0f}) · **Exposure:** {x.gross:.2f}x gross, "
             f"{x.net:+.2f}x net · {n} traders · **Costs paid:** ${tr.cost.sum() if len(tr) else 0:.2f}",
             f"Started {when(eq.ts_ms.iloc[0])}. Average exposure so far {eq.gross.mean():.2f}x. Updated {when(x.ts_ms)}.",
             "", "| market | side | size | share of equity |", "|---|---|---|---|"]
    for h in lowfee.holdings(conn).itertuples():
        v = h.size * h.last_px
        lines.append(f"| {h.coin} | {'long' if v > 0 else 'short'} | ${abs(v):,.0f} | {v / x.equity:+.0%} |")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--paper-db", default="data/paper5.sqlite")
    ap.add_argument("--universe", default="data/universe.sqlite")
    ap.add_argument("--note", help="write the vault note here")
    ap.add_argument("--changed-file", help="write 1 here if the account adjusted, else 0")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    conn = connect(a.paper_db)
    out = step(conn, HyperliquidClient(), a.universe)
    log.info("account 5 %s", out)
    if a.note:
        write_note(conn, a.note)
    if a.changed_file:
        Path(a.changed_file).write_text("1" if out.get("trades") is not None else "0")
    conn.close()


if __name__ == "__main__":
    main()
