"""Older trade history for the backtest, kept apart from the daily database.

The daily pull only goes back 30 days per wallet. For a longer backtest we
backfill older fills, but only for wallets that could have ranked near the top
at some point in the window (screened on their PnL curves alone), since
Hyperliquid serves each wallet's last 10,000 fills at most and pulling every
wallet would take hours.

Stored in data/history.sqlite (release asset history.sqlite.gz):
    fills     same columns as the main fills table
    coverage  per wallet: requested start, earliest fill fetched, and from when
              its positions are fully known (later than requested if the
              10,000-fill limit cut the history off)
"""

from __future__ import annotations

import logging
import math
import sqlite3
from dataclasses import replace

import numpy as np
import pandas as pd

from . import scoring

log = logging.getLogger("lcr.history")
DAY_MS = 86_400_000
FILL_CAP = 10_000

SCHEMA = """
CREATE TABLE IF NOT EXISTS fills (
    address TEXT NOT NULL, tid INTEGER NOT NULL,
    time_ms INTEGER NOT NULL, coin TEXT NOT NULL, side TEXT, px REAL, sz REAL,
    dir TEXT, start_position REAL, closed_pnl REAL, fee REAL, fee_token TEXT, builder_fee REAL,
    crossed INTEGER, oid INTEGER, hash TEXT,
    PRIMARY KEY (address, tid)
);
CREATE TABLE IF NOT EXISTS coverage (
    address TEXT PRIMARY KEY, requested_from_ms INTEGER, earliest_fill_ms INTEGER,
    known_from_ms INTEGER, fills INTEGER, capped INTEGER
);
"""


def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    return conn


def candidates(data: dict, start_ms: int, end_ms: int, every_days: int = 3, per_cutoff: int = 40) -> list[str]:
    """Wallets that rank in the top `per_cutoff` at any cutoff, judged on PnL curves alone
    (activity, leverage and copy-drawdown filters relaxed, since those need fills)."""
    relaxed = replace(scoring.ScoreRules(), min_fills_30d=0, max_effective_leverage=math.inf,
                      max_copy_drawdown=math.inf)
    hf = set(data["wallets"].loc[data["wallets"].high_frequency == 1, "address"])
    out: dict[str, None] = {}
    for t in range(start_ms, end_ms, every_days * DAY_MS):
        snap = {
            "wallets": data["wallets"], "curves": data["curves"][data["curves"].t_ms <= t],
            "leaderboard": data["leaderboard"].iloc[0:0],
            "accounts": pd.DataFrame(columns=["address", "account_value", "total_ntl_pos"]),
            "positions": pd.DataFrame(columns=["address", "coin", "szi", "position_value", "leverage"]),
            "fills": data["fills"].iloc[0:0],
        }
        m = scoring.wallet_metrics(snap, now_ms=t)
        if m.empty:
            continue
        s = scoring.score(m, relaxed)
        top = s[s.passes & ~s.address.isin(hf)].head(per_cutoff)
        out.update(dict.fromkeys(top.address))
    return list(out)


def backfill(client, conn, wallets: list[str], start_ms: int, recent: pd.DataFrame, max_pages: int = 5) -> dict:
    """Fetch fills from start_ms forward until they meet what the main database already
    holds. `recent` is indexed by address with columns first_ms and n (its stored fills)."""
    recent_first = recent["first_ms"].to_dict()
    recent_n = recent["n"].to_dict()
    done = {r[0] for r in conn.execute("SELECT address FROM coverage WHERE requested_from_ms <= ?", (start_ms,))}
    stats = {"wallets": 0, "fills": 0, "capped": 0, "skipped": len([w for w in wallets if w in done])}
    for i, a in enumerate(w for w in wallets if w not in done):
        stop_at = recent_first.get(a, 2**62)
        got, cursor = {}, start_ms
        try:
            for _ in range(max_pages):
                page = client.user_fills_by_time(a, cursor)
                for f in page:
                    got[f["tid"]] = f
                if len(page) < 2000 or max(f["time"] for f in page) >= stop_at:
                    break
                cursor = max(f["time"] for f in page)
        except Exception as e:
            log.warning("backfill %s failed: %s", a, e)
            continue
        fills = sorted(got.values(), key=lambda f: (f["time"], f["tid"]))
        conn.executemany("INSERT OR IGNORE INTO fills VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", [
            (a, f["tid"], f["time"], f["coin"], f.get("side"), _f(f.get("px")), _f(f.get("sz")), f.get("dir"),
             _f(f.get("startPosition")), _f(f.get("closedPnl")), _f(f.get("fee")), f.get("feeToken"),
             _f(f.get("builderFee")), int(bool(f.get("crossed"))), f.get("oid"), f.get("hash")) for f in fills])
        earliest = fills[0]["time"] if fills else None
        # Hyperliquid only serves the most recent 10,000 fills. If we got (close to) that many and
        # they start well after the requested date, older history was cut off.
        total = conn.execute("SELECT COUNT(*) FROM fills WHERE address=? AND time_ms < ?",
                             (a, stop_at)).fetchone()[0] + int(recent_n.get(a, 0))
        capped = bool(earliest and earliest > start_ms + DAY_MS and total >= 0.9 * FILL_CAP)
        known = earliest if capped else start_ms
        conn.execute("INSERT OR REPLACE INTO coverage VALUES (?,?,?,?,?,?)",
                     (a, start_ms, earliest, known, total, int(capped)))
        conn.commit()
        stats["wallets"] += 1
        stats["fills"] += len(fills)
        stats["capped"] += int(capped)
        if (i + 1) % 20 == 0:
            log.info("backfill %d wallets %s", i + 1, stats)
    return stats


def _f(x):
    try:
        return None if x is None else float(x)
    except (TypeError, ValueError):
        return None


def load(path: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    conn = connect(path)
    f = pd.read_sql("SELECT address, tid, time_ms, coin, side, px, sz, dir, start_position, closed_pnl, fee "
                    "FROM fills", conn)
    cov = pd.read_sql("SELECT * FROM coverage", conn)
    conn.close()
    return f, cov
