import json, sys
cells = []
def md(s): cells.append({"cell_type": "markdown", "metadata": {}, "source": s.strip("\n")})
def code(s): cells.append({"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": s.strip("\n")})

md("""
# Trader scoring: who's actually worth following?

Scores the wallets the daily job tracks on **consistency**, not just PnL:

- Profitable over **7, 30 and 90 days, and all time**, and up at least **10% over 90 days**
- Returns are **time-weighted**: PnL in each stretch ÷ account value at its start. Deposits and withdrawals can't inflate them, and a $5M account that made $50k shows +1%, not "+$50k". `net_flows_30d` shows money moved in (+) or out (−).
- Low **drawdown at your leverage**: their 90-day drawdown × 2.5 ÷ their leverage must be ≤ 15%. That's the drop you'd feel copying them at 2.5x.
- A steady PnL curve (**Sharpe-like** ratio)
- Sane **leverage** (≤ 10x right now)
- A real **track record** (≥ 60 days) with enough trades to judge (≥ 10 in 30 days)
- Not a **bot / market maker** (too many trades to copy after fees)

Then it checks what the top scorers hold **right now** and where they agree.

Run top to bottom (**Run → Run All**). The first cell downloads the latest data.
""")
code("""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path.cwd().parent / "src"))   # use the repo's code without installing

import warnings
import pandas as pd
import matplotlib.pyplot as plt
warnings.filterwarnings("ignore", message="Glyph .* missing from font")  # some display names use CJK characters
from lcr import data, paper, scoring

pd.set_option("display.max_columns", 40)
pd.set_option("display.width", 200)
plt.rcParams.update({"figure.figsize": (11, 5), "axes.grid": True, "grid.alpha": 0.3,
                     "axes.spines.top": False, "axes.spines.right": False})

DB = data.fetch_latest(pathlib.Path.cwd().parent / "data" / "hl.sqlite")
d = scoring.load(str(DB))
runs = d["runs"]
print(f"{len(runs)} daily runs, latest {pd.to_datetime(runs.started_ms.max(), unit='ms'):%Y-%m-%d %H:%M} UTC")
print(f"{len(d['wallets'])} wallets tracked, {len(d['fills']):,} fills, {len(d['positions']):,} open positions in the latest snapshot")
""")
md("## 1. Score every tracked wallet")
code("""
rules = scoring.ScoreRules()          # change thresholds here, e.g. scoring.ScoreRules(max_effective_leverage=5)
metrics = scoring.wallet_metrics(d)
scored = scoring.score(metrics, rules)
ranked = scored[scored.passes]
print(f"{len(ranked)} of {len(scored)} wallets pass every filter")

def short(a): return a[:6] + "…" + a[-4:]
def name(r):
    for n in (r.liquid_name, r.display_name):
        if isinstance(n, str) and n.strip():
            return n
    return short(r.address)
scored["name"] = scored.apply(name, axis=1)

cols = ["name", "score", "return_7d", "return_30d", "return_90d", "pnl_90d", "net_flows_30d", "sharpe_90d", "drawdown_90d",
        "drawdown_at_copy", "win_time_ratio_90d", "effective_leverage", "fills_30d", "track_record_days",
        "stock_share_of_notional", "typical_account_value", "is_liquid"]
(scored[scored.passes][cols].head(25)
   .style.format({"score": "{:.0f}", "return_7d": "{:.1%}", "return_30d": "{:.1%}", "pnl_90d": "${:,.0f}",
                  "net_flows_30d": "${:,.0f}",
                  "return_90d": "{:.0%}", "sharpe_90d": "{:.1f}", "drawdown_90d": "{:.0%}", "drawdown_at_copy": "{:.0%}",
                  "win_time_ratio_90d": "{:.0%}", "effective_leverage": "{:.1f}x", "fills_30d": "{:.0f}",
                  "track_record_days": "{:.0f}", "stock_share_of_notional": "{:.0%}",
                  "typical_account_value": "${:,.0f}"}, na_rep="–")
   .background_gradient(subset=["score"], cmap="Greens"))
""")
md("""
### Why most wallets fail

Each bar counts wallets that failed that rule (a wallet can fail several). This is the survivorship-bias check from the plan: a big PnL number usually doesn't survive these filters.
""")
code("""
reasons = scored.loc[~scored.passes, "fail_reasons"].str.split(", ").explode().value_counts()
ax = reasons.sort_values().plot.barh(color="#c0504d")
ax.set_title(f"Why wallets were filtered out ({(~scored.passes).sum()} of {len(scored)})")
ax.set_xlabel("wallets"); plt.tight_layout(); plt.show()
""")
md("## 2. Return vs. drawdown at your leverage (last 90 days)\n\nTop-left is where you want to be: high return, small drawdown. Green = passes every filter.")
code("""
s = scored.dropna(subset=["return_90d", "drawdown_at_copy"])
s = s[s.return_90d.between(-2, 5)]
fig, ax = plt.subplots()
s = s[s.drawdown_at_copy <= 1]
ax.scatter(s.loc[~s.passes, "drawdown_at_copy"], s.loc[~s.passes, "return_90d"], s=12, c="#bbbbbb", label="filtered out")
ax.scatter(s.loc[s.passes, "drawdown_at_copy"], s.loc[s.passes, "return_90d"], s=30, c="#2e7d32", label="passes")
ax.axvline(rules.max_copy_drawdown, color="#c62828", ls="--", lw=1, label=f"{rules.max_copy_drawdown:.0%} limit")
for _, r in s[s.passes].head(10).iterrows():
    ax.annotate(r["name"], (r.drawdown_at_copy, r.return_90d), fontsize=8, xytext=(4, 2), textcoords="offset points")
ax.axhline(0, color="black", lw=0.8)
ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda x, _: f"{x:.0%}"))
ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda y, _: f"{y:.0%}"))
ax.set_xlabel(f"max 90-day drawdown if copied at {rules.copy_leverage:g}x"); ax.set_ylabel("90-day time-weighted return")
ax.legend(); plt.tight_layout(); plt.show()
""")
md("## 3. PnL curves of the top 10\n\nCumulative PnL over 90 days as a share of each trader's typical account size, so big and small accounts are comparable. Smooth upward lines are what consistency looks like.")
code("""
curve = scoring.pnl_curve(d["curves"])
now = curve.t_ms.max()
fig, ax = plt.subplots()
for _, r in ranked.head(10).iterrows():
    c = curve[(curve.address == r.address) & (curve.t_ms >= now - 90 * scoring.DAY_MS)].sort_values("t_ms")
    if c.empty or not r.typical_account_value: continue
    ax.plot(pd.to_datetime(c.t_ms, unit="ms"), (c.value - c.value.iloc[0]) / r.typical_account_value,
            label=scored.loc[scored.address == r.address, "name"].iloc[0])
ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda y, _: f"{y:.0%}"))
ax.set_ylabel("PnL / typical account value"); ax.legend(fontsize=8, ncol=2)
plt.tight_layout(); plt.show()
""")
md("""
## 4. What the top traders hold right now (consensus)

For the top 25 scorers: how many hold each market, and how many agree on direction. A **signal** means at least 3 of them hold it and at least 70% are on the same side. Only traders running 7x account leverage or less are counted, so a few max-leverage gamblers can't create a signal. Markets with a prefix like `xyz:` are stocks, indices and commodities.

The Anthropic pre-IPO perp (`xyz:ANT`) is left out on purpose: your plan's rule is not to trade it based on Claude's input.
""")
code("""
cons = scoring.consensus(scored, d["positions"], top_n=25, min_traders=3, min_agreement=0.7, max_holder_leverage=7)
cons.head(20).style.format({"agreement": "{:.0%}", "net_notional": "${:,.0f}", "avg_leverage": "{:.1f}x"})
""")
code("""
top = cons.head(15).iloc[::-1]
fig, ax = plt.subplots(figsize=(11, 6))
ax.barh(top.coin, top.longs, color="#2e7d32", label="long")
ax.barh(top.coin, -top.shorts, color="#c62828", label="short")
for i, r in enumerate(top.itertuples()):
    if r.signal: ax.annotate(f"signal: {r.side}", (r.longs + 0.2, i), va="center", fontsize=8, weight="bold")
ax.axvline(0, color="black", lw=0.8)
ax.set_xlabel("number of top-25 traders (short ← → long)"); ax.set_title("Top-trader positioning")
ax.legend(); plt.tight_layout(); plt.show()
""")
md("## 5. Stocks, indices and macro only\n\nYour market focus: ranked traders with at least half their open notional in stock/index/commodity markets.")
code("""
ranked_named = scored[scored.passes]
ranked_named[ranked_named.stock_share_of_notional >= 0.5][cols].head(15)
""")
md("## 6. Liquid users\n\nWallets seen on Liquid's own leaderboard, and how they score.")
code("""
liq = scored[scored.is_liquid == 1]
print(f"{len(liq)} Liquid wallets tracked, {liq.passes.sum()} pass every filter")
liq[["name", "passes", "score", "return_30d", "return_90d", "sharpe_90d", "drawdown_at_copy", "effective_leverage", "fail_reasons"]].head(20)
""")
md("""
## 7. Paper trading (simulated $500)

The daily job turns strong signals into simulated trades: it enters only when 4+ top traders hold a market and 75%+ agree, at 3x, with up to 3 positions that don't move together. It runs every morning, and a quick checker re-reads the top traders' positions every 15 minutes,, a stop-loss at 5% of margin, and fees, slippage and funding included. No real orders are placed.
""")
code("""
try:
    PAPER = data.fetch_latest(pathlib.Path.cwd().parent / "data" / "paper.sqlite", asset="paper.sqlite.gz", max_age_hours=0.25)
except RuntimeError as e:
    print(e); PAPER = pathlib.Path.cwd().parent / "data" / "paper.sqlite"
p = paper.load_paper(str(PAPER))
eq = p["equity"]
if len(eq):
    fig, ax = plt.subplots()
    ax.plot(pd.to_datetime(eq.ts_ms, unit="ms"), eq.equity, marker="o")
    ax.axhline(paper.PaperRules().starting_equity, color="gray", lw=0.8, ls="--")
    ax.set_title("Paper account equity"); ax.set_ylabel("$")
    plt.tight_layout(); plt.show()
    print(f"Equity ${eq.equity.iloc[-1]:,.2f}, {eq.open_positions.iloc[-1]} open")
else:
    print("No paper runs yet: the daily job adds one each morning.")
""")
code("""
tr = p["trades"].copy()
for c in ("opened_ms", "closed_ms"):
    tr[c.replace("_ms", "")] = pd.to_datetime(tr[c], unit="ms")
tr[["coin", "side", "opened", "entry_px", "stop_px", "holders", "agreement", "closed", "exit_px", "exit_reason", "funding", "fees", "pnl"]]
""")
code("""
dec = p["decisions"]
dec[dec.ts_ms == dec.ts_ms.max()] if len(dec) else "no decisions yet"
""")
md("""
## Next

- Let the paper account run for a few weeks, then compare it with simply holding BTC, and tune the entry bar, stop and exit rules.
- Scores get more reliable as the daily job builds history.
""")
nb = {"cells": cells, "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
      "language_info": {"name": "python"}}, "nbformat": 4, "nbformat_minor": 5}
for i, c in enumerate(nb["cells"]):
    c["id"] = f"c{i:02d}"
    c["source"] = c["source"].splitlines(keepends=True)
json.dump(nb, open(sys.argv[1], "w"), indent=1)
