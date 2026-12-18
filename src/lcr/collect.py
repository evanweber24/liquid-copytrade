"""Daily pull: leaderboard -> pick wallets -> positions, fills, PnL history -> SQLite.

Run:  python -m lcr.collect --db data/hl.sqlite
"""

from __future__ import annotations

import argparse
import csv
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from . import db
from .hl_api import HyperliquidClient
from .leaderboard import SelectionRules, eligible, parse_rows, select_for_tracking

log = logging.getLogger("lcr")
DAY_MS = 86_400_000


@dataclass
class Config:
    db_path: str = "data/hl.sqlite"
    liquid_wallets_csv: str = "data/liquid_wallets.csv"
    extra_wallets_file: str = "research/copy_candidates.txt"   # strict-rule copy candidates (Account 4)
    rules: SelectionRules = field(default_factory=SelectionRules)
    max_tracked: int = 950            # hard cap on wallets pulled per run
    sticky_days: int = 30             # keep tracking a wallet this long after it drops out of the rankings
    dexes: tuple[str, ...] = ("", "xyz")  # "" = main crypto DEX, "xyz" = HIP-3 stocks/indices/commodities
    initial_lookback_days: int = 30   # how far back to start fills for a newly tracked wallet
    max_fill_pages_new: int = 1       # 2,000 fills; a full page means "high frequency"
    max_fill_pages_existing: int = 3
    limit_wallets: int | None = None  # for smoke tests


def load_liquid_wallets(path: str) -> dict[str, str]:
    p = Path(path)
    if not p.exists():
        return {}
    with p.open(newline="") as fh:
        return {row["address"].strip().lower(): (row.get("display_name") or "").strip()
                for row in csv.DictReader(fh) if row.get("address")}


def load_extra_wallets(path: str) -> list[str]:
    p = Path(path)
    if not path or not p.exists():
        return []
    out = []
    for line in p.read_text().splitlines():
        a = line.split("#")[0].strip().lower()
        if a.startswith("0x") and a not in out:
            out.append(a)
    return out


def run(cfg: Config, client: HyperliquidClient | None = None, now_ms: int | None = None) -> dict:
    client = client or HyperliquidClient()
    now_ms = now_ms or int(time.time() * 1000)
    today = datetime.fromtimestamp(now_ms / 1000, tz=timezone.utc).strftime("%Y-%m-%d")
    conn = db.connect(cfg.db_path)
    run_id = db.start_run(conn, now_ms)

    # 1. Leaderboard -> eligible pool (snapshot saved for all of it)
    traders = parse_rows(client.leaderboard())
    pool = eligible(traders, cfg.rules)
    db.save_leaderboard(conn, today, pool)
    log.info("leaderboard rows=%d eligible=%d", len(traders), len(pool))

    # 2. Which wallets to pull in detail
    liquid = load_liquid_wallets(cfg.liquid_wallets_csv)
    names = {t.address: t.display_name for t in traders}
    on_board = {t.address for t in traders}
    selected = select_for_tracking(pool, cfg.rules, always={a for a in liquid if a in on_board})
    sticky = [a for a in db.recently_tracked(conn, now_ms - cfg.sticky_days * DAY_MS) if a not in set(selected)]
    tracked = (selected + sticky)[: cfg.max_tracked]
    # Liquid wallets not on the HL leaderboard still get tracked if there's room
    tracked += [a for a in liquid if a not in set(tracked)][: max(0, cfg.max_tracked - len(tracked))]
    extra = load_extra_wallets(cfg.extra_wallets_file)
    tracked += [a for a in extra if a not in set(tracked)][: max(0, cfg.max_tracked - len(tracked))]
    if cfg.limit_wallets:
        tracked = tracked[: cfg.limit_wallets]
    log.info("tracking %d wallets (%d selected, %d sticky, %d liquid)", len(tracked), len(selected), len(sticky), len(liquid))

    # 3. Which DEXs exist (skip configured ones that don't)
    try:
        live = set(client.perp_dexs())
        dexes = [d for d in cfg.dexes if d in live] or [""]
    except Exception as e:  # non-fatal; fall back to main DEX only
        log.warning("perpDexs failed (%s); main DEX only", e)
        dexes = [""]

    # 4. Per-wallet pulls
    stats = {"positions": 0, "fills": 0, "portfolio_points": 0, "errors": 0}
    for i, addr in enumerate(tracked, 1):
        try:
            db.upsert_wallet(conn, addr, now_ms, display_name=names.get(addr),
                             is_liquid=addr in liquid, liquid_name=liquid.get(addr) or None)
            for dex in dexes:
                stats["positions"] += db.save_clearinghouse(conn, run_id, addr, dex, client.clearinghouse_state(addr, dex))
            stats["portfolio_points"] += db.save_portfolio(conn, addr, client.portfolio(addr))
            last_fill, high_freq = db.wallet_state(conn, addr)
            if not high_freq:
                if last_fill is None:
                    start, pages = now_ms - cfg.initial_lookback_days * DAY_MS, cfg.max_fill_pages_new
                else:
                    start, pages = last_fill, cfg.max_fill_pages_existing
                fills, truncated = client.fills_since(addr, start, pages)
                stats["fills"] += db.save_fills(conn, addr, fills, truncated)
            conn.commit()
        except Exception as e:
            conn.rollback()
            stats["errors"] += 1
            log.warning("wallet %s failed: %s", addr, e)
        if i % 50 == 0:
            log.info("%d/%d wallets done %s", i, len(tracked), stats)

    db.finish_run(conn, run_id, int(time.time() * 1000), leaderboard_rows=len(traders),
                  pool_size=len(pool), tracked=len(tracked), errors=stats["errors"])
    conn.close()
    summary = {"run_id": run_id, "leaderboard_rows": len(traders), "pool": len(pool), "tracked": len(tracked),
               "dexes": dexes, **stats}
    log.info("done %s", summary)
    return summary


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--db", default=Config.db_path)
    ap.add_argument("--liquid-wallets", default=Config.liquid_wallets_csv)
    ap.add_argument("--extra-wallets", default=Config.extra_wallets_file)
    ap.add_argument("--max-tracked", type=int, default=Config.max_tracked)
    ap.add_argument("--limit-wallets", type=int, default=None, help="only pull the first N wallets (smoke test)")
    ap.add_argument("--weight-per-minute", type=int, default=1000)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = Config(db_path=args.db, liquid_wallets_csv=args.liquid_wallets, extra_wallets_file=args.extra_wallets,
                 max_tracked=args.max_tracked, limit_wallets=args.limit_wallets)
    summary = run(cfg, HyperliquidClient(weight_per_minute=args.weight_per_minute))
    if summary["tracked"] and summary["errors"] > summary["tracked"] / 2:
        raise SystemExit(f"too many wallet errors: {summary}")


if __name__ == "__main__":
    main()
