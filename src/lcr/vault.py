"""Write the day's results into the Obsidian vault.

Run:  python -m lcr.vault --db data/hl.sqlite --vault vault

Everything goes under `vault/Data/` so generated notes never touch hand-written ones:

    Data/Data Index.md          hub note: links to the latest day, traders and markets
    Data/Daily/Data YYYY-MM-DD.md   who passed, signals, who's new or dropped out
    Data/Traders/<name>.md      one per ranked trader (or one in a signal); history grows daily
    Data/Markets/<coin>.md      one per signal market; history grows daily
    Data/Paper Trading.md       the simulated $500 account: open trades, closed trades, today's decisions

Notes link to each other with [[wikilinks]], so Obsidian's graph shows
day -> traders -> markets.
"""

from __future__ import annotations

import argparse
import math
import re
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from . import paper, scoring

HISTORY_MARK = "<!-- history: one row per day, newest last -->"


# ---------- small helpers ----------------------------------------------------
def _safe(name: str) -> str:
    """A filename that works on Windows and in wikilinks."""
    name = re.sub(r'[\\/:*?"<>|#^\[\]]', "-", name).strip(" .")
    return name or "unnamed"


def trader_title(r) -> str:
    for n in (r.get("liquid_name"), r.get("display_name")):
        if isinstance(n, str) and n.strip():
            return _safe(f"{n.strip()} ({r['address'][:6]})")
    return _safe(f"{r['address'][:6]}…{r['address'][-4:]}")


def market_title(coin: str) -> str:
    return _safe(coin)


def day_title(date: str) -> str:
    # "Data 2026-12-17", not "2026-12-17", so it can't clash with a hand-written daily note
    return f"Data {date}"


def _pct(x, digits=0):
    return "–" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{x:.{digits}%}"


def _usd(x):
    return "–" if x is None or (isinstance(x, float) and math.isnan(x)) else f"${x:,.0f}"


def _num(x, fmt="{:.1f}"):
    return "–" if x is None or (isinstance(x, float) and math.isnan(x)) else fmt.format(x)


def _merge_history(path: Path, header: str, row: str, date: str) -> str:
    """Keep earlier history rows from an existing note, replace today's row, append if new."""
    rows = []
    if path.exists():
        text = path.read_text(encoding="utf-8")
        if HISTORY_MARK in text:
            for line in text.split(HISTORY_MARK, 1)[1].splitlines():
                if line.startswith("| 20"):  # data rows start with a date
                    rows.append(line)
    rows = [r for r in rows if not r.startswith(f"| {date} ")] + [row]
    sep = "|" + "---|" * (header.count("|") - 1)
    return "\n".join([HISTORY_MARK, header, sep, *rows[-365:]])


def _frontmatter(d: dict) -> str:
    lines = ["---"]
    for k, v in d.items():
        if isinstance(v, list):
            lines.append(f"{k}: [{', '.join(str(x) for x in v)}]")
        else:
            lines.append(f"{k}: {v}")
    lines.append("---")
    return "\n".join(lines)


# ---------- main -------------------------------------------------------------
def write_vault(db_path: str, vault_dir: str, rules: scoring.ScoreRules | None = None,
                today: str | None = None, top_n: int = 25, paper_db: str | None = None) -> dict:
    rules = rules or scoring.ScoreRules()
    data = scoring.load(db_path)
    scored = scoring.score(scoring.wallet_metrics(data), rules)
    cons = scoring.consensus(scored, data["positions"], top_n=top_n)
    today = today or datetime.now(timezone.utc).strftime("%Y-%m-%d")

    root = Path(vault_dir) / "Data"
    for sub in ("Daily", "Traders", "Markets"):
        (root / sub).mkdir(parents=True, exist_ok=True)

    ranked = scored[scored.passes].copy()
    signals = cons[cons["signal"].astype(bool)] if len(cons) else cons
    # traders in a signal: top-N passers who hold a signal market
    pos = data["positions"]
    top_addrs = list(ranked.head(top_n).address)
    in_signal = set(pos[pos.address.isin(top_addrs) & pos.coin.isin(signals.coin) & (pos.szi != 0)].address)
    note_addrs = list(ranked.address) + [a for a in in_signal if a not in set(ranked.address)]
    by_addr = scored.set_index("address")
    market_notes = set(signals.coin)          # only signal markets get notes (keeps the graph readable)

    def mlink(coin):
        return f"[[{market_title(coin)}]]" if coin in market_notes else coin
    titles = {a: trader_title({**by_addr.loc[a].to_dict(), "address": a}) for a in note_addrs}

    # -- trader notes
    for rank, a in enumerate(note_addrs, 1):
        r = by_addr.loc[a]
        p = pos[(pos.address == a) & (pos.szi != 0)].copy()
        p["notional"] = p.position_value.abs()
        p = p.sort_values("notional", ascending=False)
        pos_lines = [f"| {mlink(x.coin)} | {'long' if x.szi > 0 else 'short'} | {_usd(x.notional)} | "
                     f"{_num(x.leverage, '{:.0f}x')} |" for x in p.head(15).itertuples()]
        path = root / "Traders" / f"{titles[a]}.md"
        hist = _merge_history(
            path, "| date | score | 7d | 30d | 90d | drawdown @2.5x | leverage | open positions |",
            f"| {today} | {_num(r.score, '{:.0f}')} | {_pct(r.return_7d, 1)} | {_pct(r.return_30d, 1)} | "
            f"{_pct(r.return_90d)} | {_pct(r.drawdown_at_copy)} | {_num(r.effective_leverage, '{:.1f}x')} | {len(p)} |",
            today)
        tags = ["trader"] + (["liquid"] if r.is_liquid == 1 else []) + (["ranked"] if r.passes else ["signal-holder"])
        body = [
            _frontmatter({"address": a, "score": _num(r.score, "{:.0f}"), "updated": today, "tags": tags}),
            f"# {titles[a]}",
            "",
            f"`{a}` · [Hyperliquid explorer](https://app.hyperliquid.xyz/explorer/address/{a})"
            + (" · on Liquid's leaderboard" if r.is_liquid == 1 else ""),
            "",
            f"**{'Passes all filters, rank ' + str(rank) if r.passes else 'Not ranked: ' + r.fail_reasons}** "
            f"(updated [[{day_title(today)}]])",
            "",
            "| | |", "|---|---|",
            f"| Score | {_num(r.score, '{:.0f}')} / 100 |",
            f"| Return 7d / 30d / 90d | {_pct(r.return_7d, 1)} / {_pct(r.return_30d, 1)} / {_pct(r.return_90d)} |",
            f"| PnL 90d / all time | {_usd(r.pnl_90d)} / {_usd(r.pnl_all_time)} |",
            f"| Sharpe-like (90d) | {_num(r.sharpe_90d)} |",
            f"| Drawdown 90d (theirs / at your {rules.copy_leverage:g}x) | {_pct(r.drawdown_90d)} / {_pct(r.drawdown_at_copy)} |",
            f"| Leverage now | {_num(r.effective_leverage, '{:.1f}x')} |",
            f"| Trades (30d) | {_num(r.fills_30d, '{:.0f}')} |",
            f"| Typical account | {_usd(r.typical_account_value)} |",
            f"| Money in/out (30d) | {_usd(r.net_flows_30d)} |",
            "",
            "## Open positions",
            "| market | side | size | leverage |", "|---|---|---|---|",
            *(pos_lines or ["| – | | | |"]),
            "",
            "## History",
            hist,
            "",
        ]
        path.write_text("\n".join(body), encoding="utf-8")

    # -- market notes (every market a top-N trader holds)
    held = pos[pos.address.isin(top_addrs) & (pos.szi != 0)]
    for row in signals.itertuples():
        holders = held[held.coin == row.coin]
        lines = [f"| [[{titles.get(h.address, trader_title({**by_addr.loc[h.address].to_dict(), 'address': h.address}))}]] | "
                 f"{'long' if h.szi > 0 else 'short'} | {_usd(abs(h.position_value))} | {_num(h.leverage, '{:.0f}x')} |"
                 for h in holders.itertuples()]
        path = root / "Markets" / f"{market_title(row.coin)}.md"
        hist = _merge_history(path, "| date | traders | long | short | agreement | signal |",
                              f"| {today} | {row.traders} | {row.longs} | {row.shorts} | {_pct(row.agreement)} | "
                              f"{'**' + row.side + '**' if row.signal else '–'} |", today)
        kind = "stock/index/commodity" if ":" in row.coin else "crypto"
        body = [
            _frontmatter({"coin": row.coin, "updated": today, "tags": ["market", kind.split("/")[0]]}),
            f"# {row.coin}",
            "",
            f"{kind.capitalize()} perp. Today ([[{day_title(today)}]]): **{row.traders}** of the top {top_n} hold it, "
            f"{row.longs} long / {row.shorts} short ({_pct(row.agreement)} agree)."
            + (f" **Signal: {row.side}.**" if row.signal else ""),
            "",
            "## Who holds it (top traders)",
            "| trader | side | size | leverage |", "|---|---|---|---|",
            *lines,
            "",
            "## History",
            hist,
            "",
        ]
        path.write_text("\n".join(body), encoding="utf-8")

    # -- daily note
    prev = sorted(p for p in (root / "Daily").glob("Data 20*.md") if p.stem < day_title(today))
    prev_passers = set()
    if prev:
        m = re.search(r"^passers: \[(.*)\]$", prev[-1].read_text(encoding="utf-8"), re.M)
        prev_passers = {x.strip() for x in m.group(1).split(",") if x.strip()} if m else set()
    now_passers = list(ranked.address)
    new = [a for a in now_passers if a not in prev_passers]
    dropped = [a for a in prev_passers if a not in set(now_passers)]
    run = data["runs"].iloc[-1] if len(data["runs"]) else None

    def tlink(a):
        return f"[[{titles[a]}]]" if a in titles else f"`{a[:6]}…{a[-4:]}`"

    rank_lines = [f"| {i} | {tlink(x.address)} | {_num(x.score, '{:.0f}')} | {_pct(x.return_90d)} | "
                  f"{_pct(x.drawdown_at_copy)} | {_num(x.effective_leverage, '{:.1f}x')} |"
                  for i, x in enumerate(ranked.head(top_n).itertuples(), 1)]
    sig_lines = [f"| [[{market_title(x.coin)}]] | **{x.side}** | {x.traders} | {_pct(x.agreement)} |"
                 for x in signals.itertuples()]
    reasons = scored.loc[~scored.passes, "fail_reasons"].str.split(", ").explode().value_counts().head(6)
    body = [
        _frontmatter({"date": today, "tags": ["daily-data"], "passers": now_passers}),
        f"# {day_title(today)}",
        "",
        f"Back to [[Data Index]] · previous: {('[[' + prev[-1].stem + ']]') if prev else '–'}",
        "",
        (f"Tracked **{int(run.tracked)}** wallets out of {int(run.pool_size):,} active on Hyperliquid "
         f"({int(run.leaderboard_rows):,} on the leaderboard). " if run is not None else "")
        + f"**{len(ranked)}** pass every filter.",
        "",
        "## Ranked traders",
        "| # | trader | score | 90d return | drawdown @2.5x | leverage |", "|---|---|---|---|---|---|",
        *(rank_lines or ["| – | nobody passes today | | | | |"]),
        "",
        "## Signals",
        f"At least 3 of the top {top_n} (counting only those at 7x account leverage or less) hold it, "
        "and at least 70% agree on direction.",
        "",
        "| market | side | traders | agreement |", "|---|---|---|---|",
        *(sig_lines or ["| – | no signals today | | |"]),
        "",
        "## Changes since last time",
        f"- New: {', '.join(tlink(a) for a in new) or 'none'}",
        f"- Dropped out: {', '.join('`' + a[:6] + '…' + a[-4:] + '`' for a in dropped) or 'none'}",
        "",
        "## Why others were filtered out",
        *[f"- {k}: {v}" for k, v in reasons.items()],
        "",
    ]
    (root / "Daily" / f"{day_title(today)}.md").write_text("\n".join(body), encoding="utf-8")

    # -- hub note
    trader_files = sorted((root / "Traders").glob("*.md"))
    market_files = sorted((root / "Markets").glob("*.md"))
    # markets that stopped being signals keep their note (and history) but are listed separately
    active = {market_title(c) for c in market_notes}
    hub = [
        _frontmatter({"tags": ["data-index"], "updated": today}),
        "# Data Index",
        "",
        "Written automatically every morning by the daily data job. Don't edit files in `Data/` by hand: "
        "they get rewritten. Put your own notes elsewhere and link to these.",
        "",
        f"**Latest:** [[{day_title(today)}]] · [[Paper Trading]]",
        "",
        "## Ranked today",
        *([f"- {tlink(a)}" for a in now_passers[:top_n]] or ["- none"]),
        "",
        "## Signals today",
        *([f"- [[{market_title(c)}]] ({s})" for c, s in zip(signals.coin, signals.side)] or ["- none"]),
        "",
        f"## All trader notes ({len(trader_files)})",
        *[f"- [[{p.stem}]]" for p in trader_files],
        "",
        f"## Market notes ({len(market_files)})",
        *[f"- [[{p.stem}]]" + ("" if p.stem in active else " (not a signal today)") for p in market_files],
        "",
    ]
    (root / "Data Index.md").write_text("\n".join(hub), encoding="utf-8")
    write_paper_note(paper_db or str(Path(db_path).with_name("paper.sqlite")), root, today)
    return {"date": today, "ranked": len(ranked), "signals": len(signals), "trader_notes": len(note_addrs),
            "market_notes": len(market_notes)}


def write_paper_note(paper_db: str, root: Path, today: str | None = None) -> None:
    today = today or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    root.mkdir(parents=True, exist_ok=True)
    p = paper.load_paper(paper_db)
    rules = paper.PaperRules()
    tr, eq, dec = p["trades"], p["equity"], p["decisions"]
    fmt_t = lambda ms: datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%Y-%m-%d")
    equity_now = float(eq.equity.iloc[-1]) if len(eq) else rules.starting_equity
    open_t, closed_t = tr[tr.closed_ms.isna()], tr[tr.closed_ms.notna()]
    wins = int((closed_t.pnl > 0).sum())
    # The last full (daily) decision set: the latest run that logged a skip or hold, plus
    # any opens/closes after it (the 15-minute checker logs only those).
    full = dec[dec.action.isin(["skip", "hold"])]
    since = full.ts_ms.max() if len(full) else (dec.ts_ms.max() if len(dec) else 0)
    last = dec[dec.ts_ms >= since]
    fmt_dt = lambda ms: datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%m-%d %H:%M")
    mlink = lambda c: f"[[{market_title(c)}]]" if (root / "Markets" / f"{market_title(c)}.md").exists() else c
    body = [
        _frontmatter({"tags": ["paper-trading"], "updated": today}),
        "# Paper Trading",
        "",
        "Simulated only. No real orders are placed. Written by the daily job after the data pull.",
        "",
        f"**Equity:** {_usd(equity_now)} (started at {_usd(rules.starting_equity)}, "
        f"{equity_now / rules.starting_equity - 1:+.1%}) · **Closed trades:** {len(closed_t)}"
        + (f", {wins} won" if len(closed_t) else ""),
        "",
        "## Rules",
        f"- Enter only when {rules.min_holders_entry}+ top traders hold it and {rules.min_agreement_entry:.0%}+ "
        f"agree. Otherwise no trade.",
        f"- {rules.leverage:g}x leverage, equity split across up to {rules.max_positions} positions, "
        f"none moving together (daily-return correlation under {rules.max_correlation}).",
        f"- Stop-loss at {rules.stop_loss_margin_pct:.0%} of margin "
        f"({rules.stop_loss_margin_pct / rules.leverage:.2%} of price). Exit when holders drop below "
        f"{rules.min_holders_hold} or agreement below {rules.min_agreement_hold:.0%}.",
        f"- Fees {rules.taker_fee:.3%} a side, {rules.slippage:.2%} slippage, hourly funding.",
        "",
        "## Open positions",
        "| market | side | opened | entry | stop | size | funding |", "|---|---|---|---|---|---|---|",
        *([f"| {mlink(t.coin)} | {t.side} | {fmt_t(t.opened_ms)} | {t.entry_px:.6g} | {t.stop_px:.6g} | "
           f"{_usd(t.size * t.entry_px)} | {t.funding:+.2f} |" for t in open_t.itertuples()]
          or ["| – | none | | | | | |"]),
        "",
        "## Latest decisions",
        "Every signal from the morning run, plus any trade the 15-minute checker made since (UTC times).",
        "",
        "| time | market | side | holders | action | why |", "|---|---|---|---|---|---|",
        *([f"| {fmt_dt(d.ts_ms)} | {mlink(d.coin)} | {d.side or ''} | "
           f"{'' if pd.isna(d.holders) else int(d.holders)} | {d.action} | {d.reason} |"
           for d in last.itertuples()] or ["| – | | | | no signals yet | |"]),
        "",
        "## Closed trades",
        "| market | side | opened | closed | entry | exit | PnL | reason |", "|---|---|---|---|---|---|---|---|",
        *([f"| {mlink(t.coin)} | {t.side} | {fmt_t(t.opened_ms)} | {fmt_t(t.closed_ms)} | {t.entry_px:.6g} | "
           f"{t.exit_px:.6g} | {t.pnl:+.2f} | {t.exit_reason} |" for t in closed_t[::-1].itertuples()]
          or ["| – | none yet | | | | | | |"]),
        "",
    ]
    body += _mirror_section(paper_db, mlink)
    body += _copier_section(paper_db, mlink)
    body += _lowfee_section(paper_db, mlink)
    body += _tracking_section(paper_db)
    (root / "Paper Trading.md").write_text("\n".join(body), encoding="utf-8")


def _mirror_section(paper_db: str, mlink) -> list[str]:
    import sqlite3
    from . import mirror
    conn = sqlite3.connect(paper_db)
    m = mirror.load(conn)
    conn.close()
    r = mirror.MirrorRules()
    eq = float(m["equity"].equity.iloc[-1]) if len(m["equity"]) else r.starting_equity
    last = m["equity"].iloc[-1] if len(m["equity"]) else None
    tr = m["trades"]
    recent = tr[tr.ts_ms == tr.ts_ms.max()] if len(tr) else tr
    when = lambda ms: datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%Y-%m-%d %H:%M")
    return [
        "## Account 2: mirror the top traders",
        "Holds a blend of what the top 25 traders hold (score-weighted, skipping anyone above 7x), at half "
        "their exposure and never more than 3x in total. Rebalanced once a day; a market is only traded when it's "
        "more than 15% of equity off target. Picked by the overnight backtest research: it was the only approach "
        "that made money in both halves of the 158-day test.",
        "",
        f"**Equity:** {_usd(eq)} ({eq / r.starting_equity - 1:+.1%}) · **Exposure:** "
        + (f"{last.gross:.2f}x gross, {last.net:+.2f}x net" if last is not None else "none yet"),
        "",
        "| market | side | size | share of equity |", "|---|---|---|---|",
        *([f"| {mlink(h.coin)} | {'long' if h.size > 0 else 'short'} | {_usd(abs(h.size) * h.last_px)} | "
           f"{h.size * h.last_px / eq:+.0%} |" for h in m["holdings"].itertuples()] or ["| – | flat | | |"]),
        "",
        f"Last rebalance: {when(recent.ts_ms.iloc[0]) + ' UTC' if len(recent) else 'not yet'}"
        + (f", {len(recent)} trades, ${recent.cost.sum():.2f} in fees and slippage" if len(recent) else ""),
        "",
    ]


def _tracking_section(paper_db: str) -> list[str]:
    import sqlite3
    conn = sqlite3.connect(paper_db)
    try:
        t = pd.read_sql("SELECT * FROM tracking ORDER BY ts_ms", conn)
    except Exception:
        t = pd.DataFrame()
    conn.close()
    if t.empty:
        return []
    comp = lambda col: float(np.prod(1 + t[col].dropna())) - 1 if t[col].notna().any() else None
    pct = lambda x: "–" if x is None or pd.isna(x) else f"{x:+.1%}"
    tr = comp("traders_ret")
    rows = [("Traders we follow (avg, time-weighted)", tr, None)]
    for col, label in (("consensus_ret", "Account 1: consensus"), ("mirror_ret", "Account 2: mirror"),
                       ("copier_ret", "Account 3: copy new trades"), ("lowfee_ret", "Account 4: low-fee copy")):
        if col not in t:
            continue
        v = comp(col)
        rows.append((label, v, None if v is None or tr is None else v - tr))
    when = datetime.fromtimestamp(t.from_ms.iloc[0] / 1000, tz=timezone.utc).strftime("%Y-%m-%d")
    return ["## How closely we follow them",
            f"Since {when}, measured at each daily run. The traders' number is what they made on their own "
            "accounts; ours are at our own prices, after costs, at our smaller size, so a gap is expected. "
            "A gap that keeps growing means the copying itself is losing money.",
            "", "| | return | gap vs traders |", "|---|---|---|",
            *[f"| {label} | {pct(v)} | {pct(g)} |" for label, v, g in rows], ""]


def _copier_section(paper_db: str, mlink) -> list[str]:
    import sqlite3
    from . import copier
    conn = sqlite3.connect(paper_db)
    m = copier.load(conn)
    conn.close()
    r = copier.CopyRules()
    eq = float(m["equity"].equity.iloc[-1]) if len(m["equity"]) else r.starting_equity
    last = m["equity"].iloc[-1] if len(m["equity"]) else None
    when = lambda ms: datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%m-%d %H:%M")
    ev = m["events"].tail(12).iloc[::-1]
    lines = [
        "## Account 3: copy new trades within a minute",
        "Never adopts positions a trader already held. Each of the top 25 traders gets 1/25 of our equity; when one "
        "opens, adds, cuts or closes a position, we do the same share within about a minute, at our own (later) price. "
        "Total exposure capped at 3x. Charged Hyperliquid's 0.045% fee plus order-book cost since 12-18 20:20 UTC "
        "(Liquid-style 0.095% before), to compare fast copying with Account 4 at the same cost.",
        "",
        f"**Equity:** {_usd(eq)} ({eq / r.starting_equity - 1:+.1%}) · **Exposure:** "
        + (f"{last.gross:.2f}x gross, {last.net:+.2f}x net · watching {int(last.traders)} traders"
           if last is not None else "none yet"),
        "",
        "| market | side | size | share of equity |", "|---|---|---|---|",
        *([f"| {mlink(h.coin)} | {'long' if h.size > 0 else 'short'} | {_usd(abs(h.size) * h.last_px)} | "
           f"{h.size * h.last_px / eq:+.0%} |" for h in m["holdings"].itertuples()] or ["| – | flat | | |"]),
        "",
        "Latest copied moves (UTC):",
        "",
        "| time | trader | market | what they did | our size after |", "|---|---|---|---|---|",
        *([f"| {when(e.ts_ms)} | {e.address[:6]}… | {mlink(e.coin)} | {e.kind} | "
           f"{_usd(abs(e.our_after or 0) * (e.px or 0))} |" for e in ev.itertuples()] or ["| – | none yet | | | |"]),
        "",
    ]
    return lines


def _lowfee_section(paper_db: str, mlink) -> list[str]:
    import sqlite3
    from . import lowfee
    conn = sqlite3.connect(paper_db)
    m = lowfee.load(conn)
    conn.close()
    r = lowfee.LowFeeRules()
    eq = float(m["equity"].equity.iloc[-1]) if len(m["equity"]) else r.starting_equity
    last = m["equity"].iloc[-1] if len(m["equity"]) else None
    when = lambda ms: datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%m-%d %H:%M")
    tr = m["trades"]
    lastreb = tr[tr.ts_ms == tr.ts_ms.max()] if len(tr) else tr
    return [
        "## Account 4: low-fee copy of the stricter picks",
        f"Top {r.top_n} traders with 90-day return {r.min_return:.0%}+ and drawdown {r.max_drawdown:.0%} or less, "
        "ranked by Sharpe. Each trader is scaled by their own usual position size (30-day median), not their "
        "account value. Adjusts every 4 hours, only markets more than 3% off target. Charged Hyperliquid's "
        "0.045% fee plus each market's order-book cost. Total exposure capped at 3x.",
        "",
        f"**Equity:** {_usd(eq)} ({eq / r.starting_equity - 1:+.1%}) · **Exposure:** "
        + (f"{last.gross:.2f}x gross, {last.net:+.2f}x net · {len(m['watch'])} traders"
           if last is not None else "none yet")
        + f" · **Costs paid:** {'$' + format(tr.cost.sum() if len(tr) else 0, '.2f')}",
        "",
        "| market | side | size | share of equity |", "|---|---|---|---|",
        *([f"| {mlink(h.coin)} | {'long' if h.size > 0 else 'short'} | {_usd(abs(h.size) * h.last_px)} | "
           f"{h.size * h.last_px / eq:+.0%} |" for h in m["holdings"].itertuples()] or ["| – | flat | | |"]),
        "",
        f"Last adjustment: {when(int(lastreb.ts_ms.iloc[0])) + ' UTC' if len(lastreb) else 'not yet'}"
        + (f", {len(lastreb)} trades, ${lastreb.cost.sum():.2f} in costs" if len(lastreb) else ""),
        "",
    ]


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="data/hl.sqlite")
    ap.add_argument("--vault", default="vault")
    ap.add_argument("--paper-db", default="data/paper.sqlite")
    ap.add_argument("--paper-only", action="store_true", help="only rewrite Data/Paper Trading.md")
    args = ap.parse_args(argv)
    if args.paper_only:
        write_paper_note(args.paper_db, Path(args.vault) / "Data")
    else:
        print(write_vault(args.db, args.vault, paper_db=args.paper_db))


if __name__ == "__main__":
    main()
