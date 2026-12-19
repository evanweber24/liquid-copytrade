"""What do the picked traders actually make money on, and can we trade that ourselves?

1. Their round trips (real fills, strict picks, only while they were picked): profit by market,
   side, entry hour (UTC), hold time and the move before entry ("setup").
2. Rules learned on Jul 13 - Sep 30, judged on Oct 1 - Dec 16, traded on hourly prices with
   Hyperliquid's 0.045% fee plus order-book cost:
   * Bucket rule: the K best (market, side, 4-hour entry window) buckets; enter at the window's
     start every day, hold H hours. Compared with randomly chosen buckets.
   * Setup rule: on the markets they trade most, after a move of at least X% over 4 hours,
     follow or fade it (whichever their own trades favoured in training), hold H hours.
"""
from __future__ import annotations

import argparse
import gzip
import itertools
import json
import pickle
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]
import copy_improve as CI  # noqa: E402
import mirror as M  # noqa: E402
from lcr import scoring  # noqa: E402

H, DAY = M.H, M.DAY


def picked_days(scored: dict, top_n=25) -> dict[str, set]:
    out: dict[str, set] = {}
    for day, p in scored.items():
        for a in p[p.known].head(top_n).address:
            out.setdefault(a, set()).add(int(day))
    return out


def trips(history_db: str, picks: dict[str, set]) -> pd.DataFrame:
    con = sqlite3.connect(history_db)
    q = ",".join("?" * len(picks))
    f = pd.read_sql(f"SELECT address, time_ms, coin, side, px, sz, dir, start_position, closed_pnl, fee "
                    f"FROM fills WHERE address IN ({q})", con, params=list(picks))
    con.close()
    t = scoring.trade_pnls(f)
    t["open_ntl"] = np.where(t.dir.fillna("").str.startswith("Open"), t.px * t.sz, 0.0)
    first = t.groupby(["address", "trade"]).first()
    g = t.groupby(["address", "trade"]).agg(t0=("time_ms", "min"), t1=("time_ms", "max"), pnl=("closed_pnl", "sum"),
                                            fees=("fee", "sum"), ntl=("open_ntl", "sum"), n=("time_ms", "size"))
    g["coin"] = first.coin
    d = first.dir.fillna("")
    g["side"] = np.where(d.str.contains("> Short") | d.str.contains("Open Short") | (d == "Short"), -1,
                         np.where(d.str.contains("Long"), 1, np.where(first.side == "B", 1, -1)))
    g = g.reset_index()
    g["net"] = g.pnl - g.fees
    g = g[g.ntl > 0]
    g["ret"] = g.net / g.ntl
    g["hold_h"] = (g.t1 - g.t0) / H
    day = g.t0 // DAY * DAY
    g = g[[int(dd) in picks.get(a, ()) for a, dd in zip(g.address, day)]]
    return g.reset_index(drop=True)


def add_setup(tr: pd.DataFrame, d: M.Data) -> pd.DataFrame:
    k = np.searchsorted(d.hours, tr.t0.to_numpy(), side="right") - 1
    j = tr.coin.map(d.ci)
    prior = np.full(len(tr), np.nan)
    ok = j.notna().to_numpy() & (k >= 4)
    jj = j.fillna(0).astype(int).to_numpy()
    prior[ok] = d.open[k[ok], jj[ok]] / d.open[k[ok] - 4, jj[ok]] - 1
    return tr.assign(hour=pd.to_datetime(tr.t0, unit="ms").dt.hour, prior4h=prior * tr.side,
                     k=k, j=j)


def describe(tr: pd.DataFrame) -> dict:
    tot = tr.net.sum()
    by = lambda col: (tr.groupby(col).agg(trades=("net", "size"), profit=("net", "sum"), avg_ret=("ret", "mean"))
                      .assign(share=lambda x: x.profit / tot).sort_values("profit", ascending=False))
    hb = pd.cut(tr.hold_h, [0, 0.25, 1, 6, 24, 1e9], labels=["<15m", "15m-1h", "1-6h", "6-24h", ">1d"], include_lowest=True)
    sb = pd.cut(tr.prior4h, [-1, -0.02, -0.005, 0.005, 0.02, 1], labels=["after big move against", "small against",
                                                                          "flat", "small with", "after big move with"])
    return {"total": tot, "trades": len(tr), "coin": by("coin").head(12), "side": by("side"),
            "hour4": by(tr.hour // 4 * 4), "hold": by(hb), "setup": by(sb)}


def bucket_W(buckets, d: M.Data, hold_h: int, weight: float) -> np.ndarray:
    W = np.zeros((len(d.hours), len(d.coins)))
    hod = (d.hours // H) % 24
    for coin, side, h4 in buckets:
        j = d.ci.get(coin)
        if j is None or j in d.excluded:
            continue
        for k in np.flatnonzero(hod == h4):
            W[k:k + hold_h, j] += side * weight
    return W


def setup_W(d: M.Data, coins, thr: float, hold_h: int, mode: int, weight: float) -> np.ndarray:
    W = np.zeros((len(d.hours), len(d.coins)))
    for coin in coins:
        j = d.ci.get(coin)
        if j is None or j in d.excluded:
            continue
        o = d.open[:, j]
        mv = np.r_[np.full(4, np.nan), o[4:] / o[:-4] - 1]
        for k in np.flatnonzero(np.abs(np.nan_to_num(mv)) >= thr):
            W[k:k + hold_h, j] += mode * np.sign(mv[k]) * weight
    return np.clip(W, -weight * 2, weight * 2)


def run_sim(d, W, s, e):
    x = CI.simulate(d, W, s, e, rebalance_hours=1, band=0.02, copy_mult=1.0, delay_hours=0)
    x.pop("curve")
    return x


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", required=True)
    ap.add_argument("--prices", required=True)
    ap.add_argument("--history-db", required=True)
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
    start, end = r["start"] // H * H + H, r["now"] // H * H
    split = int(pd.Timestamp(a.split, tz="UTC").value // 1_000_000)
    tr = add_setup(trips(a.history_db, picked_days(r["scored"]["strict"])), d)
    tr = tr[(tr.t0 >= start) & (tr.t0 < end)]
    tr.to_pickle(out / "trips.pkl")
    train, test = tr[tr.t0 < split], tr[tr.t0 >= split]
    report = {"train": describe(train), "test": describe(test)}
    with open(out / "describe.pkl", "wb") as f:
        pickle.dump(report, f)
    for ph, rep in report.items():
        print(f"\n=== {ph}: {rep['trades']} trades, net ${rep['total']:,.0f}")
        for k_ in ("coin", "side", "hour4", "hold", "setup"):
            print(rep[k_].round(4).to_string())

    rows = []
    # Bucket rule
    tr4 = train.assign(h4=train.hour // 4 * 4)
    b = tr4.groupby(["coin", "side", "h4"]).agg(n=("ret", "size"), traders=("address", "nunique"),
                                                 avg=("ret", "mean"), win=("net", lambda x: (x > 0).mean()))
    b = b[(b.n >= 20) & (b.traders >= 3) & (b.avg > 0)].sort_values("avg", ascending=False)
    b = b[[c in d.ci for c in b.index.get_level_values(0)]]
    print("\nbuckets eligible", len(b))
    for K, hold in itertools.product([5, 10, 20], [1, 2, 4, 8]):
        bk = list(b.head(K).index)
        if not bk:
            continue
        W = bucket_W(bk, d, hold, weight=min(1.0, 3.0 / K))
        for ph, (s, e) in {"train": (start, split), "test": (split, end)}.items():
            rows.append({"rule": "bucket", "K": K, "hold_h": hold, "phase": ph, **run_sim(d, W, s, e)})
    # random-bucket control for the train-best setting is done after selection
    # Setup rule
    top_coins = [c for c in train.coin.value_counts().index if c in d.ci and d.ci[c] not in d.excluded][:10]
    sb = train[train.coin.isin(top_coins)]
    favour = 1 if sb[sb.prior4h.abs() > 0.005].pipe(lambda x: (x.ret * np.sign(x.prior4h)).mean()) > 0 else -1
    print("top coins", top_coins, "their trades favour", "following" if favour > 0 else "fading", "4h moves")
    for thr, hold, mode in itertools.product([0.005, 0.01, 0.02, 0.03], [2, 4, 8, 24], [1, -1]):
        W = setup_W(d, top_coins, thr, hold, mode, weight=0.3)
        for ph, (s, e) in {"train": (start, split), "test": (split, end)}.items():
            rows.append({"rule": "setup", "thr": thr, "hold_h": hold, "mode": "follow" if mode > 0 else "fade",
                         "learned": mode == favour, "phase": ph, **run_sim(d, W, s, e)})
    df = pd.DataFrame(rows)
    df.to_csv(out / "rules.csv", index=False)
    # walk-forward choice per rule family by train Sharpe, plus random-bucket control
    picks = {}
    for rule, g in df.groupby("rule"):
        tr_ = g[g.phase == "train"].sort_values("sharpe", ascending=False).iloc[0]
        keys = [c for c in ("K", "thr", "hold_h", "mode") if c in g and pd.notna(tr_.get(c))]
        m = g[(g.phase == "test")]
        for c in keys:
            m = m[m[c] == tr_[c]]
        picks[rule] = {"setting": {c: tr_[c] for c in keys}, "train": tr_[["return", "sharpe", "max_drawdown"]].to_dict(),
                       "test": m.iloc[0][["return", "sharpe", "max_drawdown", "ex_best_trade", "ex_best_coin",
                                           "trades_per_day"]].to_dict()}
    if "bucket" in picks:
        K, hold = int(picks["bucket"]["setting"]["K"]), int(picks["bucket"]["setting"]["hold_h"])
        rng = np.random.default_rng(0)
        allb = [(c, s_, h) for c in top_coins for s_ in (1, -1) for h in range(0, 24, 4)]
        ctrl = []
        for _ in range(40):
            bk = [allb[i] for i in rng.choice(len(allb), K, replace=False)]
            ctrl.append(run_sim(d, bucket_W(bk, d, hold, min(1.0, 3.0 / K)), split, end)["return"])
        picks["bucket"]["random_buckets_test"] = {"median": float(np.median(ctrl)),
                                                  "share_beaten": float(np.mean(np.array(ctrl) < picks["bucket"]["test"]["return"]))}
    (out / "rules_summary.json").write_text(json.dumps(picks, indent=1, default=float))
    print(json.dumps(picks, indent=1, default=float))


if __name__ == "__main__":
    main()
