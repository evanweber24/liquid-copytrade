"""Build the expensive, strategy-independent inputs for strategy research once:
the position book, fill-based hourly prices, and each day's full scoring table.

    python scripts/research_cache.py --db data/hl.sqlite --history-db data/history.sqlite --out data/research.pkl.gz
"""
import argparse, gzip, logging, pickle, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from lcr import backtest as bt, scoring

DAY = bt.DAY_MS


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="data/hl.sqlite")
    ap.add_argument("--history-db", default="data/history.sqlite")
    ap.add_argument("--max-days", type=int, default=160)
    ap.add_argument("--out", default="data/research.pkl.gz")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    data, fills, known, t0 = bt.load_all(a.db, a.history_db)
    hf = set(data["wallets"].loc[data["wallets"].high_frequency == 1, "address"])
    book, check = bt.build_book(fills, data["positions"], skip_check=hf, known_from=known, t0=t0)
    prices = bt.hourly_fill_prices(data["fills"])
    now = int(data["runs"].started_ms.max())
    start = max((now - a.max_days * DAY) // DAY * DAY, t0 + 2 * DAY)
    scored = {}
    for day in range(start // DAY * DAY, now + 1, DAY):
        t = time.time()
        s, _ = bt.score_at(data, book, prices, day, scoring.ScoreRules())
        s["known"] = s.address.map(lambda x: book.known(x, day))
        scored[day] = s
        logging.info("%s %d passers (%.1fs)", __import__("pandas").Timestamp(day, unit="ms").date(), s.passes.sum(), time.time() - t)
    equity = scoring.equity_curve(data["curves"])
    with gzip.open(a.out, "wb") as fh:
        pickle.dump({"book": book, "prices": prices, "scored": scored, "equity": equity,
                     "start": start, "now": now, "check": check}, fh)
    print(a.out, check)


if __name__ == "__main__":
    main()
