"""Wide trader universe for the luck-vs-edge test.

The daily pull follows ~600 wallets in detail. To tell skill from luck we need many
more traders, losers included, over as long a history as possible. Hyperliquid's
`portfolio` endpoint gives each wallet's account value and PnL since it started
(one point every 1-2 weeks), which is enough to ask "did last quarter's winners keep
winning?" across thousands of traders and two-plus years.

Universe: every leaderboard account with $10k+ today, plus accounts that are smaller
now but traded heavily (all-time volume $10M+), so traders who blew up or withdrew are
not silently dropped (survivorship bias).

Stored in data/universe.sqlite (release asset universe.sqlite.gz):
    lb       daily leaderboard rows for the universe (account value, pnl/roi/volume per window)
    curves   allTime and perpAllTime account value and PnL points per wallet
    fetched  when each wallet's curve was last pulled

Resumable: each run pulls the wallets never fetched first, then the stalest, until its
time budget runs out. The workflow re-dispatches itself while wallets remain.

    python -m lcr.universe --db data/universe.sqlite --budget-minutes 330
"""

from __future__ import annotations

import argparse
import logging
import sqlite3
import time
from datetime import datetime, timezone

from .hl_api import HyperliquidClient
from .leaderboard import parse_rows

log = logging.getLogger("lcr.universe")
DAY_MS = 86_400_000

SCHEMA = """
CREATE TABLE IF NOT EXISTS lb (
    snapshot_date TEXT NOT NULL, address TEXT NOT NULL, account_value REAL,
    period TEXT NOT NULL, pnl REAL, roi REAL, vlm REAL,
    PRIMARY KEY (snapshot_date, address, period)
);
CREATE TABLE IF NOT EXISTS curves (
    address TEXT NOT NULL, period TEXT NOT NULL, kind TEXT NOT NULL,
    t_ms INTEGER NOT NULL, value REAL,
    PRIMARY KEY (address, period, kind, t_ms)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS fetched (
    address TEXT PRIMARY KEY, fetched_ms INTEGER, points INTEGER, error TEXT
);
"""
PERIODS = ("allTime", "perpAllTime")


def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    return conn


def select(traders, min_account: float = 10_000, min_alltime_volume: float = 10_000_000):
    return [t for t in traders
            if t.account_value >= min_account or t.get("allTime", "vlm") >= min_alltime_volume]


def save_curve(conn, address: str, portfolio: list) -> int:
    rows = []
    for window, data in portfolio or []:
        if window not in PERIODS:
            continue
        for kind, key in (("account_value", "accountValueHistory"), ("pnl", "pnlHistory")):
            for t, v in data.get(key) or []:
                try:
                    rows.append((address, window, kind, int(t), float(v)))
                except (TypeError, ValueError):
                    pass
    conn.executemany("INSERT OR REPLACE INTO curves VALUES (?,?,?,?,?)", rows)
    return len(rows)


def run(db_path: str, client: HyperliquidClient, budget_minutes: float, refresh_days: float = 7,
        now_ms: int | None = None, limit: int | None = None) -> dict:
    t_end = time.time() + budget_minutes * 60
    now_ms = now_ms or int(time.time() * 1000)
    today = datetime.fromtimestamp(now_ms / 1000, tz=timezone.utc).strftime("%Y-%m-%d")
    conn = connect(db_path)

    traders = parse_rows(client.leaderboard())
    uni = select(traders)
    conn.executemany("INSERT OR REPLACE INTO lb VALUES (?,?,?,?,?,?,?)",
                     [(today, t.address, t.account_value, w, p.get("pnl"), p.get("roi"), p.get("vlm"))
                      for t in uni for w, p in t.perf.items()])
    conn.commit()
    last = dict(conn.execute("SELECT address, fetched_ms FROM fetched WHERE error IS NULL"))
    stale = now_ms - refresh_days * DAY_MS
    todo = [t.address for t in uni if t.address not in last]
    todo += sorted((a for a in (t.address for t in uni) if a in last and last[a] < stale), key=last.get)
    if limit:
        todo = todo[:limit]
    log.info("leaderboard %d rows, universe %d, to fetch %d", len(traders), len(uni), len(todo))

    done = errors = points = 0
    for addr in todo:
        if time.time() > t_end:
            break
        try:
            n = save_curve(conn, addr, client.portfolio(addr))
            conn.execute("INSERT OR REPLACE INTO fetched VALUES (?,?,?,NULL)", (addr, int(time.time() * 1000), n))
            points += n
        except Exception as e:  # keep going; retried next run
            errors += 1
            conn.execute("INSERT OR REPLACE INTO fetched VALUES (?,?,0,?)", (addr, int(time.time() * 1000), str(e)[:200]))
        done += 1
        if done % 200 == 0:
            conn.commit()
            log.info("%d/%d fetched (%d errors)", done, len(todo), errors)
    conn.commit()
    remaining = len(todo) - done
    conn.close()
    out = {"universe": len(uni), "fetched": done, "errors": errors, "points": points, "remaining": remaining}
    log.info("done %s", out)
    return out


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="data/universe.sqlite")
    ap.add_argument("--budget-minutes", type=float, default=330)
    ap.add_argument("--refresh-days", type=float, default=7)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--weight-per-minute", type=int, default=1100)
    ap.add_argument("--remaining-file", help="write the number of wallets still to fetch here")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    out = run(a.db, HyperliquidClient(weight_per_minute=a.weight_per_minute), a.budget_minutes,
              a.refresh_days, limit=a.limit)
    if a.remaining_file:
        open(a.remaining_file, "w").write(str(out["remaining"]))


if __name__ == "__main__":
    main()
