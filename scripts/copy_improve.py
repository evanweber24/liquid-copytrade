"""Ways to copy the picked traders better, tested on real fills (strict picks, Jul-Dec 2026).

Ideas tested (each alone and combined):
* (A survival filter, copying only positions already open N hours, is supported via min_age
  but not run: Evan ruled it out as getting in late.)
* Hold-time filter: only copy traders whose median hold over the past 30 days is >= X hours.
* Consensus: only hold a market when >= k picks hold it and they mostly agree on direction.
* Execution: market orders (Hyperliquid taker 0.045% + order-book cost) vs limit orders
  (maker 0.015%) placed a little better than the open; a limit only fills if the hour's
  price trades through it, otherwise we fall back to a market order the next hour.

Walk-forward: every setting is chosen on Jul 13-Sep 30 and judged on Oct 1-Dec 16.

Usage: python scripts/copy_improve.py --cache copy_new.pkl.gz --prices prices.pkl.gz
                                      --history-db history.sqlite --out DIR
"""
from __future__ import annotations

import argparse
import gzip
import itertools
import json
import pickle
import sqlite3
import sys
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]
import mirror as M  # noqa: E402
from lcr import scoring  # noqa: E402

H, DAY = M.H, M.DAY


def contributions(d: M.Data, top_n=25, lev_cap=3.0, lookback_days=30) -> pd.DataFrame:
    """Per hour, per chosen trader, per coin: their exposure in units of their usual book (e),
    their weight (w, normalised over the chosen traders) and how long the position has been open."""
    rows = []
    hist: dict[str, list[tuple[int, float]]] = {}
    since: dict[tuple[str, str], tuple[int, int]] = {}      # (trader, coin) -> (sign, first hour seen)
    for k, h in enumerate(d.hours):
        day = int(h // DAY * DAY)
        s = d.scored.get(day)
        if s is None:
            continue
        s = s[s.passes & s.known].head(top_n * 3)
        pos = d.book.at(list(s.address), int(h))
        i = d.px_fill.index.searchsorted(h, side="right") - 1
        px = d.px_fill.iloc[i] if i >= 0 else pd.Series(dtype=float)
        pos["value"] = np.sign(pos.szi) * (pos.szi.abs() * pos.coin.map(px)).fillna(0.0)
        # position ages for everyone we look at
        seen = set()
        for a, coin, v in zip(pos.address, pos.coin, pos.value):
            if v == 0:
                continue
            sg = int(np.sign(v))
            prev = since.get((a, coin))
            if prev is None or prev[0] != sg:
                since[(a, coin)] = (sg, k)
            seen.add((a, coin))
        for key in [x for x in since if x[0] in set(s.address) and x not in seen]:
            del since[key]
        chosen = []
        for r_ in s.itertuples():
            p = pos[pos.address == r_.address]
            gross = float(p.value.abs().sum())
            hh = hist.setdefault(r_.address, [])
            past = [v for t, v in hh if t >= h - lookback_days * DAY and v > 0]
            if k % 6 == 0:
                hh.append((int(h), gross))
            if len(past) < 10:
                continue
            typ = float(np.median(past))
            if typ <= 0 or gross / typ > lev_cap:
                continue
            chosen.append((r_.address, typ, p, r_.score + 1))
            if len(chosen) == top_n:
                break
        if not chosen:
            continue
        tot = sum(c[3] for c in chosen)
        for a, typ, p, w in chosen:
            for coin, v in zip(p.coin, p.value):
                j = d.ci.get(coin)
                if j is None or j in d.excluded or v == 0:
                    continue
                rows.append((k, a, j, v / typ, w / tot, k - since[(a, coin)][1]))
        if k % 500 == 0:
            print(f"contributions {k}/{len(d.hours)}", flush=True)
    return pd.DataFrame(rows, columns=["k", "address", "j", "e", "w", "age"])


def hold_times(history_db: str, addresses, start: int, end: int) -> pd.DataFrame:
    """Each trader's round trips (start, end) from their fills."""
    con = sqlite3.connect(history_db)
    q = ",".join("?" * len(addresses))
    f = pd.read_sql(f"SELECT address, time_ms, coin, dir, start_position FROM fills WHERE address IN ({q}) "
                    "AND time_ms BETWEEN ? AND ?", con, params=(*addresses, start - 40 * DAY, end))
    con.close()
    t = scoring.trade_pnls(f)
    return t.groupby(["address", "trade"]).time_ms.agg(["min", "max"]).reset_index().rename(
        columns={"min": "t0", "max": "t1"})


def median_hold(trips: pd.DataFrame, hours: np.ndarray, every_days=1) -> dict:
    """Walk-forward: per day, each trader's median hold (hours) over trips closed in the past 30 days."""
    out = {}
    trips = trips.assign(dur=(trips.t1 - trips.t0) / H)
    for day in range(int(hours[0] // DAY * DAY), int(hours[-1]) + DAY, DAY * every_days):
        w = trips[(trips.t1 < day) & (trips.t1 >= day - 30 * DAY)]
        out[day] = w.groupby("address").dur.median()
    return out


def build_W(C: pd.DataFrame, n_hours: int, n_coins: int, min_age=0, min_holders=1, min_agree=0.0,
            hold=None, min_hold_h=0.0, hours=None) -> np.ndarray:
    c = C[C.age >= min_age]
    if min_hold_h > 0 and hold is not None:
        day = (hours[c.k.to_numpy()] // DAY * DAY)
        mh = np.array([hold.get(int(dy), pd.Series(dtype=float)).get(a, np.nan) for dy, a in zip(day, c.address)])
        c = c[np.nan_to_num(mh, nan=0.0) >= min_hold_h]
    g = c.assign(we=c.w * c.e, sgn=np.sign(c.e) * c.w).groupby(["k", "j"]).agg(
        we=("we", "sum"), n=("e", "size"), net=("sgn", "sum"), gw=("w", "sum"))
    if min_holders > 1 or min_agree > 0:
        agree = (g.net.abs() / g.gw).fillna(0)
        g = g[(g.n >= min_holders) & (agree >= min_agree)]
    W = np.zeros((n_hours, n_coins))
    if len(g):
        k, j = zip(*g.index)
        W[np.array(k), np.array(j)] = g.we.to_numpy()
    return W


@dataclass(frozen=True)
class Exec:
    kind: str = "market"          # market | limit
    offset: float = 0.0           # limit placed this far better than the open
    through: float = 0.0001       # price must trade this far through our limit to count as filled
    taker: float = 0.00045
    maker: float = 0.00015


def simulate(d: M.Data, W: np.ndarray, start: int, end: int, rebalance_hours=4, band=0.03, copy_mult=1.0,
             max_gross=3.0, delay_hours=1, ex: Exec = Exec(), choppy_scale: float | None = None,
             pause_dd: float | None = None, pause_hours: int = 72, coins_mask: np.ndarray | None = None) -> dict:
    """choppy_scale: cut size to this fraction when BTC's realised vol over the past 7 days is above its
    past-90-day median (walk-forward). pause_dd: go flat for pause_hours after equity falls this far
    below its 7-day high (a losing streak). coins_mask: only trade these markets."""
    k0, k1 = np.searchsorted(d.hours, start), np.searchsorted(d.hours, end)
    eq = 500.0
    pos = np.zeros(len(d.coins))
    pending = np.zeros(len(d.coins), dtype=bool)
    curve, costs, n_trades, n_limit, n_miss = [], 0.0, 0, 0, 0
    coin_pnl = np.zeros(len(d.coins))
    ep_pnl = np.zeros(len(d.coins))
    episodes = []
    hist_eq: list[float] = []
    paused_until = -1
    vol = None
    if choppy_scale is not None:
        b = d.ci.get("BTC")
        r1 = pd.Series(np.log(d.close[:, b] / d.open[:, b]))
        v7 = r1.rolling(24 * 7).std()
        vol = (v7 > v7.rolling(24 * 90, min_periods=24 * 20).median().shift(1)).to_numpy()
    for k in range(k0, k1):
        o, c = d.open[k], d.close[k]
        ok = ~np.isnan(o)
        target = (W[k - delay_hours] if k - delay_hours >= 0 else np.zeros(W.shape[1])) * copy_mult
        target[~ok] = 0.0
        if coins_mask is not None:
            target[~coins_mask] = 0.0
        if vol is not None and vol[k - 1]:
            target = target * choppy_scale
        if pause_dd is not None:
            if k <= paused_until:
                target = np.zeros_like(target)
            elif len(hist_eq) >= 2 and eq < max(hist_eq[-24 * 7:]) * (1 - pause_dd):
                paused_until = k + pause_hours
                hist_eq = [eq]
                target = np.zeros_like(target)
        g = np.abs(target).sum()
        if g > max_gross:
            target *= max_gross / g
        tgt = target * eq
        diff = tgt - pos
        if (k - k0) % rebalance_hours == 0:
            trade = (np.abs(diff) > band * eq) | ((tgt == 0) & (pos != 0))
        else:
            trade = np.zeros(len(pos), dtype=bool)
        market = trade.copy() if ex.kind == "market" else (pending & (np.abs(diff) > 1e-9))
        limit = np.zeros(len(pos), dtype=bool) if ex.kind == "market" else (trade & ~market)
        pending[:] = False
        bonus = np.zeros(len(pos))
        if limit.any():
            hh, ll = d.high[k], d.low[k]
            L = np.where(diff > 0, o * (1 - ex.offset), o * (1 + ex.offset))
            filled = limit & np.where(diff > 0, ll < L * (1 - ex.through), hh > L * (1 + ex.through))
            filled &= ok
            miss = limit & ~filled
            pending |= miss
            n_limit += int(filled.sum())
            n_miss += int(miss.sum())
            cj_l = np.where(filled, np.abs(diff) * ex.maker, 0.0)
            # exact P&L of the filled piece: from our limit price, not the open
            bonus = np.where(filled, diff * (np.where(ok, c, 1) / np.where(filled, L, 1)
                                             - np.where(ok, c, 1) / np.where(ok, o, 1)), 0.0)
        else:
            filled = np.zeros(len(pos), dtype=bool)
            cj_l = np.zeros(len(pos))
        slip = d.slip_rate(np.abs(diff))
        cj_m = np.where(market, np.abs(diff) * (ex.taker + slip), 0.0)
        cj = cj_m + cj_l
        dotrade = market | filled
        n_trades += int(dotrade.sum())
        cost = float(cj.sum())
        coin_pnl -= cj
        ep_pnl -= cj
        new = np.where(dotrade, tgt, pos)
        ended = (pos != 0) & ((new == 0) | (np.sign(new) != np.sign(pos)))
        for j in np.flatnonzero(ended):
            episodes.append((d.coins[j], float(ep_pnl[j])))
            ep_pnl[j] = 0.0
        pos = new
        eq -= cost
        costs += cost
        r = np.where(ok & ~np.isnan(c), c / np.where(ok, o, 1) - 1, 0.0)
        pj = pos * r - pos * d.funding[k] + bonus
        coin_pnl += pj
        ep_pnl += pj
        eq += float(pj.sum())
        pos = pos * (1 + r)
        curve.append((int(d.hours[k]), eq))
        hist_eq.append(eq)
        if eq <= 0:
            break
    for j in np.flatnonzero(pos != 0):
        episodes.append((d.coins[j], float(ep_pnl[j])))
    e = np.array([v for _, v in curve])
    pk = np.maximum.accumulate(e)
    daily = pd.Series(e, index=[t // DAY for t, _ in curve]).groupby(level=0).last().pct_change().dropna()
    profit = e[-1] - 500
    by_coin = {d.coins[j]: float(coin_pnl[j]) for j in np.flatnonzero(coin_pnl)}
    best_coin = max(by_coin, key=by_coin.get) if by_coin else None
    best_ep = max(episodes, key=lambda x: x[1]) if episodes else (None, 0.0)
    days = max((end - start) / DAY, 1)
    return {"return": e[-1] / 500 - 1, "max_drawdown": float(np.max(1 - e / pk)),
            "sharpe": float(daily.mean() / daily.std() * np.sqrt(365)) if daily.std() > 0 else 0.0,
            "costs": costs, "trades_per_day": n_trades / days, "limit_fill_rate":
                n_limit / (n_limit + n_miss) if n_limit + n_miss else None,
            "best_coin": best_coin, "ex_best_trade": (profit - max(best_ep[1], 0)) / 500,
            "ex_best_coin": (profit - max(by_coin.get(best_coin, 0.0), 0)) / 500, "curve": curve}


def add_high_low(d: M.Data, prices) -> None:
    hi = np.full((len(d.hours), len(d.coins)), np.nan)
    lo = np.full_like(hi, np.nan)
    for j, coin in enumerate(d.coins):
        x = prices["hourly"][coin].set_index("t")
        hi[:, j] = x.h.reindex(d.hours).to_numpy()
        lo[:, j] = x.l.reindex(d.hours).to_numpy()
    d.high = np.where(np.isnan(hi), d.open, hi)
    d.low = np.where(np.isnan(lo), d.open, lo)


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
    add_high_low(d, prices)
    cpath = out / "contributions.pkl"
    if cpath.exists():
        C = pd.read_pickle(cpath)
    else:
        C = contributions(d)
        C.to_pickle(cpath)
    start, end = r["start"] // H * H + H, r["now"] // H * H
    split = int(pd.Timestamp(a.split, tz="UTC").value // 1_000_000)
    trips = hold_times(a.history_db, sorted(C.address.unique()), start, end)
    hold = median_hold(trips, d.hours)
    print("traders", C.address.nunique(), "median hold (h) of picks:",
          round(float(trips.assign(d=(trips.t1 - trips.t0) / H).groupby("address").d.median().median()), 1), flush=True)

    filters = []
    for age, hmin, (nh, ag) in itertools.product([0], [0, 2, 6, 12], [(1, 0), (3, 0.6), (5, 0.6)]):
        filters.append(dict(min_age=age, min_hold_h=hmin, min_holders=nh, min_agree=ag))
    execs = {"market 4h": (Exec(), 4), "market 1h": (Exec(), 1),
             "limit at open 1h": (Exec("limit", 0.0), 1), "limit -0.05% 1h": (Exec("limit", 0.0005), 1),
             "limit -0.05% 4h": (Exec("limit", 0.0005), 4),
             "limit at open 1h (pessimistic fills)": (Exec("limit", 0.0, through=0.0005), 1)}
    results = []
    for fi, flt in enumerate(filters):
        W = build_W(C, len(d.hours), len(d.coins), hold=hold, hours=d.hours, **flt)
        for (ename, (ex, rb)), mult in itertools.product(execs.items(), [1.0, 2.0]):
            for ph, (s, e) in {"train": (start, split), "test": (split, end), "full": (start, end)}.items():
                x = simulate(d, W, s, e, rebalance_hours=rb, copy_mult=mult, ex=ex)
                x.pop("curve")
                results.append({**flt, "exec": ename, "mult": mult, "phase": ph, **x})
        print(f"filter {fi + 1}/{len(filters)} {flt}", flush=True)
        pd.DataFrame(results).to_csv(out / "copy_improve.csv", index=False)
    df = pd.DataFrame(results)
    df.to_csv(out / "copy_improve.csv", index=False)


if __name__ == "__main__":
    main()
