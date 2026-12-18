"""Does the strategy have an edge? Two tests on the history we already store.

1. Skill test: rank traders using only data up to a cutoff date, then look at how
   they did *after* it. If last month's top scorers don't beat the rest next week,
   copying them can't work, whatever the trading rules.

2. Walk-forward backtest: replay the paper strategy hour by hour over the fill
   history (~30 days). Each day traders are re-scored using only data up to that
   day; each hour their positions are rebuilt from their fills, the consensus is
   recomputed, and the same `lcr.paper` rules trade it on historical prices.

Prices come from Hyperliquid candles (run where the API is reachable, e.g. the
`backtest` GitHub workflow) or, for a quick offline check, from the stored fills.

Run:  python -m lcr.backtest --db data/hl.sqlite --out vault/Data/Backtest
"""

from __future__ import annotations

import argparse
import logging
import math
import sqlite3
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
import pandas as pd

from . import paper, riskstats, scoring

log = logging.getLogger("lcr.backtest")
DAY_MS = 86_400_000
HOUR_MS = 3_600_000


# -- positions from fills -----------------------------------------------------

def _is_spot(coin: pd.Series) -> pd.Series:
    """Spot fills ("@107", "PURR/USDC") aren't perp positions and can't be copied as one."""
    return coin.str.startswith("@") | coin.str.contains("/", regex=False)


@dataclass
class PositionBook:
    """Step functions of signed position size per (address, coin)."""
    t0: int
    series: dict[str, list[tuple[str, np.ndarray, np.ndarray]]]   # address -> [(coin, times, sizes)]
    known_from: dict[str, int] = None   # per wallet: positions are only known from here on

    def known(self, address: str, t_ms: int) -> bool:
        return (self.known_from or {}).get(address, self.t0 - 1) <= t_ms

    def at(self, addresses, t_ms: int) -> pd.DataFrame:
        rows = []
        for a in addresses:
            if not self.known(a, t_ms):
                continue
            for coin, times, sizes in self.series.get(a, ()):
                i = np.searchsorted(times, t_ms, side="right") - 1
                if i >= 0 and sizes[i] != 0:
                    rows.append((a, coin, float(sizes[i])))
        return pd.DataFrame(rows, columns=["address", "coin", "szi"])


def build_book(fills: pd.DataFrame, snapshot: pd.DataFrame, skip_check=frozenset(),
               known_from: dict[str, int] | None = None, t0: int | None = None) -> tuple[PositionBook, dict]:
    """Rebuild positions over the fill window. Before a coin's first fill the position
    is that fill's `start_position` (held since before the window); coins held now
    with no fills in the window were held all along. Spot fills (`@...`) are ignored."""
    f = fills[~_is_spot(fills.coin)].sort_values(["address", "coin", "time_ms"])
    t0 = t0 if t0 is not None else (int(f.time_ms.min()) if len(f) else 0)
    signed = np.where(f.side == "B", f.sz, -f.sz)
    f = f.assign(after=f.start_position + signed)
    series: dict[str, list] = {}
    last = {}
    for (a, coin), g in f.groupby(["address", "coin"], sort=False):
        times = np.r_[t0 - 1, g.time_ms.to_numpy()]
        sizes = np.r_[g.start_position.iloc[0], g.after.to_numpy()]
        series.setdefault(a, []).append((coin, times, sizes))
        last[(a, coin)] = sizes[-1]
    snap = snapshot[(snapshot.szi != 0) & ~_is_spot(snapshot.coin)]
    for r in snap.itertuples():
        if (r.address, r.coin) not in last:
            series.setdefault(r.address, []).append((r.coin, np.array([t0 - 1]), np.array([float(r.szi)])))
    # How well does the rebuilt book match the positions snapshot? (sanity check)
    now = {(r.address, r.coin): float(r.szi) for r in snap.itertuples()}
    # (high-frequency wallets are skipped: their fill history is cut off, and they never pass anyway)
    keys = [k for k in last if k[0] in set(snapshot.address) and k[0] not in skip_check]
    ok = sum(math.isclose(last[k], now.get(k, 0.0), rel_tol=1e-3, abs_tol=1e-6) for k in keys)
    return PositionBook(t0, series, known_from or {}), {"checked": len(keys), "match": ok}


def hourly_fill_prices(fills: pd.DataFrame) -> pd.DataFrame:
    """Last traded price per coin per hour (forward-filled), from the stored fills."""
    f = fills[~_is_spot(fills.coin)]
    h = (f.assign(hour=f.time_ms // HOUR_MS * HOUR_MS).sort_values("time_ms")
         .groupby(["hour", "coin"]).px.last().unstack().sort_index())
    full = np.arange(h.index.min(), h.index.max() + HOUR_MS, HOUR_MS)
    return h.reindex(full).ffill()


def account_value_at(equity: pd.DataFrame, t_ms: int) -> pd.Series:
    out = {}
    for a, g in equity.groupby("address"):
        g = g[g.t_ms <= t_ms]
        if len(g):
            out[a] = float(g.value.iloc[-1])
    return pd.Series(out, dtype=float)


def snapshot_at(data: dict, book: PositionBook, prices: pd.DataFrame, t_ms: int) -> dict:
    """The data dict `scoring` expects, as it would have looked at t_ms (no later data)."""
    hour = t_ms // HOUR_MS * HOUR_MS
    px = prices.loc[:hour].iloc[-1] if len(prices.loc[:hour]) else pd.Series(dtype=float)
    pos = book.at(list(book.series), t_ms)
    pos["position_value"] = (pos.szi.abs() * pos.coin.map(px)).fillna(0.0)
    pos["leverage"] = np.nan
    acct = account_value_at(scoring.equity_curve(data["curves"]), t_ms)
    ntl = pos.groupby("address").position_value.sum()
    accounts = pd.DataFrame({"address": acct.index, "account_value": acct.values,
                             "total_ntl_pos": ntl.reindex(acct.index).fillna(0.0).values})
    return {
        "wallets": data["wallets"],
        "curves": data["curves"][data["curves"].t_ms <= t_ms],
        "leaderboard": data["leaderboard"].iloc[0:0],
        "accounts": accounts,
        "positions": pos,
        "fills": data["fills"][data["fills"].time_ms <= t_ms],
    }


def score_at(data, book, prices, t_ms, rules: scoring.ScoreRules) -> tuple[pd.DataFrame, dict]:
    snap = snapshot_at(data, book, prices, t_ms)
    # Fills only go back to the start of the window, so scale the activity bar to what's visible.
    seen_days = min(30.0, (t_ms - book.t0) / DAY_MS)
    r = replace(rules, min_fills_30d=max(1, math.ceil(rules.min_fills_30d * seen_days / 30)))
    return scoring.score(scoring.wallet_metrics(snap, now_ms=t_ms), r), snap


# -- skill test ------------------------------------------------------------------

def skill_test(data: dict, book: PositionBook, prices: pd.DataFrame, now_ms: int,
               cutoffs_days=(28, 21, 14, 7), horizon_days: int = 7,
               rules: scoring.ScoreRules = scoring.ScoreRules()) -> tuple[pd.DataFrame, pd.DataFrame]:
    """For each cutoff, score with data up to it, then measure each wallet's
    time-weighted return over the following `horizon_days`."""
    rows = []
    for back in cutoffs_days:
        c = now_ms - back * DAY_MS
        end = c + horizon_days * DAY_MS
        scored, _ = score_at(data, book, prices, c, rules)
        later = scoring.wallet_metrics(snapshot_at(data, book, prices, end), now_ms=end)
        fwd = later.set_index("address")[f"return_{horizon_days}d"]
        s = scored.assign(cutoff_days_ago=back, fwd_return=scored.address.map(fwd))
        rows.append(s[["cutoff_days_ago", "address", "passes", "score", "return_30d", "sharpe_90d",
                       "fwd_return"]])
    df = pd.concat(rows, ignore_index=True).dropna(subset=["fwd_return", "return_30d"])
    df["fwd_return"] = df.fwd_return.clip(-1, 5)

    def summarize(g):
        passers = g[g.passes]
        top10 = passers.nlargest(10, "score")
        return pd.Series({
            "wallets": len(g),
            "passers": len(passers),
            "rank_corr_past_vs_next": g.return_30d.rank().corr(g.fwd_return.rank()),
            "passers_median_next": passers.fwd_return.median(),
            "top10_median_next": top10.fwd_return.median(),
            "others_median_next": g[~g.passes].fwd_return.median(),
            "passers_positive_share": (passers.fwd_return > 0).mean() if len(passers) else np.nan,
            "others_positive_share": (g[~g.passes].fwd_return > 0).mean(),
        })
    summary = df.groupby("cutoff_days_ago").apply(summarize, include_groups=False).sort_index(ascending=False)
    summary.loc["all"] = summarize(df)
    return df, summary


# -- historical market data for lcr.paper ----------------------------------------------

class HistoricalClient:
    """Serves `lcr.paper` the same calls as HyperliquidClient, from stored history,
    never returning anything after `self.now` (no look-ahead)."""

    def __init__(self, hourly: dict[str, pd.DataFrame], funding: dict[str, pd.DataFrame] | None = None):
        self.hourly = {c: d.sort_values("t").reset_index(drop=True) for c, d in hourly.items()}
        self._h = {c: {k: d[k].to_numpy() for k in ("t", "o", "h", "l", "c")} for c, d in self.hourly.items()}
        self._d = {}
        for c, d in self.hourly.items():
            x = d.assign(day=d.t // DAY_MS * DAY_MS)
            g = x.groupby("day").agg(o=("o", "first"), h=("h", "max"), l=("l", "min"), c=("c", "last"),
                                     n=("t", "size"))
            g = g[g.n == 24]                                     # complete days only
            self._d[c] = {"t": g.index.to_numpy(), **{k: g[k].to_numpy() for k in ("o", "h", "l", "c")}}
        self._f = {c: (f.sort_values("time").time.to_numpy(), f.sort_values("time").rate.to_numpy())
                   for c, f in (funding or {}).items()}
        self.now = 0

    def meta_and_asset_ctxs(self, dex=""):
        if dex:
            return [], []
        uni, ctx = [], []
        for coin, a in self._h.items():
            i = np.searchsorted(a["t"], self.now, side="right") - 1
            if i >= 0:
                px = a["o"][i] if a["t"][i] == self.now else a["c"][i]
                uni.append({"name": coin})
                ctx.append({"markPx": str(px), "funding": "0"})
        return uni, ctx

    @staticmethod
    def _rows(a, lo, hi):
        return [{"t": int(a["t"][k]), "o": a["o"][k], "h": a["h"][k], "l": a["l"][k], "c": a["c"][k]}
                for k in range(lo, hi)]

    def candles(self, coin, interval, start, end):
        end = min(end, self.now)
        if interval == "1d":
            a = self._d.get(coin)
            if a is None:
                return []
            lo = np.searchsorted(a["t"], start, side="left")
            hi = np.searchsorted(a["t"], end - DAY_MS, side="right")      # day must be complete by `end`
            return self._rows(a, lo, hi)
        # Minute candles aren't available this far back; hourly ones stand in.
        a = self._h.get(coin)
        if a is None:
            return []
        lo = np.searchsorted(a["t"], start, side="left")
        hi = np.searchsorted(a["t"], end - HOUR_MS, side="right")
        return self._rows(a, lo, hi)

    def funding_history(self, coin, start, end=None):
        f = self._f.get(coin)
        if f is None:
            return []
        end = min(end or self.now, self.now)
        lo = np.searchsorted(f[0], start, side="right")
        hi = np.searchsorted(f[0], end, side="right")
        return [{"time": int(f[0][k]), "fundingRate": str(f[1][k])} for k in range(lo, hi)]


def hourly_from_fills(prices: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Offline stand-in for candles: hourly last-trade prices, so high = low = close."""
    out = {}
    for coin in prices.columns:
        s = prices[coin].dropna()
        out[coin] = pd.DataFrame({"t": s.index.astype("int64"), "o": s.values, "h": s.values,
                                  "l": s.values, "c": s.values})
    return out


def fetch_history(client, coins, start_ms, end_ms) -> tuple[dict, dict]:
    """Hourly candles (plus 40 days before the start, for correlations) and hourly funding."""
    hourly, funding = {}, {}
    for coin in coins:
        try:
            rows, t = [], start_ms - 40 * DAY_MS
            while t < end_ms:
                chunk = client.candles(coin, "1h", t, min(end_ms, t + 200 * DAY_MS))
                if not chunk:
                    break
                rows += chunk
                t = max(int(c["t"]) for c in chunk) + HOUR_MS
                if len(chunk) < 100:
                    break
            if rows:
                hourly[coin] = pd.DataFrame([{"t": int(c["t"]), "o": float(c["o"]), "h": float(c["h"]),
                                              "l": float(c["l"]), "c": float(c["c"])} for c in rows]
                                            ).drop_duplicates("t")
            fr, t = [], start_ms
            while t < end_ms:
                chunk = client.funding_history(coin, t, end_ms)
                if not chunk:
                    break
                fr += chunk
                nt = max(int(f["time"]) for f in chunk) + 1
                if nt <= t or len(chunk) < 400:
                    break
                t = nt
            if fr:
                funding[coin] = pd.DataFrame([{"time": int(f["time"]), "rate": float(f["fundingRate"])}
                                              for f in fr]).drop_duplicates("time")
        except Exception as e:
            log.warning("history for %s failed: %s", coin, e)
    return hourly, funding


# -- walk-forward backtest -------------------------------------------------------------

@dataclass
class Timeline:
    """Per hour: the consensus the strategy would have seen. Built once, shared by all variants."""
    hours: list[int]
    consensus: dict[int, pd.DataFrame]      # hour -> consensus frame (before the entry bar)
    top_by_day: dict[int, pd.DataFrame]


def build_timeline(data, book, prices, start_ms, end_ms, rules: scoring.ScoreRules = scoring.ScoreRules(),
                   top_n: int = 25, max_holder_leverage: float | None = 7.0) -> Timeline:
    hours = list(range(start_ms // HOUR_MS * HOUR_MS + HOUR_MS, end_ms, HOUR_MS))
    equity = scoring.equity_curve(data["curves"])
    cons, tops = {}, {}
    scored = None
    for h in hours:
        day = h // DAY_MS * DAY_MS
        if day not in tops:
            scored, _ = score_at(data, book, prices, day, rules)
            known = scored.address.map(lambda a: book.known(a, day))
            tops[day] = scored[scored.passes & known].head(top_n)[["address", "score"]]
            log.info("%s: %d passers", pd.Timestamp(day, unit="ms").date(), int(scored.passes.sum()))
        top = tops[day]
        pos = book.at(list(top.address), h)
        px = prices.loc[:h].iloc[-1] if len(prices.loc[:h]) else pd.Series(dtype=float)
        pos["position_value"] = (pos.szi.abs() * pos.coin.map(px)).fillna(0.0)
        pos["leverage"] = np.nan
        acct = account_value_at(equity[equity.address.isin(top.address)], h)
        lev = pos.groupby("address").position_value.sum() / acct.where(acct > 0)
        s = top.assign(passes=True, effective_leverage=top.address.map(lev).fillna(0.0))
        cons[h] = scoring.consensus(s, pos, top_n=top_n, max_holder_leverage=max_holder_leverage)
    return Timeline(hours, cons, tops)


def run_variant(tl: Timeline, client: HistoricalClient, rules: paper.PaperRules, db_path: str) -> dict:
    Path(db_path).unlink(missing_ok=True)
    conn = paper.connect(db_path)
    for h in tl.hours:
        client.now = h
        paper.cycle(conn, client, rules, tl.consensus[h], h, dexes=("",), log_all=False)
    out = paper.load_paper(db_path)
    conn.close()
    return out


def summarize_run(res: dict, rules: paper.PaperRules) -> dict:
    eq, tr = res["equity"], res["trades"]
    closed = tr[tr.closed_ms.notna()]
    curve = eq.equity.to_numpy()
    peak = np.maximum.accumulate(curve) if len(curve) else curve
    return {
        "final_equity": float(curve[-1]) if len(curve) else rules.starting_equity,
        "return": float(curve[-1] / rules.starting_equity - 1) if len(curve) else 0.0,
        "max_drawdown": float(np.max(1 - curve / peak)) if len(curve) else 0.0,
        "trades": int(len(tr)),
        # how much rests on one lucky trade: the return with the single best trade taken out
        "return_without_best_trade": float((curve[-1] - max(closed.pnl.max(), 0)) / rules.starting_equity - 1)
                                     if len(curve) and len(closed) else np.nan,
        "win_rate": float((closed.pnl > 0).mean()) if len(closed) else np.nan,
        "stopped_out": int((closed.exit_reason == "stop-loss").sum()),
        "fees": float(tr.fees.sum()),
        "funding": float(tr.funding.sum()),
        **riskstats.curve_stats(eq.ts_ms.to_numpy(), curve),
        "monte_carlo": riskstats.monte_carlo(closed.pnl.to_numpy(), rules.starting_equity),
    }


VARIANTS = {
    "live rules (4+ holders, 75%, stop 10% of margin)": {},
    "tight stop (5% of margin)": {"stop_loss_margin_pct": 0.05},
    "wide stop (20% of margin)": {"stop_loss_margin_pct": 0.20},
    "no stop": {"stop_loss_margin_pct": 10.0},
    "looser entry (3+ holders, 70%)": {"min_holders_entry": 3, "min_agreement_entry": 0.7},
    "stricter entry (5+ holders, 80%)": {"min_holders_entry": 5, "min_agreement_entry": 0.8},
}


def benchmark(client: HistoricalClient, coin: str, start: int, end: int, side: int, lev: float,
              equity0: float) -> pd.Series:
    d = client.hourly[coin]
    d = d[(d.t >= start) & (d.t <= end)]
    if d.empty:
        return pd.Series(dtype=float)
    r = d.c.to_numpy() / d.o.iloc[0] - 1
    return pd.Series(equity0 * (1 + side * lev * r), index=d.t.to_numpy())


# -- report ------------------------------------------------------------------------------

def _pct(x):
    return "–" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x:+.1%}"


def _num(x):
    return "–" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x:.2f}"


def _loss(x):
    return "–" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x:.1%}"


def _skill_lines(s: pd.DataFrame) -> list[str]:
    return [f"| {i if i == 'all' else f'{i} days ago'} | {int(r.wallets)} | {int(r.passers)} | "
            f"{r.rank_corr_past_vs_next:+.2f} | {_pct(r.top10_median_next)} | {_pct(r.passers_median_next)} | "
            f"{_pct(r.others_median_next)} | {r.passers_positive_share:.0%} vs {r.others_positive_share:.0%} |"
            for i, r in s.iterrows()]


SKILL_HEAD = ["| cutoff | wallets | passers | rank corr | top 10 next | passers next | others next | "
              "% positive (passers vs others) |", "|---|---|---|---|---|---|---|---|"]


def write_report(out_dir: Path, skill_summary: pd.DataFrame, results: dict, summaries: pd.DataFrame,
                 bench: dict, meta: dict, skill30: pd.DataFrame | None = None) -> Path:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    out_dir.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(11, 5))
    for name, res in results.items():
        eq = res["equity"]
        ax.plot(pd.to_datetime(eq.ts_ms, unit="ms"), eq.equity, label=name, lw=2 if "live rules" in name else 1)
    for name, s in bench.items():
        ax.plot(pd.to_datetime(s.index, unit="ms"), s.values, ls="--", lw=1, label=name)
    ax.axhline(500, color="gray", lw=0.8)
    ax.set_ylabel("$"); ax.set_title("Walk-forward backtest: $500 paper account"); ax.legend(fontsize=8)
    ax.grid(alpha=0.3)
    plt.tight_layout(); fig.savefig(out_dir / "backtest-equity.png", dpi=110); plt.close(fig)

    var_lines = [f"| {n} | {_pct(r['return'])} | {_pct(r.return_without_best_trade)} | {r.max_drawdown:.1%} | {int(r.trades)} | "
                 f"{'–' if np.isnan(r.win_rate) else f'{r.win_rate:.0%}'} | {int(r.stopped_out)} | "
                 f"${r.fees:.2f} | ${r.funding:+.2f} |" for n, r in summaries.iterrows()]
    risk_lines = [f"| {n} | {_num(r.sortino)} | {_loss(r.var_95)} | {_loss(r.cvar_95)} | "
                  f"{riskstats.mc_line(r.monte_carlo)} |" for n, r in summaries.iterrows()]
    bench_lines = [f"| {n} | {_pct(float(v.iloc[-1] / 500 - 1)) if len(v) else '–'} |" for n, v in bench.items()]
    base = results[next(iter(results))]["trades"]
    trade_lines = [f"| {pd.Timestamp(t.opened_ms, unit='ms'):%m-%d %H:%M} | {t.coin} | {t.side} | {t.entry_px:.6g} | "
                   f"{'' if pd.isna(t.exit_px) else f'{t.exit_px:.6g}'} | "
                   f"{'' if pd.isna(t.pnl) else f'{t.pnl:+.2f}'} | {'still open' if pd.isna(t.exit_reason) else t.exit_reason} |"
                   for t in base.itertuples()]
    body = [
        "---", "tags: [backtest]", f"updated: {meta['generated']}", "---",
        "# Backtest", "",
        f"Generated {meta['generated']} UTC over {meta['window']}. Prices: {meta['prices']}. "
        f"Top traders with known positions per day: {meta.get('traders_per_day', '–')}; "
        f"wallets with backfilled older trades: {meta.get('backfilled', 0)}.",
        "Nothing here uses hindsight: each day traders are scored only on data up to that day, and each hour "
        "their positions are rebuilt from their own fills up to that hour.", "",
        "## 1. Skill test: do top-ranked traders keep winning?",
        "Rank everyone with data up to a cutoff, then measure each trader's time-weighted return over the "
        f"next {meta['horizon']} days. A rank correlation near 0 means past rank says nothing about the next week.",
        "",
        "### Next 7 days (recent weeks, dense data)", *SKILL_HEAD, *_skill_lines(skill_summary), "",
        *(["### Next 30 days (monthly cutoffs over the whole window)", *SKILL_HEAD, *_skill_lines(skill30), ""]
          if skill30 is not None else []),
        "## 2. Walk-forward backtest of the paper strategy", "",
        "![[backtest-equity.png]]", "",
        "| variant | return | without best trade | max drawdown | trades | win rate | stopped out | fees | funding |",
        "|---|---|---|---|---|---|---|---|---|", *var_lines, "",
        "### Risk check: luck of the trade order",
        "Sortino is like Sharpe but only counts down days. VaR 95% is the daily loss exceeded on 1 day in 20; "
        "CVaR is the average loss on those days. The Monte Carlo column replays each variant's closed trades in "
        "5,000 random orders (method adapted from LSE Terminal, MIT); a wide range or a high chance of loss means "
        "the single result above leans on luck. Few trades mean rough numbers.", "",
        "| variant | Sortino | VaR 95% (1 day) | CVaR 95% | Monte Carlo |", "|---|---|---|---|---|", *risk_lines, "",
        "| benchmark (same period) | return |", "|---|---|", *bench_lines, "",
        "### Trades under the live rules",
        "| opened (UTC) | market | side | entry | exit | PnL | reason |", "|---|---|---|---|---|---|---|",
        *(trade_lines or ["| – | no trades | | | | | |"]), "",
        "## Caveats",
        "- Before the last 30 days, traders are ranked on PnL curves sampled about every 10 days (that's all "
        "Hyperliquid keeps), so older rankings are coarser.",
        "- A wallet whose 10,000-fill history doesn't reach back far enough is left out until its history starts.",
        "- The trader pool was picked from today's leaderboard, which partly rewards last month's results. That "
        "flatters every trader's \"next week\" a bit (survivorship); the comparison between passers and others is "
        "fairer than the absolute numbers.",
        "- The trader pool comes from today's leaderboard; traders who blew up and left it aren't in the past "
        "pools. That survivorship flatters older periods.",
        "- Stops are checked on hourly candles (1-minute history doesn't go back far enough), and trades react on "
        "the hour, a bit slower than the live 15-minute checker.",
        f"- Rebuilt positions matched the live snapshot for {meta['book_match']} wallet-market pairs "
        "(high-frequency wallets excluded; they never pass the filters).",
        "",
    ]
    path = out_dir / "Backtest.md"
    path.write_text("\n".join(body), encoding="utf-8")
    return path


def load_all(db: str, history_db: str | None):
    """Main database plus backfilled history, merged. Returns (data, fills_for_book, known_from, t0)."""
    data = scoring.load(db)
    con = sqlite3.connect(db)
    fills = pd.read_sql("SELECT address, tid, time_ms, coin, side, px, sz, dir, start_position, closed_pnl, fee "
                        "FROM fills", con)
    con.close()
    t0 = int(fills.time_ms.min())
    known = {}
    if history_db and Path(history_db).exists():
        from . import history
        hf, cov = history.load(history_db)
        fills = pd.concat([hf, fills], ignore_index=True).drop_duplicates(["address", "tid"])
        known = dict(zip(cov.address, cov.known_from_ms))
        t0 = int(cov.requested_from_ms.min()) if len(cov) else t0
        # Wallets without backfill are only known from the start of the daily pull's own window.
        base = int(data["fills"].time_ms.min())
        for a in set(fills.address) - set(known):
            known[a] = base
    data["fills"] = fills[["address", "time_ms", "coin", "dir", "px", "sz", "start_position", "closed_pnl", "fee"]]
    return data, fills, known, t0


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="data/hl.sqlite")
    ap.add_argument("--history-db", default="data/history.sqlite")
    ap.add_argument("--max-days", type=int, default=160, help="how far back to backtest (hourly candles reach ~200 days)")
    ap.add_argument("--backfill", action="store_true", help="fetch older fills for likely top traders first")
    ap.add_argument("--out", default="vault/Data/Backtest")
    ap.add_argument("--offline", action="store_true", help="use stored fill prices instead of Hyperliquid candles")
    ap.add_argument("--backfill-only", action="store_true")
    ap.add_argument("--candidates-file", help="extra wallets to backfill, one address per line")
    ap.add_argument("--max-pages", type=int, default=5)
    ap.add_argument("--quick", action="store_true", help="one variant only (smoke test)")
    ap.add_argument("--dump-prices", help="only fetch candles + funding for the most-traded markets and pickle them here")
    ap.add_argument("--dump-coins", type=int, default=100)
    ap.add_argument("--work", default="data/backtest")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    data0 = scoring.load(args.db)
    now_ms = int(data0["runs"].started_ms.max())
    want_start = (now_ms - args.max_days * DAY_MS) // DAY_MS * DAY_MS
    if args.backfill:
        from . import history
        from .hl_api import HyperliquidClient
        cands = history.candidates(data0, want_start, now_ms)
        if args.candidates_file:
            extra = [l.strip().lower() for l in open(args.candidates_file) if l.strip()]
            cands = extra + [c for c in cands if c not in set(extra)]
        log.info("%d candidate wallets for backfill", len(cands))
        recent = data0["fills"].groupby("address").agg(first_ms=("time_ms", "min"), n=("time_ms", "size"))
        hconn = history.connect(args.history_db)
        log.info("backfill %s", history.backfill(HyperliquidClient(weight_per_minute=1100), hconn, cands,
                                                  want_start, recent, max_pages=args.max_pages))
        hconn.close()
    if args.backfill_only:
        return

    data, fills, known, t0 = load_all(args.db, args.history_db)
    hf = set(data["wallets"].loc[data["wallets"].high_frequency == 1, "address"])
    book, check = build_book(fills, data["positions"], skip_check=hf, known_from=known, t0=t0)
    prices = hourly_fill_prices(data["fills"])
    start_ms = max(want_start, t0 + 2 * DAY_MS)
    span_days = (now_ms - start_ms) / DAY_MS
    log.info("book check %s; backtest %.0f days", check, span_days)

    if args.dump_prices:
        import gzip, pickle
        from .hl_api import HyperliquidClient
        perp = fills[~_is_spot(fills.coin)]
        coins = list(perp.coin.value_counts().head(args.dump_coins).index)
        coins = sorted(set(coins) | {"BTC", "ETH", "SOL", "HYPE"})
        hourly, funding = fetch_history(HyperliquidClient(weight_per_minute=1100), coins, start_ms, now_ms)
        Path(args.dump_prices).parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(args.dump_prices, "wb") as fh:
            pickle.dump({"hourly": hourly, "funding": funding, "start_ms": start_ms, "now_ms": now_ms}, fh)
        log.info("dumped prices for %d coins (%d with funding)", len(hourly), len(funding))
        return

    detail, skill = skill_test(data, book, prices, now_ms)
    long_cutoffs = tuple(d for d in range(30, int(span_days) + 1, 30))
    detail30, skill30 = (skill_test(data, book, prices, now_ms, cutoffs_days=long_cutoffs, horizon_days=30)
                         if len(long_cutoffs) >= 2 else (None, None))
    log.info("skill test\n%s\n%s", skill.to_string(), "" if skill30 is None else skill30.to_string())

    tl = build_timeline(data, book, prices, start_ms, now_ms)
    coins = sorted({c for d in tl.consensus.values() for c in d[d.traders >= 3].coin} | {"BTC"})
    if args.offline:
        hourly, funding = hourly_from_fills(prices), {}
        source = "last-trade prices from stored fills (offline check)"
    else:
        from .hl_api import HyperliquidClient
        hourly, funding = fetch_history(HyperliquidClient(), coins, start_ms, now_ms)
        source = "Hyperliquid hourly candles and hourly funding"
    client = HistoricalClient(hourly, funding)

    work = Path(args.work); work.mkdir(parents=True, exist_ok=True)
    results, rows = {}, {}
    for name, overrides in list(VARIANTS.items())[: 1 if args.quick else None]:
        r = replace(paper.PaperRules(), **overrides)
        res = run_variant(tl, client, r, str(work / f"{len(results)}.sqlite"))
        results[name], rows[name] = res, summarize_run(res, r)
        log.info("%s: %s", name, rows[name])
    summaries = pd.DataFrame(rows).T
    bench = {}
    if "BTC" in client.hourly:
        bench["hold BTC long, 1x"] = benchmark(client, "BTC", tl.hours[0], now_ms, +1, 1, 500)
        bench["hold BTC short, 1x"] = benchmark(client, "BTC", tl.hours[0], now_ms, -1, 1, 500)
    tops = pd.Series({d: len(t) for d, t in tl.top_by_day.items()})
    meta = {"generated": pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%d %H:%M"),
            "window": f"{pd.Timestamp(tl.hours[0], unit='ms'):%Y-%m-%d} to {pd.Timestamp(now_ms, unit='ms'):%Y-%m-%d} "
                      f"({span_days:.0f} days)",
            "prices": source, "horizon": 7, "book_match": f"{check['match']}/{check['checked']}",
            "traders_per_day": f"{tops.min()}-{tops.max()} (median {tops.median():.0f})",
            "backfilled": sum(1 for a, k in known.items() if k < int(data0['fills'].time_ms.min()))}
    path = write_report(Path(args.out), skill, results, summaries, bench, meta, skill30)
    detail.to_csv(work / "skill_detail.csv", index=False)
    summaries.to_csv(work / "variants.csv")
    print(path)


if __name__ == "__main__":
    main()
