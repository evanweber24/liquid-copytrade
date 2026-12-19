"""Stress tests for Account 4 (low-fee copy of the stricter picks) on real fills.

* Month by month, and every 30-day window, Jul 13 - Dec 16 2026.
* Robustness: adjustment interval, band, delay, size.
* Risk controls (picked on Jul-Sep, judged on Oct-Dec): smaller size when BTC is choppy,
  pause after a losing streak.
* Split by market: crypto vs stocks/indices/commodities (xyz: markets).
* Deflated Sharpe: how good the Sharpe is after allowing for how many variants we tried.
Funding is charged hourly in every run.
"""
from __future__ import annotations

import argparse
import gzip
import itertools
import json
import pickle
import sys
from math import e as E
from pathlib import Path

import numpy as np
import pandas as pd
from statistics import NormalDist

_N = NormalDist()


class norm:  # noqa: N801  (tiny stand-in, avoids a scipy dependency)
    ppf = staticmethod(_N.inv_cdf)
    cdf = staticmethod(_N.cdf)

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]
import copy_improve as CI  # noqa: E402
import mirror as M  # noqa: E402

H, DAY = M.H, M.DAY


def deflated_sharpe(daily: pd.Series, trial_sharpes_ann: np.ndarray, n_trials: int) -> dict:
    sr = daily.mean() / daily.std()
    T = len(daily)
    sk, ku = float(daily.skew()), float(daily.kurt() + 3)
    v = np.var(trial_sharpes_ann / np.sqrt(365))
    g = 0.5772156649
    sr0 = np.sqrt(v) * ((1 - g) * norm.ppf(1 - 1 / n_trials) + g * norm.ppf(1 - 1 / (n_trials * E)))
    z = (sr - sr0) * np.sqrt(T - 1) / np.sqrt(1 - sk * sr + (ku - 1) / 4 * sr ** 2)
    return {"sharpe_ann": float(sr * np.sqrt(365)), "bar_ann": float(sr0 * np.sqrt(365)), "trials": n_trials,
            "dsr": float(norm.cdf(z)), "days": T}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", required=True)
    ap.add_argument("--prices", required=True)
    ap.add_argument("--contrib", required=True, help="contributions.pkl from copy_improve.py")
    ap.add_argument("--trials", nargs="*", default=[], help="csv files of other variants tried (sharpe column)")
    ap.add_argument("--extra-trials", type=int, default=60, help="variants tried earlier without a saved table")
    ap.add_argument("--split", default="2026-10-01")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    with gzip.open(a.cache) as f:
        r = pickle.load(f)
    with gzip.open(a.prices) as f:
        prices = pickle.load(f)
    d = M.Data(dict(r, scored=r["scored"]["strict"]), prices)
    M.D = d
    CI.add_high_low(d, prices)
    C = pd.read_pickle(a.contrib)
    W = CI.build_W(C, len(d.hours), len(d.coins))
    start, end = r["start"] // H * H + H, r["now"] // H * H
    split = int(pd.Timestamp(a.split, tz="UTC").value // 1_000_000)
    base = dict(rebalance_hours=4, band=0.03, copy_mult=1.0, delay_hours=1)
    res = {}

    full = CI.simulate(d, W, start, end, **base)
    eq = pd.Series([v for _, v in full["curve"]], index=pd.to_datetime([t for t, _ in full["curve"]], unit="ms", utc=True))
    eq.to_csv(out / "account4_equity.csv")
    monthly = eq.resample("ME").last().pct_change()
    monthly.iloc[0] = eq.resample("ME").last().iloc[0] / 500 - 1
    res["monthly"] = {str(k.date())[:7]: float(v) for k, v in monthly.items()}
    dd = eq.resample("D").last()
    roll = (dd / dd.shift(30) - 1).dropna()
    res["rolling_30d"] = {"min": float(roll.min()), "median": float(roll.median()), "max": float(roll.max()),
                          "share_positive": float((roll > 0).mean())}
    res["full"] = {k: full[k] for k in ("return", "max_drawdown", "sharpe", "ex_best_trade", "ex_best_coin", "costs")}
    print(json.dumps(res, indent=1, default=float), flush=True)

    # robustness
    rows = []
    for rb, band, delay, mult in itertools.product([1, 2, 4, 8, 12], [0.01, 0.03, 0.06], [0, 1, 2], [1.0, 2.0]):
        for ph, (s, e) in {"train": (start, split), "test": (split, end), "full": (start, end)}.items():
            x = CI.simulate(d, W, s, e, rebalance_hours=rb, band=band, copy_mult=mult, delay_hours=delay)
            x.pop("curve")
            rows.append({"rebalance_h": rb, "band": band, "delay_h": delay, "mult": mult, "phase": ph, **x})
    rob = pd.DataFrame(rows)
    rob.to_csv(out / "robustness.csv", index=False)
    fr = rob[rob.phase == "full"]
    res["robustness"] = {"share_positive_full": float((fr["return"] > 0).mean()),
                         "share_positive_test": float((rob[rob.phase == "test"]["return"] > 0).mean()),
                         "median_full": float(fr["return"].median()), "worst_full": float(fr["return"].min()),
                         "best_full": float(fr["return"].max()),
                         "by_delay_full": fr.groupby("delay_h")["return"].median().to_dict(),
                         "by_rebalance_full": fr.groupby("rebalance_h")["return"].median().to_dict()}
    print("robustness", res["robustness"], flush=True)

    # risk controls
    rows = []
    for cs, pdd in itertools.product([None, 0.5, 0.25], [None, 0.03, 0.05, 0.08]):
        for ph, (s, e) in {"train": (start, split), "test": (split, end), "full": (start, end)}.items():
            x = CI.simulate(d, W, s, e, choppy_scale=cs, pause_dd=pdd, **base)
            x.pop("curve")
            rows.append({"choppy_scale": cs, "pause_dd": pdd, "phase": ph, **x})
    rc = pd.DataFrame(rows)
    rc.to_csv(out / "risk_controls.csv", index=False)
    piv = rc.pivot_table(index=["choppy_scale", "pause_dd"], columns="phase", values=["return", "sharpe", "max_drawdown"],
                         aggfunc="first", dropna=False)
    piv.columns = [f"{b}_{a_}" for a_, b in piv.columns]
    best = piv.sort_values("train_sharpe", ascending=False).iloc[0]
    res["risk_controls"] = {"picked_on_train": [None if pd.isna(x) else x for x in best.name],
                            "picked": best.round(4).to_dict(),
                            "none": piv.loc[(np.nan, np.nan)].round(4).to_dict() if (np.nan, np.nan) in piv.index else None}
    print(piv.round(4).to_string(), flush=True)

    # split by market
    xyz = np.array([c.startswith("xyz:") or ":" in c for c in d.coins])
    rows = []
    for name, mask in {"crypto": ~xyz, "stocks/indices/commodities": xyz, "all": None}.items():
        for ph, (s, e) in {"train": (start, split), "test": (split, end), "full": (start, end)}.items():
            x = CI.simulate(d, W, s, e, coins_mask=mask, **base)
            x.pop("curve")
            rows.append({"markets": name, "phase": ph, **x})
    sp = pd.DataFrame(rows)
    sp.to_csv(out / "market_split.csv", index=False)
    res["market_split"] = sp.pivot_table(index="markets", columns="phase", values="return").round(4).to_dict()
    print(sp[["markets", "phase", "return", "sharpe", "max_drawdown", "ex_best_coin"]].round(4).to_string(), flush=True)

    # deflated Sharpe
    sh = [rob.loc[rob.phase == "full", "sharpe"].to_numpy(), rc.loc[rc.phase == "full", "sharpe"].to_numpy()]
    n = len(sh[0]) + len(sh[1]) + a.extra_trials
    for f in a.trials:
        t = pd.read_csv(f)
        col = t[t.phase == "full"] if "phase" in t and (t.phase == "full").any() else t
        sh.append(col["sharpe"].dropna().to_numpy())
        n += len(col)
    allsh = np.concatenate(sh)
    daily = eq.resample("D").last().pct_change().dropna()
    res["deflated_sharpe"] = deflated_sharpe(daily, allsh, n)
    print("DSR", res["deflated_sharpe"], flush=True)
    (out / "account4_stress.json").write_text(json.dumps(res, indent=1, default=float))


if __name__ == "__main__":
    main()
