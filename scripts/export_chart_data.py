"""Export equity curves and stats from the strategy research for the interactive chart.

    python scripts/export_chart_data.py --research data/research.pkl.gz --prices data/prices.pkl.gz \
        --out data/research/chart_data.json

Runs the mirror (live Account 2 rules), the mirror without BTC/ETH, the consensus trader
(live rules), the control strategies (20-day trend, always short, random traders) and
BTC buy-and-hold over the full window, all with the same $500 start, fees and funding.
"""
from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import controls as C  # noqa: E402
import mirror as M  # noqa: E402
import research as R  # noqa: E402

H, DAY = M.H, M.DAY
STATS = ("return", "max_drawdown", "sharpe", "fees", "funding", "trades", "return_ex_best_trade",
         "return_ex_best_coin", "best_trade", "best_coin")


def _stats(r):
    return {k: r.get(k) for k in STATS}


def _random(args):
    seed, phases = args
    W = C.exposures_random(C.MIRROR, seed, "any")
    rules = replace(C.MIRROR, weight="equal")
    out = {ph: M.simulate(rules, W, s, e) for ph, (s, e) in phases.items()}
    return [(t, round(v, 2)) for t, v in out["full"]["curve"]], {ph: _stats(r) for ph, r in out.items()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--research", default="data/research.pkl.gz")
    ap.add_argument("--prices", default="data/prices.pkl.gz")
    ap.add_argument("--split", default="2026-11-01")
    ap.add_argument("--seeds", type=int, default=12)
    ap.add_argument("--out", default="data/research/chart_data.json")
    a = ap.parse_args()
    M._init(a.research, a.prices)
    d = M.D
    split = int(pd.Timestamp(a.split, tz="UTC").value // 1_000_000)
    start, end = int(d.hours[1]), int(d.hours[-1])
    phases = {"train": (start, split), "test": (split, end), "full": (start, end)}

    series = {}

    def run(key, label, rules, W, group):
        out = {"label": label, "group": group}
        for ph, (s, e) in phases.items():
            r = M.simulate(rules, W, s, e)
            out[ph] = _stats(r)
            if ph == "full":
                out["curve"] = [(t, round(v, 2)) for t, v in r["curve"]]
                out["by_coin"] = {c: round(v, 2) for c, v in sorted(r["by_coin"].items(), key=lambda x: -x[1])}
        series[key] = out
        print(key, f"{out['full']['return']:+.1%}", flush=True)

    W, _ = d.exposures(C.MIRROR)
    run("mirror", "Mirror top 25 (live Account 2)", C.MIRROR, W, "strategy")
    run("mirror_ex", "Mirror, BTC/ETH left out", replace(C.MIRROR, exclude=("BTC", "ETH")), W, "strategy")
    run("trend20", "Trend 20-day BTC+ETH", replace(C.MIRROR, copy_mult=1.0), C.trend(20, 0.5), "control")
    run("short", "Always short BTC+ETH", replace(C.MIRROR, copy_mult=1.0), C.trend(20, 0.5, always_short=True),
        "control")

    # mirror's net and gross exposure over time (x equity), daily
    tgt = W * C.MIRROR.copy_mult
    g = np.abs(tgt).sum(1)
    scale = np.where(g > C.MIRROR.max_gross, C.MIRROR.max_gross / np.maximum(g, 1e-12), 1.0)
    tgt = tgt * scale[:, None]
    idx = np.arange(0, len(d.hours), 24)
    exposure = [(int(d.hours[i]), round(float(np.abs(tgt[i]).sum()), 3), round(float(tgt[i].sum()), 3)) for i in idx]

    # BTC buy and hold, 1x
    j = d.ci["BTC"]
    k0, k1 = np.searchsorted(d.hours, start), np.searchsorted(d.hours, end)
    c = pd.Series(d.close[k0:k1, j]).ffill().to_numpy()
    btc = [(int(d.hours[k0 + i]), round(500 * c[i] / c[0], 2)) for i in range(0, len(c), 6)]
    series["btc"] = {"label": "Hold BTC long, 1x", "group": "benchmark", "curve": btc}
    for ph, (s, e) in phases.items():
        cc = pd.Series(d.close[np.searchsorted(d.hours, s):np.searchsorted(d.hours, e), j]).ffill().to_numpy()
        pk = np.maximum.accumulate(cc)
        series["btc"][ph] = {"return": cc[-1] / cc[0] - 1, "max_drawdown": float(np.max(1 - cc / pk))}

    # consensus trader, live rules
    R._init(a.research, a.prices)
    cons = {}
    for ph, (s, e) in phases.items():
        cr = R.simulate(R.Signal(), R.paper.PaperRules(), s, e)
        ev = np.array([v for _, v in cr["equity_curve"]])
        cons[ph] = {"return": ev[-1] / 500 - 1, "max_drawdown": float(np.max(1 - ev / np.maximum.accumulate(ev))),
                    "sharpe": cr["sharpe"], "trades": len(cr["trade_log"])}
        if ph == "full":
            full = cr
    trades = [{k: (None if (isinstance(v, float) and np.isnan(v)) else v) for k, v in t.items()}
              for t in full["trade_log"]]
    series["consensus"] = {"label": "Consensus trader (live Account 1)", "group": "strategy",
                           "curve": full["equity_curve"], "trades": trades, **cons}
    print("consensus", f"{series['consensus']['full']['return']:+.1%}", flush=True)

    # random traders
    with ProcessPoolExecutor(4, initializer=C._init_worker, initargs=(a.research, a.prices, split)) as ex:
        rand = list(ex.map(_random, [(s, phases) for s in range(a.seeds)]))
    series["random"] = {"label": f"Random traders ({a.seeds} draws)", "group": "control",
                        "curves": [c for c, _ in rand], "draws": [r for _, r in rand]}
    for ph in phases:
        series["random"][ph] = {k: float(np.median([r[ph][k] for _, r in rand]))
                                for k in ("return", "max_drawdown", "sharpe")}
    print("random median", f"{series['random']['full']['return']:+.1%}")

    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps({"start": start, "end": end, "split": split, "series": series,
                                       "exposure": exposure}, default=str))
    print(a.out)


if __name__ == "__main__":
    main()
