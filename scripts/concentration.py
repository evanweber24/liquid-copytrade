"""Concentration check (Evan's 40% rule), run on the mirror and its benchmarks.

1. Trader filter: traders whose biggest closed trade is over 40% of their 90-day profit
   are dropped (ScoreRules.max_top_trade_share). Compares the mirror with and without it,
   using two research caches built by research_cache.py (before and after the rule).
2. Strategy check: a strategy only counts as working if it still makes money with its
   single best trade removed, and with its best coin removed.
3. Mirror with BTC and ETH left out, to see what's left without the crash.
4. The 20-day BTC+ETH trend rule as the benchmark.

    python scripts/concentration.py --old data/research_nofilter.pkl.gz --new data/research_conc.pkl.gz \\
        --prices data/prices.pkl.gz --out data/research/concentration.json
"""
from __future__ import annotations

import argparse
import gzip
import json
import pickle
import sys
from dataclasses import replace
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import controls as C  # noqa: E402
import mirror as M  # noqa: E402
from lcr import riskstats  # noqa: E402

H = M.H


def windows(r, split):
    s = int(pd.Timestamp(split, tz="UTC").value // 1_000_000)
    start, end = r["start"] // H * H + H, r["now"] // H * H
    return {"train": (start, s), "test": (s, end), "full": (start, end)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--old", required=True)
    ap.add_argument("--new", required=True)
    ap.add_argument("--prices", required=True)
    ap.add_argument("--split", default="2026-11-01")
    ap.add_argument("--out", default="data/research/concentration.json")
    a = ap.parse_args()
    base = C.MIRROR
    no_majors = replace(base, exclude=("BTC", "ETH"))
    results = []
    for cache, label in ((a.old, "no trader filter"), (a.new, "40% trader filter")):
        M._init(cache, a.prices)
        with gzip.open(cache) as f:
            win = windows(pickle.load(f), a.split)
        W, _ = M.D.exposures(base)
        runs = [(f"mirror, {label}", base, W), (f"mirror ex BTC/ETH, {label}", no_majors, W)]
        if label.startswith("40"):
            runs.append(("trend 20d BTC+ETH", replace(base, copy_mult=1.0), C.trend(20, 0.5)))
        for name, rules, w in runs:
            for phase, (s, e) in win.items():
                res = M.simulate(rules, w, s, e)
                res.pop("curve")
                results.append({"strategy": name, "phase": phase, **res})
                print(f"{name:40s} {phase:5s} ret {res['return']:+.1%} dd {res['max_drawdown']:.1%} "
                      f"sharpe {res['sharpe']:.2f} | ex best trade {res['return_ex_best_trade']:+.1%} "
                      f"({res['best_trade'][0]}) ex best coin {res['return_ex_best_coin']:+.1%} "
                      f"({res['best_coin'][0]}) trades {res['trades']} | sortino {res['sortino']:.2f} "
                      f"VaR95 {res['var_95']:.1%} | MC {riskstats.mc_line(res['monte_carlo'])}", flush=True)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(results, indent=1, default=str))


if __name__ == "__main__":
    main()
