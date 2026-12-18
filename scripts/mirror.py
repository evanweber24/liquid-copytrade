"""Alternative strategy: mirror the top traders' portfolios instead of waiting for a consensus.

Each hour, the target position in each market (as a fraction of our equity) is the
average of the selected traders' own exposure in it (their position value / their
account value, signed). Total exposure is capped at our max leverage. We rebalance
a market only when it drifts more than `band` from target (fees + slippage on every
trade), and pay or receive hourly funding.

Same no-hindsight rules as the backtest: traders are chosen each day from scores
computed with data up to that day; positions are rebuilt from their fills.

    python scripts/mirror.py --research data/research.pkl.gz --prices data/prices.pkl.gz --split 2026-11-01
"""
from __future__ import annotations

import argparse
import gzip
import itertools
import json
import logging
import pickle
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from lcr import riskstats, scoring  # noqa: E402

H, DAY = 3_600_000, 86_400_000
log = logging.getLogger("mirror")


@dataclass(frozen=True)
class MirrorRules:
    top_n: int = 10
    lev_cap: float | None = 7.0       # skip traders running more than this
    max_gross: float = 3.0            # our total exposure cap (x equity)
    copy_mult: float = 1.0            # scale their exposure before the cap
    band: float = 0.10                # rebalance a market when off target by > this x equity
    weight: str = "equal"             # equal | score
    min_score: float = 0.0
    fee: float = 0.00095
    slippage: float = 0.0005
    dd_stop: float | None = None      # go flat for a week if equity falls this far from its peak
    rebalance_hours: int = 1          # only rebalance every N hours (fewer trades, lower fees)
    exclude: tuple = ()               # coins never to hold (e.g. ("BTC", "ETH"))
    delay_hours: int = 0              # act on what the traders held this many hours earlier
    book_slippage: bool = False       # per-market cost from the order-book snapshot instead of flat


class Data:
    def __init__(self, research, prices):
        self.book = research["book"]
        self.scored = research["scored"]
        self.px_fill = research["prices"]
        self.start, self.now = research["start"], research["now"]
        eq = research["equity"]
        self.eq = {a: (g.t_ms.to_numpy(), g.value.to_numpy()) for a, g in eq.groupby("address")}
        hourly = prices["hourly"]
        self.coins = sorted(hourly)
        self.ci = {c: i for i, c in enumerate(self.coins)}
        hours = np.arange(self.start // H * H, self.now // H * H + H, H)
        self.hours = hours
        o = np.full((len(hours), len(self.coins)), np.nan)
        c = np.full_like(o, np.nan)
        for j, coin in enumerate(self.coins):
            d = hourly[coin].set_index("t")
            o[:, j] = d.o.reindex(hours).to_numpy()
            c[:, j] = d.c.reindex(hours).to_numpy()
        self.open = pd.DataFrame(o).ffill().to_numpy()
        self.close = pd.DataFrame(c).ffill().to_numpy()
        f = np.zeros_like(o)
        for j, coin in enumerate(self.coins):
            fr = prices["funding"].get(coin)
            if fr is not None:
                s = fr.assign(h=(fr.time - 1) // H * H).groupby("h").rate.sum()
                f[:, j] = s.reindex(hours).fillna(0).to_numpy()   # funding paid during hour h
        self.funding = f
        self.excluded = {self.ci[c] for c in scoring.EXCLUDED_COINS if c in self.ci}
        self.liq = None
        liq_path = Path(__file__).resolve().parents[1] / "data" / "liquidity.csv"
        if prices.get("liquidity") is not None:
            self.liq = prices["liquidity"]
        elif liq_path.exists():
            self.liq = pd.read_csv(liq_path)
        self._liq_arr = None
        if self.liq is not None:
            t = self.liq.set_index("coin").reindex(self.coins)
            self._liq_arr = t[["cost_500_bps", "cost_5k_bps", "cost_50k_bps"]].to_numpy()

    def slip_rate(self, usd: np.ndarray) -> np.ndarray:
        """Per-coin slippage fraction for orders of `usd` (fallback 5 bps where no book was read)."""
        if self._liq_arr is None:
            return np.full(len(self.coins), 0.0005)
        x = np.log(np.maximum(usd, 1.0))
        xs = np.log([500, 5_000, 50_000])
        a = self._liq_arr
        out = np.empty(len(self.coins))
        for j in range(len(self.coins)):
            out[j] = np.interp(x[j], xs, a[j]) if not np.isnan(a[j]).any() else 5.0
        return np.minimum(out, 200.0) / 1e4

    def acct(self, a, t):
        tt, vv = self.eq.get(a, (np.array([]), np.array([])))
        i = np.searchsorted(tt, t, side="right") - 1
        return float(vv[i]) if i >= 0 else np.nan

    def exposures(self, rules: MirrorRules) -> tuple[np.ndarray, np.ndarray]:
        """Target weights per hour x coin, and the share of the traders' gross exposure we could price."""
        W = np.zeros((len(self.hours), len(self.coins)))
        cover = np.ones(len(self.hours))
        for k, h in enumerate(self.hours):
            day = h // DAY * DAY
            s = self.scored.get(day)
            if s is None:
                continue
            s = s[s.passes & s.known & (s.score >= rules.min_score)].head(rules.top_n * 3)
            pos = self.book.at(list(s.address), int(h))
            i = self.px_fill.index.searchsorted(h, side="right") - 1
            px = self.px_fill.iloc[i] if i >= 0 else pd.Series(dtype=float)
            pos["value"] = np.sign(pos.szi) * (pos.szi.abs() * pos.coin.map(px)).fillna(0.0)
            acct = {a: self.acct(a, int(h)) for a in s.address}
            chosen, wts = [], []
            for r in s.itertuples():
                av = acct[r.address]
                if not av or np.isnan(av) or av <= 0:
                    continue
                lev = pos[pos.address == r.address].value.abs().sum() / av
                if rules.lev_cap is not None and lev > rules.lev_cap:
                    continue
                chosen.append(r.address)
                wts.append(1.0 if rules.weight == "equal" else r.score + 1)
                if len(chosen) == rules.top_n:
                    break
            if not chosen:
                continue
            wts = np.array(wts) / sum(wts)
            tot, priced = 0.0, 0.0
            for a, wt in zip(chosen, wts):
                p = pos[pos.address == a]
                for coin, v in zip(p.coin, p.value):
                    e = v / acct[a]
                    tot += abs(e) * wt
                    j = self.ci.get(coin)
                    if j is None or j in self.excluded:
                        continue
                    priced += abs(e) * wt
                    W[k, j] += wt * e
            cover[k] = priced / tot if tot else 1.0
        return W, cover


D: Data | None = None


def _init(rp, pp):
    global D
    with gzip.open(rp) as f:
        r = pickle.load(f)
    with gzip.open(pp) as f:
        p = pickle.load(f)
    D = Data(r, p)


def simulate(rules: MirrorRules, W: np.ndarray, start: int, end: int) -> dict:
    d = D
    k0, k1 = np.searchsorted(d.hours, start), np.searchsorted(d.hours, end)
    eq, peak, flat_until = 500.0, 500.0, -1
    pos = np.zeros(len(d.coins))          # notional, signed ($)
    curve, fees_paid, fund_paid, turnover = [], 0.0, 0.0, 0.0
    n_trades = 0
    coin_pnl = np.zeros(len(d.coins))     # net PnL per coin (moves + funding - costs)
    ep_pnl = np.zeros(len(d.coins))       # PnL of each coin's current holding (open to flat/flip)
    episodes = []                         # (coin, pnl) of finished holdings
    skip = np.array([c in rules.exclude for c in d.coins])
    for k in range(k0, k1):
        h = d.hours[k]
        o, c = d.open[k], d.close[k]
        ok = ~np.isnan(o)
        # 1) rebalance at the open
        target = (W[k - rules.delay_hours] if k - rules.delay_hours >= 0 else np.zeros(W.shape[1])) * rules.copy_mult
        target[~ok] = 0.0
        target[skip] = 0.0
        g = np.abs(target).sum()
        if g > rules.max_gross:
            target *= rules.max_gross / g
        if rules.dd_stop and k <= flat_until:
            target[:] = 0.0
        tgt_ntl = target * eq
        diff = tgt_ntl - pos
        if (k - k0) % rules.rebalance_hours == 0:
            trade = np.abs(diff) > rules.band * eq
            trade |= (tgt_ntl == 0) & (pos != 0)          # always allow fully closing
        else:
            trade = np.zeros(len(pos), dtype=bool)
        traded = np.abs(diff[trade]).sum()
        slip = d.slip_rate(np.abs(diff)) if rules.book_slippage else rules.slippage
        cj = np.where(trade, np.abs(diff) * (rules.fee + slip), 0.0)
        cost = float(cj.sum())
        coin_pnl -= cj
        ep_pnl -= cj
        new = np.where(trade, tgt_ntl, pos)
        ended = (pos != 0) & ((new == 0) | (np.sign(new) != np.sign(pos)))
        for j in np.flatnonzero(ended):
            episodes.append((d.coins[j], float(ep_pnl[j])))
            ep_pnl[j] = 0.0
        pos[trade] = tgt_ntl[trade]
        eq -= cost
        fees_paid += cost
        turnover += traded
        n_trades += int(trade.sum())
        # 2) hour's price move and funding
        r = np.where(ok & ~np.isnan(c), c / np.where(ok, o, 1) - 1, 0.0)
        pj = pos * r - pos * d.funding[k]
        coin_pnl += pj
        ep_pnl += pj
        pnl = float((pos * r).sum())
        fund = float(-(pos * d.funding[k]).sum())
        pos = pos * (1 + r)
        eq += pnl + fund
        fund_paid += fund
        peak = max(peak, eq)
        if rules.dd_stop and eq < peak * (1 - rules.dd_stop) and k > flat_until:
            flat_until, peak = k + 7 * 24, eq
        curve.append((int(h), eq))
        if eq <= 0:
            break
    for j in np.flatnonzero(pos != 0):
        episodes.append((d.coins[j], float(ep_pnl[j])))
    e = np.array([v for _, v in curve])
    by_coin = {d.coins[j]: float(coin_pnl[j]) for j in np.flatnonzero(coin_pnl)}
    best_coin = max(by_coin, key=by_coin.get) if by_coin else None
    best_ep = max(episodes, key=lambda x: x[1]) if episodes else (None, 0.0)
    profit = e[-1] - 500
    pk = np.maximum.accumulate(e)
    daily = pd.Series(e, index=[t // DAY for t, _ in curve]).groupby(level=0).last().pct_change().dropna()
    return {"return": e[-1] / 500 - 1, "max_drawdown": float(np.max(1 - e / pk)),
            "sharpe": float(daily.mean() / daily.std() * np.sqrt(365)) if daily.std() > 0 else 0.0,
            "fees": fees_paid, "funding": fund_paid, "turnover_x": turnover / 500, "n_trades": n_trades,
            "profit": profit, "best_trade": best_ep, "best_coin": (best_coin, by_coin.get(best_coin, 0.0)),
            "best_trade_share": best_ep[1] / profit if profit > 0 else None,
            "return_ex_best_trade": (profit - max(best_ep[1], 0)) / 500,
            "return_ex_best_coin": (profit - max(by_coin.get(best_coin, 0.0), 0)) / 500,
            "trades": len(episodes),
            "top_coins": sorted(by_coin.items(), key=lambda x: -x[1])[:5],
            **riskstats.curve_stats([t for t, _ in curve], e),
            "monte_carlo": riskstats.monte_carlo([v for _, v in episodes], 500.0),
            "curve": curve[::6]}


def grid2():
    out = []
    for top_n, lev_cap, mult, band, every in itertools.product(
            (10, 25), (7.0, 10.0), (0.5, 1.0), (0.15, 0.30), (1, 6, 24)):
        out.append(MirrorRules(top_n=top_n, lev_cap=lev_cap, copy_mult=mult, band=band, weight="score",
                               rebalance_hours=every))
    return out


def finalists():
    """Picked on the train window; judged on the test window. The cap-5 and cap-10
    twins are there to check whether the 7x cap's edge holds or was luck."""
    out = []
    for top_n, cap, mult, band, every in [(25, 7.0, 0.5, 0.15, 24), (10, 7.0, 0.5, 0.15, 24),
                                           (25, 7.0, 1.0, 0.30, 24), (25, 7.0, 0.5, 0.15, 1),
                                           (25, 5.0, 0.5, 0.15, 24), (25, 10.0, 0.5, 0.15, 24),
                                           (25, None, 0.5, 0.15, 24)]:
        out.append(MirrorRules(top_n=top_n, lev_cap=cap, copy_mult=mult, band=band, weight="score",
                               rebalance_hours=every))
    return out


def grid():
    base = MirrorRules()
    out = []
    for top_n, lev_cap, mult, band, weight in itertools.product(
            (5, 10, 25), (5.0, 7.0, None), (0.5, 1.0, 2.0), (0.05, 0.15), ("equal", "score")):
        out.append(MirrorRules(top_n=top_n, lev_cap=lev_cap, copy_mult=mult, band=band, weight=weight))
    for dd in (0.10, 0.20):
        out.append(MirrorRules(dd_stop=dd))
    return out


def _job(args):
    rules, start, end = args
    key = (rules.top_n, rules.lev_cap, rules.weight, rules.min_score)
    W = _job.cache.get(key)
    if W is None:
        W, cover = D.exposures(rules)
        _job.cache[key] = W
    return asdict(rules), simulate(rules, W, start, end)


_job.cache = {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--research", default="data/research.pkl.gz")
    ap.add_argument("--prices", default="data/prices.pkl.gz")
    ap.add_argument("--split", default="2026-11-01")
    ap.add_argument("--phase", choices=["train", "test", "full"], default="train")
    ap.add_argument("--out", default="data/research")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--grid", default="grid")
    ap.add_argument("--tag", default="")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    with gzip.open(a.research) as f:
        r = pickle.load(f)
    split = int(pd.Timestamp(a.split, tz="UTC").value // 1_000_000)
    start, end = r["start"] // H * H + H, r["now"] // H * H
    win = {"train": (start, split), "test": (split, end), "full": (start, end)}[a.phase]
    # group jobs by exposure key so each worker reuses its cached weights
    jobs = sorted(globals()[a.grid](), key=lambda x: (x.top_n, str(x.lev_cap), x.weight))
    Path(a.out).mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(a.workers, initializer=_init, initargs=(a.research, a.prices)) as ex, \
            open(Path(a.out) / f"mirror{a.tag}_{a.phase}.jsonl", "w") as fh:
        for rules, res in ex.map(_job, [(j, *win) for j in jobs], chunksize=12):
            fh.write(json.dumps({"rules": rules, **res}) + "\n")
            log.info("top%-3s cap %-4s x%-3s band %.2f every %-2sh %-6s dd %-4s | ret %+.1f%% dd %.1f%% sharpe %.2f turnover %.0fx",
                     rules["top_n"], rules["lev_cap"], rules["copy_mult"], rules["band"], rules["rebalance_hours"], rules["weight"],
                     rules["dd_stop"], 100 * res["return"], 100 * res["max_drawdown"], res["sharpe"],
                     res["turnover_x"])


if __name__ == "__main__":
    main()
