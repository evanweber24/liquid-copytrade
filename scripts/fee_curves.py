"""Equity curves of the real-fills copy backtest (strict picks) at different fee levels.

Usage: python scripts/fee_curves.py --cache copy_new.pkl.gz --prices prices.pkl.gz --out DIR
"""
import argparse
import gzip
import json
import pickle
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "src"))
import copy_backtest as CB  # noqa: E402
import mirror as M  # noqa: E402

SETUPS = [  # label, changes to the base rules
    ("No fees, no delay (ideal)", dict(fee=0.0, slippage=0.0, book_slippage=False, delay_hours=0)),
    ("Liquid ~0.095%, hourly", dict(fee=0.00095)),
    ("Hyperliquid 0.045%, every 4h", dict(fee=0.00045, rebalance_hours=4)),
    ("Hyperliquid 0.045%, every 4h, 2x size", dict(fee=0.00045, rebalance_hours=4, copy_mult=2.0)),
    ("Limit orders 0.015%, hourly, 2x size", dict(fee=0.00015, copy_mult=2.0)),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", required=True)
    ap.add_argument("--prices", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    with gzip.open(a.cache) as f:
        r = pickle.load(f)
    with gzip.open(a.prices) as f:
        prices = pickle.load(f)
    rr = dict(r, scored=r["scored"]["strict"])
    d = M.Data(rr, prices)
    M.D = d
    base = M.MirrorRules(top_n=25, lev_cap=3.0, copy_mult=1.0, band=0.03, weight="score", rebalance_hours=1,
                         book_slippage=True, delay_hours=1)
    W = CB.exposures_book_norm(d, base)
    start, end = r["start"] // M.H * M.H + M.H, r["now"] // M.H * M.H
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    curves, stats = {}, []
    for label, ch in SETUPS:
        x = M.simulate(replace(base, **ch), W, start, end)
        c = pd.Series({t: v for t, v in x["curve"]})
        curves[label] = c
        stats.append({"setup": label, "return": x["return"], "max_drawdown": x["max_drawdown"],
                      "sharpe": x["sharpe"], "costs": x["fees"]})
        print(f"{label:42s} {x['return']:+.1%} dd {x['max_drawdown']:.1%} sharpe {x['sharpe']:.2f} costs ${x['fees']:.0f}")
    df = pd.DataFrame(curves)
    df.index = pd.to_datetime(df.index, unit="ms", utc=True)
    df.to_csv(out / "fee_curves.csv")
    (out / "fee_curves.json").write_text(json.dumps(stats, indent=1))


if __name__ == "__main__":
    main()
