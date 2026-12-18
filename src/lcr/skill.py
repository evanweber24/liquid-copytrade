"""Luck or edge? Do traders who did well keep doing well?

Uses the wide universe (lcr.universe): every $10k+ account's account value and PnL
since it started. At every weekly cutoff we look only at the past 90 days, pick
traders the way our filters would, then measure what they made in the next 30 days.
If good past results were luck, the picked traders should do no better than random
traders from the same pool. If there is an edge, they should beat random picks
consistently, cutoff after cutoff.

Returns are time-weighted (PnL / capital at work in each interval: start balance plus deposits), so
deposits and withdrawals don't count. Points are 1-2 weeks apart on these curves.

    python -m lcr.skill --db data/universe.sqlite --out vault/Data/Research
"""

from __future__ import annotations

import argparse
import logging
import sqlite3
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

log = logging.getLogger("lcr.skill")
DAY = 86_400_000
MIN_EQ = 1_000


@dataclass(frozen=True)
class Test:
    past_days: int = 90
    fwd_days: int = 30
    step_days: int = 7
    min_account: float = 10_000
    max_gap_days: float = 16        # a curve point must exist this close to the cutoff
    top_n: int = 25
    random_draws: int = 2000
    # our curve-only filters (leverage and fill activity are not on these curves)
    min_return: float = 0.10
    max_drawdown: float = 0.15
    seed: int = 7


class Wallet:
    __slots__ = ("t", "pnl", "av")

    def __init__(self, t, pnl, av):
        self.t, self.pnl, self.av = t, pnl, av


def load(db: str, period: str = "allTime") -> dict[str, Wallet]:
    con = sqlite3.connect(db)
    table = "curves" if con.execute("SELECT 1 FROM sqlite_master WHERE name='curves'").fetchone() else "portfolio_history"
    df = pd.read_sql(f"SELECT address, kind, t_ms, value FROM {table} WHERE period = ?", con, params=(period,))
    con.close()
    out = {}
    for a, g in df.groupby("address"):
        p = g[g.kind == "pnl"].sort_values("t_ms")
        e = g[g.kind == "account_value"].sort_values("t_ms")
        if len(p) < 4 or e.empty:
            continue
        t = p.t_ms.to_numpy()
        out[a] = Wallet(t, p.value.to_numpy(), np.interp(t, e.t_ms.to_numpy(), e.value.to_numpy()))
    return out


def _window(w: Wallet, i0: int, i1: int):
    """Interval returns between points i0..i1 (time-weighted)."""
    dp = np.diff(w.pnl[i0:i1 + 1])
    # Capital at work = the larger of the account at the start and (account at the end - PnL),
    # i.e. start plus deposits. Points are 1-2 weeks apart, so a deposit inside an interval
    # would otherwise count its profit against the small starting balance.
    eq = np.maximum(w.av[i0:i1], w.av[i0 + 1:i1 + 1] - dp)
    ok = eq >= MIN_EQ
    r = np.clip(np.where(ok, dp / np.where(ok, eq, 1), 0.0), -0.99, 5)
    return r, ok


def features(wallets: dict[str, Wallet], cutoff: int, tst: Test) -> pd.DataFrame:
    rows = []
    for a, w in wallets.items():
        ic = np.searchsorted(w.t, cutoff, side="right") - 1
        if ic < 1 or cutoff - w.t[ic] > tst.max_gap_days * DAY or w.av[ic] < tst.min_account:
            continue
        i0 = np.searchsorted(w.t, cutoff - tst.past_days * DAY, side="right") - 1
        if i0 < 0 or (cutoff - tst.past_days * DAY) - w.t[i0] > tst.max_gap_days * DAY or ic - i0 < 4:
            continue
        r, ok = _window(w, i0, ic)
        if ok.sum() < 3:
            continue
        idx = np.cumprod(1 + r)
        dd = float(np.max(1 - idx / np.maximum.accumulate(np.r_[1.0, idx])[1:]))
        dt = np.diff(w.t[i0:ic + 1]) / DAY
        vol = np.std(r / np.sqrt(dt), ddof=1)
        sharpe = (r.sum() / dt.sum()) / vol * np.sqrt(365) if vol > 0 else np.nan
        # forward
        target = cutoff + tst.fwd_days * DAY
        jf = np.searchsorted(w.t, target, side="right") - 1
        if jf > ic and target - w.t[jf] <= tst.max_gap_days * DAY:
            rf, okf = _window(w, ic, jf)
            fwd = float(np.prod(1 + rf) - 1)
        else:
            fwd = np.nan   # stopped reporting / emptied the account
        rows.append((a, idx[-1] - 1, dd, sharpe, w.pnl[ic] - w.pnl[i0], w.av[ic], fwd))
    return pd.DataFrame(rows, columns=["address", "ret", "dd", "sharpe", "pnl", "av", "fwd"])


def _nw_t(x: np.ndarray, lags: int) -> float:
    """t-stat of the mean with Newey-West errors (weekly cutoffs overlap a 30-day horizon)."""
    x = x[~np.isnan(x)]
    n = len(x)
    if n < 5:
        return np.nan
    e = x - x.mean()
    s = e @ e / n
    for k in range(1, lags + 1):
        s += 2 * (1 - k / (lags + 1)) * (e[k:] @ e[:-k]) / n
    return x.mean() / np.sqrt(s / n) if s > 0 else np.nan


def run(wallets: dict[str, Wallet], tst: Test = Test(), now_ms: int | None = None) -> tuple[pd.DataFrame, dict]:
    rng = np.random.default_rng(tst.seed)
    t_first = min(w.t[0] for w in wallets.values())
    now_ms = now_ms or max(w.t[-1] for w in wallets.values())
    start = (t_first + (tst.past_days + 7) * DAY) // DAY * DAY
    end = now_ms - tst.fwd_days * DAY
    rows = []
    for c in range(int(start), int(end), tst.step_days * DAY):
        f = features(wallets, c, tst)
        live = f.dropna(subset=["fwd"])
        if len(live) < 3 * tst.top_n:
            continue
        fwd = live.fwd.clip(-1, 1)   # winsorize: one +500% month shouldn't swing a 25-trader average
        passers = live[(live.ret >= tst.min_return) & (live.dd <= tst.max_drawdown) & (live.pnl > 0)]
        picks = {
            "filters_top_sharpe": passers.nlargest(tst.top_n, "sharpe"),
            "filters_all": passers,
            "top_return": live.nlargest(tst.top_n, "ret"),     # chasing last quarter's leaderboard
            "top_sharpe": live.nlargest(tst.top_n, "sharpe"),
            "bottom_return": live.nsmallest(tst.top_n, "ret"),
        }
        draws = np.array([fwd.sample(tst.top_n, random_state=rng.integers(1 << 31)).mean()
                          for _ in range(tst.random_draws)])
        # risk-matched control: random 25 from traders who were just as careful (same drawdown cap),
        # whatever they earned. Beating this means skill beyond simply not blowing up.
        careful = live[live.dd <= tst.max_drawdown].fwd.clip(-1, 1)
        cdraws = np.array([careful.sample(tst.top_n, random_state=rng.integers(1 << 31)).mean()
                           for _ in range(tst.random_draws)]) if len(careful) >= 2 * tst.top_n else np.array([np.nan])
        row = {"cutoff": c, "careful_mean": float(cdraws.mean()) if not np.isnan(cdraws).all() else np.nan, "careful_pool": len(careful), "pool": len(live), "dropped_out": int(f.fwd.isna().sum()),
               "pool_mean": fwd.mean(), "pool_median": fwd.median(), "random_mean": draws.mean(),
               "ic_return": live.ret.rank().corr(live.fwd.rank()),
               "ic_sharpe": live.sharpe.rank().corr(live.fwd.rank())}
        for name, p in picks.items():
            m = p.fwd.clip(-1, 1).mean() if len(p) else np.nan
            row[f"{name}_median"] = p.fwd.median() if len(p) else np.nan
            row[f"{name}_n"] = len(p)
            row[f"{name}_mean"] = m
            row[f"{name}_pct_vs_random"] = (draws < m).mean() if len(p) else np.nan
            row[f"{name}_win"] = (p.fwd > 0).mean() if len(p) else np.nan
            row[f"{name}_pct_vs_careful"] = (cdraws < m).mean() if len(p) and not np.isnan(cdraws).all() else np.nan
        # how many picked traders vanished (no forward data) vs the pool
        pf = f[(f.ret >= tst.min_return) & (f.dd <= tst.max_drawdown) & (f.pnl > 0)]
        row["filters_dropped_out"] = pf.fwd.isna().mean() if len(pf) else np.nan
        row["pool_dropped_out"] = f.fwd.isna().mean()
        rows.append(row)
        log.info("%s pool %d passers %d", pd.Timestamp(c, unit="ms").date(), len(live), len(passers))
    res = pd.DataFrame(rows)
    lags = int(np.ceil(tst.fwd_days / tst.step_days))
    summary = {"cutoffs": len(res), "first": res.cutoff.min() if len(res) else None,
               "last": res.cutoff.max() if len(res) else None, "median_pool": res.pool.median() if len(res) else None}
    for name in ("filters_top_sharpe", "filters_all", "top_return", "top_sharpe", "bottom_return"):
        ex = (res[f"{name}_mean"] - res.random_mean).to_numpy()
        summary[name] = {
            "avg_next_30d": res[f"{name}_mean"].mean(),
            "avg_excess_vs_random": np.nanmean(ex),
            "t_stat": _nw_t(ex, lags),
            "share_of_cutoffs_beating_random": np.nanmean(ex > 0),
            "avg_percentile_vs_random": res[f"{name}_pct_vs_random"].mean(),
            "avg_excess_vs_careful": np.nanmean(res[f"{name}_mean"] - res.careful_mean),
            "t_stat_vs_careful": _nw_t((res[f"{name}_mean"] - res.careful_mean).to_numpy(), lags),
            "share_beating_careful": np.nanmean((res[f"{name}_mean"] - res.careful_mean).dropna() > 0),
            "win_rate": res[f"{name}_win"].mean(),
            "avg_n": res[f"{name}_n"].mean(),
            "median_next_30d": res[f"{name}_median"].median(),
        }
    summary["random_avg_next_30d"] = res.random_mean.mean() if len(res) else None
    summary["careful_avg_next_30d"] = res.careful_mean.mean() if len(res) else None
    summary["pool_median_next_30d"] = res.pool_median.median() if len(res) else None
    summary["ic_return"] = {"mean": res.ic_return.mean(), "t_stat": _nw_t(res.ic_return.to_numpy(), lags)}
    summary["ic_sharpe"] = {"mean": res.ic_sharpe.mean(), "t_stat": _nw_t(res.ic_sharpe.to_numpy(), lags)}
    return res, summary


def write_report(res: pd.DataFrame, summary: dict, out_dir: Path, wallets: int, trials: int = 100) -> Path:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    out_dir.mkdir(parents=True, exist_ok=True)
    d = pd.to_datetime(res.cutoff, unit="ms")
    fig, ax = plt.subplots(figsize=(10, 4.5))
    for name, label in (("filters_top_sharpe", "our filters, top 25"), ("top_return", "last quarter's top 25 by return"),
                        ("bottom_return", "last quarter's worst 25")):
        ax.plot(d, (res[f"{name}_mean"] - res.random_mean).rolling(4, min_periods=1).mean() * 100, label=label)
    ax.axhline(0, color="gray", lw=0.8)
    ax.set_ylabel("next-30-day return minus random 25 (%)")
    ax.set_title("Do past winners keep winning? (4-week average)")
    ax.legend(loc="best", fontsize=8)
    fig.tight_layout()
    fig.savefig(out_dir / "skill-over-time.png", dpi=120)
    plt.close(fig)

    crit = 3.3 if trials >= 100 else 2.6   # rough Bonferroni bar for ~100 tried rules (two-sided 5%)

    def line(name, label):
        s = summary[name]
        return (f"| {label} | {s['avg_n']:.0f} | {s['avg_next_30d']:+.1%} | {s['median_next_30d']:+.1%} | {s['avg_excess_vs_random']:+.1%} | "
                f"{s['t_stat']:.1f} | {s['share_of_cutoffs_beating_random']:.0%} | {s['avg_excess_vs_careful']:+.1%} | "
                f"{s['t_stat_vs_careful']:.1f} | {s['win_rate']:.0%} |")

    s = summary
    body = [
        "---", "tags: [research, skill-test]", "---",
        "# Luck vs Edge",
        "",
        f"{wallets:,} wallets, {s['cutoffs']} weekly cutoffs from "
        f"{pd.Timestamp(s['first'], unit='ms').date()} to {pd.Timestamp(s['last'], unit='ms').date()} "
        f"(median pool {s['median_pool']:.0f} traders with $10k+). At each cutoff: pick traders from the past 90 days "
        "only, then measure their next 30 days. Compared with 2,000 random sets of 25 from the same pool.",
        "",
        "| picks | traders | avg next 30d | typical (median) | vs random | t-stat | months beating random | vs careful random | t-stat | traders up |",
        "|---|---|---|---|---|---|---|---|---|---|",
        line("filters_top_sharpe", "Our filters, top 25 by Sharpe"),
        line("filters_all", "Everyone passing our filters"),
        line("top_sharpe", "Top 25 by Sharpe (no filters)"),
        line("top_return", "Top 25 by 90d return"),
        line("bottom_return", "Worst 25 by 90d return"),
        f"| Random 25 | 25 | {s['random_avg_next_30d']:+.1%} | {s['pool_median_next_30d']:+.1%} | | | | | | |",
        f"| Random 25 careful (drawdown <=15%) | 25 | {s['careful_avg_next_30d']:+.1%} | | | | | | | |",
        "",
        f"Rank correlation, past 90d vs next 30d: return {s['ic_return']['mean']:+.3f} (t {s['ic_return']['t_stat']:.1f}), "
        f"Sharpe {s['ic_sharpe']['mean']:+.3f} (t {s['ic_sharpe']['t_stat']:.1f}).",
        "",
        f"How to read: t-stat above about 2 would be significant for one rule tested once. We've tried many "
        f"rules on this project, so treat {crit} as the bar for real evidence.",
        "",
        "![[skill-over-time.png]]",
        "",
        "Limits: curve points are 1-2 weeks apart; leverage and activity filters can't be applied from curves "
        "(raw drawdown <=15% stands in for the copy-drawdown rule); traders who stop reporting in the next 30 "
        "days are left out of that cutoff (share shown in the CSV).",
    ]
    p = out_dir / "Luck vs Edge.md"
    p.write_text("\n".join(body), encoding="utf-8")
    res.to_csv(out_dir / "skill-cutoffs.csv", index=False)
    return p


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="data/universe.sqlite")
    ap.add_argument("--out", default="vault/Data/Research")
    ap.add_argument("--period", default="allTime")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    wallets = load(a.db, a.period)
    log.info("%d wallets", len(wallets))
    res, summary = run(wallets)
    print(pd.Series({k: v for k, v in summary.items()}).to_string())
    write_report(res, summary, Path(a.out), len(wallets))
    if a.json:
        import json
        Path(a.json).write_text(json.dumps(summary, indent=1, default=float))


if __name__ == "__main__":
    main()
