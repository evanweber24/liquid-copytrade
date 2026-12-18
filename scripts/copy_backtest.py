"""Copy-trading backtest on real fills, with traders picked from the wide universe.

Picks: each day, the skill-test filters on the 48k-wallet universe (past 90 days only),
top 25 by Sharpe among traders whose positions we can rebuild from their fills.
Two rule sets: base (return >= 10%, drawdown <= 15%) and strict (>= 20%, <= 10%).

Copy styles, both on hourly prices with funding, order-book costs and a delay:
* mirror     hold a scaled blend of what the picked traders hold (Account 2)
* copy-new   only copy trades they open after we start following them (Account 3)

    python scripts/copy_backtest.py --universe data/universe.sqlite --db data/hl.sqlite \
        --history-db data/history.sqlite --prices data/prices.pkl.gz --out data/research/copy_backtest.json
"""
from __future__ import annotations

import argparse
import gzip
import json
import logging
import pickle
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
from lcr import backtest as bt, scoring, skill  # noqa: E402
import mirror as M  # noqa: E402

H, DAY = M.H, M.DAY
log = logging.getLogger("copy_bt")
RULES = {"base": skill.Test(), "strict": skill.Test(min_return=0.20, max_drawdown=0.10)}


def build(universe, db, history_db, prices_path, start_day=None, cache=None):
    if cache and Path(cache).exists():
        with gzip.open(cache) as f:
            return pickle.load(f)
    W = skill.load(universe)
    data, fills, known, t0 = bt.load_all(db, history_db)
    hf = set(data["wallets"].loc[data["wallets"].high_frequency == 1, "address"])
    book, check = bt.build_book(fills, data["positions"], skip_check=hf, known_from=known, t0=t0)
    log.info("book check %s", check)
    with gzip.open(prices_path) as f:
        prices = pickle.load(f)
    now = int(prices["now_ms"])
    start = max(int(prices["start_ms"]) // DAY * DAY + DAY, t0 // DAY * DAY + DAY)
    if start_day:
        start = max(start, int(pd.Timestamp(start_day, tz="UTC").value // 1_000_000))
    in_book = set(book.series)
    scored = {k: {} for k in RULES}
    for day in range(start, now + 1, DAY):
        f = skill.features(W, day, skill.Test())
        for name, t in RULES.items():
            p = f[(f.ret >= t.min_return) & (f.dd <= t.max_drawdown) & (f.pnl > 0)].sort_values("sharpe", ascending=False)
            p = p.assign(passes=True, known=[a in in_book and book.known(a, day) for a in p.address],
                         score=p.sharpe.rank(pct=True) * 100)
            scored[name][day] = p.reset_index(drop=True)
        log.info("%s picks base %d strict %d (known %d / %d)", pd.Timestamp(day, unit="ms").date(),
                 len(scored["base"][day]), len(scored["strict"][day]),
                 int(scored["base"][day].known.sum()), int(scored["strict"][day].known.sum()))
    # account values: dense curves from the daily pull where we have them, else the universe curve
    eq = scoring.equity_curve(data["curves"])
    ueq = pd.concat([pd.DataFrame({"address": a, "t_ms": w.t, "value": w.av}) for a, w in W.items() if a in in_book])
    equity = pd.concat([eq, ueq[~ueq.address.isin(set(eq.address))]], ignore_index=True)
    out = {"book": book, "prices": bt.hourly_fill_prices(data["fills"]), "scored": scored, "equity": equity,
           "start": start, "now": now}
    if cache:
        with gzip.open(cache, "wb") as f:
            pickle.dump(out, f)
    return out


def simulate_copy_new(d: M.Data, scored: dict, rules: M.MirrorRules, start: int, end: int,
                      delay_hours: int = 1, top_n: int = 25) -> dict:
    """Account 3 logic on an hourly grid: follow only trades opened after we start watching."""
    k0, k1 = np.searchsorted(d.hours, start), np.searchsorted(d.hours, end)
    eq = 500.0
    pos = np.zeros(len(d.coins))                 # our notional per coin
    sleeves: dict[tuple[str, str], list[float]] = {}   # (trader, coin) -> [their_size, our_units]
    watching: set[str] = set()
    curve, costs, by_coin = [], 0.0, np.zeros(len(d.coins))
    for k in range(k0, k1):
        h = int(d.hours[k])
        seen = h - delay_hours * H              # what we know about their positions
        day = seen // DAY * DAY
        s = scored.get(day)
        o, c = d.open[k], d.close[k]
        ok = ~np.isnan(o)
        if s is not None:
            cand = s[s.known].head(top_n * 3)
            pos_t = d.book.at(list(cand.address), seen)
            watch = []
            for a in cand.address:
                av = d.acct(a, seen)
                if not av or np.isnan(av) or av <= 0:
                    continue
                p = pos_t[pos_t.address == a]
                j = [d.ci.get(cn) for cn in p.coin]
                val = sum(abs(sz) * d.close[k - 1, jj] for sz, jj in zip(p.szi, j) if jj is not None and k > 0
                          and not np.isnan(d.close[k - 1, jj]))
                if val / av > rules.lev_cap:
                    continue
                watch.append((a, av, dict(zip(p.coin, p.szi))))
                if len(watch) == top_n:
                    break
            wset = {a for a, _, _ in watch}
            for key in [k_ for k_ in sleeves if k_[0] not in wset]:
                del sleeves[key]
            for a, av, now_sz in watch:
                if a not in watching:
                    for coin, sz in now_sz.items():
                        sleeves[(a, coin)] = [sz, 0.0]
                    continue
                slice_usd = eq / top_n * rules.copy_mult
                for coin in set(now_sz) | {cn for (aa, cn) in sleeves if aa == a}:
                    s0, u0 = sleeves.get((a, coin), [0.0, 0.0])
                    s1 = float(now_sz.get(coin, 0.0))
                    j = d.ci.get(coin)
                    px = o[j] if j is not None and ok[j] else None
                    u1 = u0
                    if s1 == 0 and s0 != 0:
                        u1 = 0.0
                    elif s1 != 0 and (s0 == 0 or np.sign(s1) != np.sign(s0)):
                        u1 = s1 * slice_usd / av if px else 0.0
                    elif abs(s1) > abs(s0) * 1.02 and px:
                        u1 = u0 + (s1 - s0) * slice_usd / av
                    elif abs(s1) < abs(s0) * 0.98 and s0:
                        u1 = u0 * s1 / s0
                    if s1 == 0 and u1 == 0:
                        sleeves.pop((a, coin), None)
                    else:
                        sleeves[(a, coin)] = [s1, u1]
            watching = wset
        # target notional per coin, capped gross
        tgt = np.zeros(len(d.coins))
        for (a, coin), (_, u) in sleeves.items():
            j = d.ci.get(coin)
            if j is not None and ok[j] and j not in d.excluded:
                tgt[j] += u * o[j]
        g = np.abs(tgt).sum()
        if g > rules.max_gross * eq:
            tgt *= rules.max_gross * eq / g
        diff = tgt - pos
        trade = np.abs(diff) > 1.0
        slip = d.slip_rate(np.abs(diff)) if rules.book_slippage else rules.slippage
        cj = np.where(trade, np.abs(diff) * (rules.fee + slip), 0.0)
        pos[trade] = tgt[trade]
        eq -= cj.sum()
        costs += cj.sum()
        by_coin -= cj
        r = np.where(ok & ~np.isnan(c), c / np.where(ok, o, 1) - 1, 0.0)
        pj = pos * r - pos * d.funding[k]
        by_coin += pj
        eq += pj.sum()
        pos = pos * (1 + r)
        curve.append((h, eq))
        if eq <= 0:
            break
    e = np.array([v for _, v in curve])
    pk = np.maximum.accumulate(e)
    daily = pd.Series(e, index=[t // DAY for t, _ in curve]).groupby(level=0).last().pct_change().dropna()
    bc = {d.coins[j]: float(by_coin[j]) for j in np.flatnonzero(by_coin)}
    best = max(bc, key=bc.get) if bc else None
    profit = e[-1] - 500
    return {"return": e[-1] / 500 - 1, "max_drawdown": float(np.max(1 - e / pk)),
            "sharpe": float(daily.mean() / daily.std() * np.sqrt(365)) if daily.std() > 0 else 0.0,
            "fees": costs, "best_coin": (best, bc.get(best, 0.0)),
            "return_ex_best_coin": (profit - max(bc.get(best, 0.0), 0)) / 500,
            "top_coins": sorted(bc.items(), key=lambda x: -x[1])[:5], "curve": curve[::6]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--universe", required=True)
    ap.add_argument("--db", required=True)
    ap.add_argument("--history-db", required=True)
    ap.add_argument("--prices", required=True)
    ap.add_argument("--cache")
    ap.add_argument("--split", default="2026-10-01")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    r = build(a.universe, a.db, a.history_db, a.prices, cache=a.cache)
    split = int(pd.Timestamp(a.split, tz="UTC").value // 1_000_000)
    start, end = r["start"] // H * H + H, r["now"] // H * H
    wins = {"first half": (start, split), "second half": (split, end), "full": (start, end)}
    base = M.MirrorRules(top_n=25, lev_cap=7.0, copy_mult=0.5, band=0.15, weight="score", rebalance_hours=24,
                         book_slippage=True, delay_hours=1)
    results = []
    with gzip.open(a.prices) as f:
        prices = pickle.load(f)
    for rule in RULES:
        rr = dict(r, scored=r["scored"][rule])
        d = M.Data(rr, prices)
        M.D = d
        W, cover = d.exposures(base)
        log.info("%s: priced share of their exposure %.0f%%", rule, 100 * np.nanmean(cover))
        for style, fn in (
                ("mirror", lambda s, e: M.simulate(base, W, s, e)),
                ("mirror, BTC/ETH excluded", lambda s, e: M.simulate(replace(base, exclude=("BTC", "ETH")), W, s, e)),
                ("copy new trades", lambda s, e: simulate_copy_new(d, rr["scored"], replace(base, copy_mult=1.0), s, e))):
            for ph, (s, e) in wins.items():
                x = fn(s, e)
                x.pop("curve", None)
                results.append({"picks": rule, "style": style, "phase": ph, "coverage": float(np.nanmean(cover)), **x})
                print(f"{rule:6s} {style:26s} {ph:11s} ret {x['return']:+.1%} dd {x['max_drawdown']:.1%} "
                      f"sharpe {x['sharpe']:.2f} costs ${x['fees']:.0f} ex-best-coin {x['return_ex_best_coin']:+.1%} "
                      f"best {x['best_coin'][0]}", flush=True)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(results, indent=1, default=str))


if __name__ == "__main__":
    main()


def exposures_book_norm(d: M.Data, rules: M.MirrorRules, lookback_days: int = 30) -> np.ndarray:
    """Like Data.exposures, but each trader's positions are scaled by their own typical book size
    (median gross position value over the past `lookback_days`) instead of account value, which is
    only sampled every 1-2 weeks and jumps with deposits and withdrawals. A trader at their usual
    size counts as 1x; we still skip anyone whose book is above `lev_cap` x their typical size."""
    W = np.zeros((len(d.hours), len(d.coins)))
    hist: dict[str, list[tuple[int, float]]] = {}
    for k, h in enumerate(d.hours):
        day = int(h // DAY * DAY)
        s = d.scored.get(day)
        if s is None:
            continue
        s = s[s.passes & s.known].head(rules.top_n * 3)
        pos = d.book.at(list(s.address), int(h))
        i = d.px_fill.index.searchsorted(h, side="right") - 1
        px = d.px_fill.iloc[i] if i >= 0 else pd.Series(dtype=float)
        pos["value"] = np.sign(pos.szi) * (pos.szi.abs() * pos.coin.map(px)).fillna(0.0)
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
            if typ <= 0 or (rules.lev_cap and gross / typ > rules.lev_cap):
                continue
            chosen.append((r_.address, typ, p, (r_.score + 1) if rules.weight == "score" else 1.0))
            if len(chosen) == rules.top_n:
                break
        if not chosen:
            continue
        tot = sum(c[3] for c in chosen)
        for a, typ, p, w in chosen:
            for coin, v in zip(p.coin, p.value):
                j = d.ci.get(coin)
                if j is not None and j not in d.excluded:
                    W[k, j] += (w / tot) * v / typ
    return W
