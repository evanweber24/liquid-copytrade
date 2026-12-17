"""SQLite storage. One file, append-only snapshots plus de-duplicated fills."""

from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    started_ms    INTEGER NOT NULL,
    finished_ms   INTEGER,
    leaderboard_rows INTEGER,
    pool_size     INTEGER,
    tracked       INTEGER,
    errors        INTEGER DEFAULT 0
);

-- Every wallet we've ever tracked, plus labels.
CREATE TABLE IF NOT EXISTS wallets (
    address       TEXT PRIMARY KEY,
    display_name  TEXT,
    is_liquid     INTEGER NOT NULL DEFAULT 0,   -- seen on Liquid's leaderboard
    liquid_name   TEXT,
    high_frequency INTEGER NOT NULL DEFAULT 0,  -- too many fills to page through; likely a bot/MM
    first_tracked_ms INTEGER,
    last_tracked_ms  INTEGER,
    last_fill_ms  INTEGER                       -- cursor for incremental fill pulls
);

-- Daily leaderboard numbers for the whole eligible pool (not just tracked wallets).
CREATE TABLE IF NOT EXISTS leaderboard_snapshots (
    snapshot_date TEXT NOT NULL,                -- YYYY-MM-DD (UTC)
    address       TEXT NOT NULL,
    account_value REAL,
    period        TEXT NOT NULL,                -- day | week | month | allTime
    pnl REAL, roi REAL, vlm REAL,
    PRIMARY KEY (snapshot_date, address, period)
);

-- Account summary per DEX per run.
CREATE TABLE IF NOT EXISTS account_snapshots (
    run_id INTEGER NOT NULL, ts_ms INTEGER NOT NULL, address TEXT NOT NULL, dex TEXT NOT NULL,
    account_value REAL, total_ntl_pos REAL, total_margin_used REAL, withdrawable REAL,
    PRIMARY KEY (run_id, address, dex)
);

-- Open positions per run.
CREATE TABLE IF NOT EXISTS position_snapshots (
    run_id INTEGER NOT NULL, ts_ms INTEGER NOT NULL, address TEXT NOT NULL, dex TEXT NOT NULL,
    coin TEXT NOT NULL,
    szi REAL,                                   -- signed size: + long, - short
    entry_px REAL, position_value REAL, unrealized_pnl REAL, return_on_equity REAL,
    leverage_type TEXT, leverage REAL, liquidation_px REAL, margin_used REAL,
    cum_funding_all_time REAL,
    PRIMARY KEY (run_id, address, dex, coin)
);

CREATE TABLE IF NOT EXISTS fills (
    address TEXT NOT NULL, tid INTEGER NOT NULL,
    time_ms INTEGER NOT NULL, coin TEXT NOT NULL, side TEXT, px REAL, sz REAL,
    dir TEXT, start_position REAL, closed_pnl REAL, fee REAL, fee_token TEXT, builder_fee REAL,
    crossed INTEGER, oid INTEGER, hash TEXT,
    PRIMARY KEY (address, tid)
);
CREATE INDEX IF NOT EXISTS fills_time ON fills(address, time_ms);

-- Account value and PnL curves from the portfolio endpoint.
CREATE TABLE IF NOT EXISTS portfolio_history (
    address TEXT NOT NULL, period TEXT NOT NULL, kind TEXT NOT NULL,  -- kind: account_value | pnl
    t_ms INTEGER NOT NULL, value REAL,
    PRIMARY KEY (address, period, kind, t_ms)
);
"""


def connect(path: str | Path) -> sqlite3.Connection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    return conn


def _f(x):
    try:
        return None if x is None else float(x)
    except (TypeError, ValueError):
        return None


def start_run(conn, started_ms: int) -> int:
    cur = conn.execute("INSERT INTO runs(started_ms) VALUES (?)", (started_ms,))
    conn.commit()
    return cur.lastrowid


def finish_run(conn, run_id: int, finished_ms: int, **counts) -> None:
    cols = ", ".join(f"{k}=?" for k in counts)
    conn.execute(f"UPDATE runs SET finished_ms=?, {cols} WHERE run_id=?",
                 (finished_ms, *counts.values(), run_id))
    conn.commit()


def save_leaderboard(conn, snapshot_date: str, traders) -> None:
    conn.executemany(
        "INSERT OR REPLACE INTO leaderboard_snapshots VALUES (?,?,?,?,?,?,?)",
        [(snapshot_date, t.address, t.account_value, w, p.get("pnl"), p.get("roi"), p.get("vlm"))
         for t in traders for w, p in t.perf.items()])
    conn.commit()


def upsert_wallet(conn, address: str, now_ms: int, display_name=None, is_liquid=False, liquid_name=None) -> None:
    conn.execute("""
        INSERT INTO wallets(address, display_name, is_liquid, liquid_name, first_tracked_ms, last_tracked_ms)
        VALUES (?,?,?,?,?,?)
        ON CONFLICT(address) DO UPDATE SET
            display_name = COALESCE(excluded.display_name, wallets.display_name),
            is_liquid = MAX(wallets.is_liquid, excluded.is_liquid),
            liquid_name = COALESCE(excluded.liquid_name, wallets.liquid_name),
            last_tracked_ms = excluded.last_tracked_ms
    """, (address, display_name, int(is_liquid), liquid_name, now_ms, now_ms))


def recently_tracked(conn, since_ms: int) -> list[str]:
    return [r[0] for r in conn.execute("SELECT address FROM wallets WHERE last_tracked_ms >= ?", (since_ms,))]


def wallet_state(conn, address: str) -> tuple[int | None, bool]:
    row = conn.execute("SELECT last_fill_ms, high_frequency FROM wallets WHERE address=?", (address,)).fetchone()
    return (row[0], bool(row[1])) if row else (None, False)


def save_clearinghouse(conn, run_id: int, address: str, dex: str, state: dict) -> int:
    ts = state.get("time")
    ms = state.get("marginSummary") or {}
    conn.execute("INSERT OR REPLACE INTO account_snapshots VALUES (?,?,?,?,?,?,?,?)",
                 (run_id, ts, address, dex, _f(ms.get("accountValue")), _f(ms.get("totalNtlPos")),
                  _f(ms.get("totalMarginUsed")), _f(state.get("withdrawable"))))
    rows = []
    for ap in state.get("assetPositions") or []:
        p = ap.get("position") or {}
        lev = p.get("leverage") or {}
        rows.append((run_id, ts, address, dex, p.get("coin"), _f(p.get("szi")), _f(p.get("entryPx")),
                     _f(p.get("positionValue")), _f(p.get("unrealizedPnl")), _f(p.get("returnOnEquity")),
                     lev.get("type"), _f(lev.get("value")), _f(p.get("liquidationPx")), _f(p.get("marginUsed")),
                     _f((p.get("cumFunding") or {}).get("allTime"))))
    conn.executemany("INSERT OR REPLACE INTO position_snapshots VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    return len(rows)


def save_fills(conn, address: str, fills: list[dict], high_frequency: bool) -> int:
    conn.executemany("INSERT OR IGNORE INTO fills VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", [
        (address, f["tid"], f["time"], f["coin"], f.get("side"), _f(f.get("px")), _f(f.get("sz")),
         f.get("dir"), _f(f.get("startPosition")), _f(f.get("closedPnl")), _f(f.get("fee")),
         f.get("feeToken"), _f(f.get("builderFee")), int(bool(f.get("crossed"))), f.get("oid"), f.get("hash"))
        for f in fills])
    last = max((f["time"] for f in fills), default=None)
    conn.execute("""UPDATE wallets SET
                      last_fill_ms = COALESCE(?, last_fill_ms),
                      high_frequency = MAX(high_frequency, ?)
                    WHERE address=?""", (last, int(high_frequency), address))
    return len(fills)


def save_portfolio(conn, address: str, portfolio: list) -> int:
    """allTime/perpAllTime curves accumulate across runs. Shorter windows (day, week,
    month, ...) are measured from their own window start, so we keep only the latest
    pull of those, which keeps each one on a single consistent baseline."""
    conn.execute("DELETE FROM portfolio_history WHERE address=? AND period NOT IN ('allTime','perpAllTime')",
                 (address,))
    rows = []
    for window, data in portfolio or []:
        for kind, key in (("account_value", "accountValueHistory"), ("pnl", "pnlHistory")):
            for t, v in data.get(key) or []:
                rows.append((address, window, kind, int(t), _f(v)))
    conn.executemany("INSERT OR REPLACE INTO portfolio_history VALUES (?,?,?,?,?)", rows)
    return len(rows)
