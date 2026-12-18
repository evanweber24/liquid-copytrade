"""Control tests for the mirror strategy: is it trader skill, or just momentum?

1. Random traders: mirror 25 traders picked at random each day from those who FAILED
   our filters (high-frequency bots excluded), same sizing and rebalancing. Many seeds.
2. Simple trend-following on BTC and ETH: long or short each depending on its own
   trailing return, sized to the mirror's typical exposure, rebalanced daily, same fees.

    python scripts/controls.py --research data/research.pkl.gz --prices data/prices.pkl.gz
"""
from __future__ import annotations

import argparse
import gzip
import json
import pickle
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mirror as M  # noqa: E402

H, DAY = M.H, M.DAY
MIRROR = M.MirrorRules(top_n=25, lev_cap=7.0, copy_mult=0.5, band=0.15, weight="score", rebalance_hours=24)


def exposures_random(rules: M.MirrorRules, seed: int, pool: str) -> np.ndarray:
    """Like Data.exposures, but the traders are drawn at random each day."""
    d = M.D
    W = np.zeros((len(d.hours), len(d.coins)))
    picks = {}
    for k, h in enumerate(d.hours):
        day = int(h // DAY * DAY)
        s = d.scored.get(day)
        if s is None:
            continue
        if day not in picks:
            hf = s.fail_reasons.fillna("").str.contains("high frequency")
            cand = s[s.known & ~hf & ((~s.passes) if pool == "failed" else True)]
            rng = np.random.default_rng(seed * 100_003 + day // DAY)
            n = min(rules.top_n * 3, len(cand))
            picks[day] = list(rng.choice(cand.address.to_numpy(), size=n, replace=False)) if n else []
        addrs = picks[day]
        pos = d.book.at(addrs, int(h))
        i = d.px_fill.index.searchsorted(h, side="right") - 1
        px = d.px_fill.iloc[i] if i >= 0 else pd.Series(dtype=float)
        pos["value"] = np.sign(pos.szi) * (pos.szi.abs() * pos.coin.map(px)).fillna(0.0)
        chosen = []
        for a in addrs:
            av = d.acct(a, int(h))
            if not av or np.isnan(av) or av <= 0:
                continue
            p = pos[pos.address == a]
            if rules.lev_cap is not None and p.value.abs().sum() / av > rules.lev_cap:
                continue
            chosen.append((a, av, p))
            if len(chosen) == rules.top_n:
                break
        for a, av, p in chosen:
            for coin, v in zip(p.coin, p.value):
                j = d.ci.get(coin)
                if j is not None and j not in d.excluded:
                    W[k, j] += v / av / len(chosen)
    return W


def trend(lookback_days: int, gross: float, coins=("BTC", "ETH"), always_short: bool = False) -> np.ndarray:
    d = M.D
    W = np.zeros((len(d.hours), len(d.coins)))
    for coin in coins:
        j = d.ci[coin]
        c = pd.Series(d.close[:, j])
        past = c.shift(lookback_days * 24)
        sig = -1.0 if always_short else np.sign((c.shift(1) / past.shift(1) - 1).fillna(0)).to_numpy()
        W[:, j] = sig * gross / len(coins)
    return W


def _run(args):
    kind, param, start, end = args
    if kind == "random":
        seed, pool, _ = param
        W = exposures_random(MIRROR, seed, pool)
        rules = replace(MIRROR, weight="equal")
    else:
        W, rules = param, replace(MIRROR, copy_mult=1.0)
    out = {}
    for name, (a, b) in {"train": (start, M.SPLIT), "test": (M.SPLIT, end), "full": (start, end)}.items():
        r = M.simulate(rules, W, a, b)
        out[name] = {k: r[k] for k in ("return", "max_drawdown", "sharpe", "sortino", "var_95", "fees")}
    return kind, str(param[:2] if kind == "random" else ""), out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--research", default="data/research.pkl.gz")
    ap.add_argument("--prices", default="data/prices.pkl.gz")
    ap.add_argument("--split", default="2026-11-01")
    ap.add_argument("--seeds", type=int, default=20)
    ap.add_argument("--out", default="data/research/controls.json")
    a = ap.parse_args()
    M._init(a.research, a.prices)
    d = M.D
    M.SPLIT = int(pd.Timestamp(a.split, tz="UTC").value // 1_000_000)
    start, end = d.hours[1], d.hours[-1]

    res = {}
    # the strategy itself
    W, _ = d.exposures(MIRROR)
    res["mirror (our top 25)"] = {n: {k: M.simulate(MIRROR, W, s, e)[k] for k in ("return", "max_drawdown", "sharpe", "sortino", "var_95", "fees")}
                                  for n, (s, e) in {"train": (start, M.SPLIT), "test": (M.SPLIT, end),
                                                    "full": (start, end)}.items()}
    # trend-following and always-short at the mirror's typical exposure (~0.5x gross)
    for lb in (10, 20, 50):
        Wt = trend(lb, 0.5)
        res[f"trend BTC+ETH, {lb}-day"] = _run(("trend", Wt, start, end))[2]
    res["always short BTC+ETH"] = _run(("trend", trend(20, 0.5, always_short=True), start, end))[2]

    # random traders (many seeds), in parallel
    M.SPLIT_VALUE = M.SPLIT
    jobs = [("random", (s, pool, None), start, end) for pool in ("failed", "any") for s in range(a.seeds)]
    with ProcessPoolExecutor(4, initializer=_init_worker, initargs=(a.research, a.prices, M.SPLIT)) as ex:
        rand = list(ex.map(_run, jobs))
    for pool in ("failed", "any"):
        rows = [o for k, p, o in rand if pool in p]
        res[f"random traders ({pool}), {len(rows)} draws"] = {
            n: {"median_return": float(np.median([r[n]["return"] for r in rows])),
                "p90_return": float(np.percentile([r[n]["return"] for r in rows], 90)),
                "share_beating_mirror": float(np.mean([r[n]["return"] >= res["mirror (our top 25)"][n]["return"]
                                                       for r in rows])),
                "median_max_drawdown": float(np.median([r[n]["max_drawdown"] for r in rows]))}
            for n in ("train", "test", "full")}
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(res, indent=1))
    for k, v in res.items():
        print(k, json.dumps({n: {m: round(x, 3) for m, x in vv.items()} for n, vv in v.items()}))


def _init_worker(rp, pp, split):
    M._init(rp, pp)
    M.SPLIT = split


if __name__ == "__main__":
    main()
