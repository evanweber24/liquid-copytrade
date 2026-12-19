"""Copy the picked traders' entries, but leave on our own terms.

Entries: every new round trip a picked trader opens (strict picks, real fills), copied at the
next hourly open (up to 1h late), fixed size `w` of equity per trade, total exposure capped at 3x.
Exits, tested on Jul 13 - Sep 30 and judged on Oct 1 - Dec 16:
* theirs: leave at the next hourly open after they close (optionally with our stop/target too)
* own:    stop-loss / profit target (hourly high-low, stop assumed first if both hit in an hour)
          and a maximum holding time
Costs: Hyperliquid taker 0.045% + order-book cost, both ways, plus hourly funding while held.
"""
from __future__ import annotations

import argparse
import gzip
import heapq
import itertools
import json
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]
import copy_improve as CI  # noqa: E402
import mirror as M  # noqa: E402

H, DAY = M.H, M.DAY


def exits(d, tr: pd.DataFrame, mode: str, stop, tp, max_h: int, fee: float) -> pd.DataFrame:
    """Per trade: entry hour, exit hour, net return (after costs) for one exit rule."""
    ke = np.searchsorted(d.hours, tr.t0.to_numpy(), side="right")          # next hourly open
    kt = np.searchsorted(d.hours, tr.t1.to_numpy(), side="right")          # hour after they close
    j = tr.j.astype(int).to_numpy()
    side = tr.side.to_numpy()
    nh = len(d.hours)
    out_k, out_r = np.empty(len(tr), dtype=int), np.full(len(tr), np.nan)
    slip = d.slip_rate(np.full(len(d.coins), 50.0))
    for i in range(len(tr)):
        k0 = ke[i]
        if k0 >= nh - 1:
            out_k[i] = nh
            continue
        px0 = d.open[k0, j[i]]
        last = min(nh - 1, kt[i] if mode == "theirs" else k0 + max_h)
        last = max(last, k0 + 1) if mode == "theirs" else last
        ex_px, ex_k = None, last
        s = side[i]
        for k in range(k0, last):
            o, hi, lo = d.open[k, j[i]], d.high[k, j[i]], d.low[k, j[i]]
            if stop is not None:
                sp = px0 * (1 - s * stop)
                if (s > 0 and o <= sp) or (s < 0 and o >= sp):
                    ex_px, ex_k = o, k
                    break
                if (s > 0 and lo <= sp) or (s < 0 and hi >= sp):
                    ex_px, ex_k = sp, k + 1
                    break
            if tp is not None:
                tpp = px0 * (1 + s * tp)
                if (s > 0 and hi >= tpp) or (s < 0 and lo <= tpp):
                    ex_px, ex_k = tpp, k + 1
                    break
        if ex_px is None:
            ex_px = d.open[min(last, nh - 1), j[i]]
        out_k[i] = ex_k
        fund = float(d.funding[k0:max(ex_k, k0 + 1), j[i]].sum())    # longs pay positive funding
        out_r[i] = s * (ex_px / px0 - 1) - 2 * (fee + slip[j[i]]) - s * fund
    return pd.DataFrame({"ke": ke, "kx": out_k, "r": out_r, "coin": tr.coin.to_numpy(), "mult": tr.mult.to_numpy()})


def portfolio(x: pd.DataFrame, start_k: int, end_k: int, w: float, cap: float = 3.0, sized=False) -> dict:
    x = x[(x.ke >= start_k) & (x.ke < end_k) & x.r.notna()].sort_values("ke")
    if sized:
        x = x[x.mult.notna()]
    eq, open_, curve, done, gross = 500.0, [], [], [], 0.0
    for row in x.itertuples():
        while open_ and open_[0][0] <= row.ke:
            k, size, r, coin, ww = heapq.heappop(open_)
            gross -= ww
            eq += size * r
            done.append((k, size * r, coin))
            curve.append((k, eq))
        ww = w * (row.mult if sized else 1.0)
        if gross + ww > cap:
            continue
        gross += ww
        heapq.heappush(open_, (min(row.kx, end_k), ww * eq, row.r, row.coin, ww))
    while open_:
        k, size, r, coin, _ = heapq.heappop(open_)
        eq += size * r
        done.append((k, size * r, coin))
        curve.append((k, eq))
    if not curve:
        return {"return": 0.0, "sharpe": 0.0, "max_drawdown": 0.0, "trades": 0}
    e = pd.Series([v for _, v in curve], index=[k for k, _ in curve]).groupby(level=0).last()
    daily = e.groupby(e.index // 24).last().pct_change().dropna()
    pk = np.maximum.accumulate(e.to_numpy())
    pnl = pd.DataFrame(done, columns=["k", "pnl", "coin"])
    profit = eq - 500
    best_trade = max(pnl.pnl.max(), 0)
    best_coin = max(pnl.groupby("coin").pnl.sum().max(), 0)
    days = (end_k - start_k) / 24
    return {"return": eq / 500 - 1, "sharpe": float(daily.mean() / daily.std() * np.sqrt(365)) if daily.std() > 0 else 0.0,
            "max_drawdown": float(np.max(1 - e.to_numpy() / pk)), "trades_per_day": len(pnl) / days,
            "win_rate": float((pnl.pnl > 0).mean()), "ex_best_trade": (profit - best_trade) / 500,
            "ex_best_coin": (profit - best_coin) / 500}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", required=True)
    ap.add_argument("--prices", required=True)
    ap.add_argument("--trips", required=True, help="trips.pkl from learn_winners.py")
    ap.add_argument("--split", default="2026-10-01")
    ap.add_argument("--out", required=True)
    ap.add_argument("--w", type=float, default=0.1)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    with gzip.open(a.cache) as f:
        r = pickle.load(f)
    with gzip.open(a.prices) as f:
        prices = pickle.load(f)
    d = M.Data(dict(r, scored=r["scored"]["strict"]), prices)
    CI.add_high_low(d, prices)
    tr = pd.read_pickle(a.trips)
    tr = tr[tr.j.notna()]
    tr = tr[~tr.j.astype(int).isin(d.excluded)].sort_values("t0").reset_index(drop=True)
    # conviction sizing: this trade's size vs the trader's median trade so far (past trades only)
    med = tr.groupby("address").ntl.transform(lambda x: x.expanding().median().shift(1))
    cnt = tr.groupby("address").cumcount()
    tr["mult"] = np.where(cnt >= 10, np.clip(tr.ntl / med, 0.25, 4.0), np.nan)
    start_k = int(np.searchsorted(d.hours, r["start"] // H * H + H))
    end_k = len(d.hours) - 1
    split_k = int(np.searchsorted(d.hours, int(pd.Timestamp(a.split, tz="UTC").value // 1_000_000)))
    print("trades", len(tr), flush=True)
    rows = []
    grid = [("theirs", s, t, 0) for s, t in itertools.product([None, 0.01, 0.02, 0.04], [None, 0.01, 0.02, 0.04, 0.08])]
    grid += [("own", s, t, h) for s, t, h in itertools.product([None, 0.01, 0.02, 0.04], [None, 0.01, 0.02, 0.04, 0.08],
                                                               [4, 12, 24, 72, 168])]
    for i, (mode, s, t, h) in enumerate(grid):
        x = exits(d, tr, mode, s, t, h, fee=0.00045)
        for ph, (k0, k1) in {"train": (start_k, split_k), "test": (split_k, end_k)}.items():
            for w, sized in ((a.w, False), (a.w * 2, False), (a.w * 0.5, True)):
                rows.append({"exit": mode, "stop": s, "target": t, "max_hold_h": h, "w": w, "sized": sized,
                             "phase": ph, "avg_trade_ret": float(x[(x.ke >= k0) & (x.ke < k1)].r.mean()),
                             **portfolio(x, k0, k1, w, sized=sized)})
        if i % 10 == 0:
            print(f"{i + 1}/{len(grid)}", flush=True)
            pd.DataFrame(rows).to_csv(out / "own_exits.csv", index=False)
    df = pd.DataFrame(rows)
    df.to_csv(out / "own_exits.csv", index=False)
    key = ["exit", "stop", "target", "max_hold_h", "w", "sized"]
    p = df.pivot_table(index=key, columns="phase", values=["return", "sharpe", "max_drawdown", "ex_best_trade",
                                                          "avg_trade_ret", "trades_per_day"], aggfunc="first", dropna=False)
    p.columns = [f"{b}_{a_}" for a_, b in p.columns]
    p = p.sort_values("train_sharpe", ascending=False)
    p.to_csv(out / "own_exits_summary.csv")
    print(p.head(15).round(3).to_string())
    base = df[(df.exit == "theirs") & df.stop.isna() & df.target.isna()]
    print("follow their exits:\n", base[["w", "sized", "phase", "return", "sharpe", "max_drawdown", "avg_trade_ret"]].round(4).to_string())


if __name__ == "__main__":
    main()
