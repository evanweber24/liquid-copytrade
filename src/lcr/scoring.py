"""Step 2: score tracked wallets on consistency, not just PnL.

Everything here reads the SQLite file written by `lcr.collect` and returns
pandas DataFrames, so it can be used from the notebook or a script.

The idea (from the project plan): a trader worth following has made money
over *several* windows, without deep drawdowns or extreme leverage, over a
real track record, at a pace we can copy after fees.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

import numpy as np
import pandas as pd

DAY_MS = 86_400_000


@dataclass
class ScoreRules:
    # Hard filters (must pass all to be ranked)
    require_positive: tuple[str, ...] = ("pnl_7d", "pnl_30d", "pnl_90d", "pnl_all_time")
    max_effective_leverage: float = 10.0    # total notional / account value right now
    min_track_record_days: int = 60
    min_fills_30d: int = 10                 # too few trades = not enough evidence
    min_account_value: float = 10_000
    min_account_value_liquid: float = 1_000  # Liquid users run smaller accounts; still screens out dust
    min_return_90d: float = 0.10            # time-weighted, so big accounts can't pass on a tiny % gain
    exclude_high_frequency: bool = True     # bots / market makers: uncopyable after fees
    # Drawdown is judged at *your* leverage, not theirs: copying a trader running 8x at
    # 2.5x shrinks every move by 2.5/8. drawdown_at_copy = drawdown_90d * copy_leverage / their leverage.
    copy_leverage: float = 2.5
    max_copy_drawdown: float = 0.15         # max drawdown you'd feel copying them at copy_leverage
    max_drawdown_pct: float | None = None   # optional extra cap on their raw (whole-account) drawdown
    max_top_trade_share: float | None = None  # e.g. 0.40: drop traders whose biggest closed trade is >40% of 90d profit (hurt in backtest, off for now)
    # Composite weights (applied to percentile ranks among wallets that pass)
    weights: tuple[tuple[str, float], ...] = (
        ("sharpe_90d", 0.35),
        ("return_90d", 0.20),
        ("neg_drawdown_at_copy", 0.20),
        ("win_time_ratio_90d", 0.15),
        ("neg_effective_leverage", 0.10),
    )


def load(db_path: str) -> dict[str, pd.DataFrame]:
    con = sqlite3.connect(db_path)
    q = lambda sql: pd.read_sql(sql, con)
    out = {
        "wallets": q("SELECT * FROM wallets"),
        "runs": q("SELECT * FROM runs ORDER BY run_id"),
        "curves": q("""SELECT address, period, kind, t_ms, value FROM portfolio_history
                       WHERE period IN ('allTime', 'month', 'week')"""),
        "leaderboard": q("""SELECT * FROM leaderboard_snapshots
                            WHERE snapshot_date = (SELECT MAX(snapshot_date) FROM leaderboard_snapshots)"""),
    }
    last_run = int(out["runs"]["run_id"].max()) if len(out["runs"]) else -1
    out["positions"] = q(f"SELECT * FROM position_snapshots WHERE run_id = {last_run}")
    out["accounts"] = q(f"SELECT * FROM account_snapshots WHERE run_id = {last_run}")
    out["fills"] = q("SELECT address, time_ms, coin, dir, px, sz, start_position, closed_pnl, fee FROM fills")
    con.close()
    return out


def pnl_curve(curves: pd.DataFrame) -> pd.DataFrame:
    """One cumulative-PnL curve per wallet, as dense as the data allows.

    Hyperliquid samples the all-time curve only every ~10 days, but the month
    curve every ~1.5 days and the week curve every few hours. The shorter curves
    start from 0 at their own window start, so we shift each onto the all-time
    baseline at the point where it begins, and use it from there on.
    """
    out = []
    for addr, g in curves[curves.kind == "pnl"].groupby("address"):
        series = g[g.period == "allTime"][["t_ms", "value"]].sort_values("t_ms")
        for period in ("month", "week"):
            short = g[g.period == period][["t_ms", "value"]].sort_values("t_ms")
            if short.empty or series.empty:
                continue
            t0 = short.t_ms.iloc[0]
            base_at_t0 = np.interp(t0, series.t_ms, series.value)
            short = short.assign(value=short.value - short.value.iloc[0] + base_at_t0)
            series = pd.concat([series[series.t_ms < t0], short])
        out.append(series.assign(address=addr))
    if not out:
        return pd.DataFrame(columns=["address", "t_ms", "value"])
    return pd.concat(out, ignore_index=True)[["address", "t_ms", "value"]]


def equity_curve(curves: pd.DataFrame) -> pd.DataFrame:
    """Account value over time. Unlike PnL, account value is absolute in every window,
    so the all-time, month and week samples can simply be merged."""
    e = curves[(curves.kind == "account_value") & curves.period.isin(["allTime", "month", "week"])]
    return (e.sort_values("t_ms").drop_duplicates(["address", "t_ms"], keep="last")[["address", "t_ms", "value"]])


MIN_EQUITY = 1_000  # ignore intervals where the account was nearly empty (returns blow up)


def interval_returns(t_ms: np.ndarray, pnl: np.ndarray, eq_t: np.ndarray, eq_v: np.ndarray):
    """Return per sampling interval = PnL made in the interval / account value at its start.

    This is a time-weighted return: deposits and withdrawals change the account
    value but not the PnL, so adding money can't make a trader look better.
    A trader who makes $50k on a $5M account shows +1%, not "+$50k".
    """
    dt = np.diff(t_ms) / DAY_MS
    dp = np.diff(pnl)
    eq0 = np.interp(t_ms[:-1], eq_t, eq_v) if len(eq_t) else np.full(len(dp), np.nan)
    keep = (dt > 0) & (eq0 >= MIN_EQUITY)
    return dt[keep], dp[keep] / eq0[keep]


def _return_stats(dt: np.ndarray, r: np.ndarray) -> dict:
    """Compounded return, drawdown, Sharpe-like ratio and time-winning from interval returns.

    Each interval's return is scaled by sqrt(days) so short and long gaps are
    comparable (random-walk scaling), then annualized.
    """
    out = dict(twr=np.nan, drawdown=np.nan, sharpe=np.nan, wins=np.nan)
    if len(r) < 3:
        return out
    index = np.cumprod(1 + np.clip(r, -0.99, None))
    peak = np.maximum.accumulate(np.r_[1.0, index])[1:]
    out["twr"] = index[-1] - 1
    out["drawdown"] = float(np.max(1 - index / peak))
    vol = np.std(r / np.sqrt(dt), ddof=1)
    out["sharpe"] = (r.sum() / dt.sum()) / vol * np.sqrt(365) if vol > 0 else np.nan
    out["wins"] = dt[r > 0].sum() / dt[r != 0].sum() if (r != 0).any() else np.nan
    return out


def trade_pnls(fills: pd.DataFrame) -> pd.DataFrame:
    """Closed PnL per round-trip trade (open to flat, or to a flip), one row per fill-window piece.

    A trade starts at a fill whose start_position is 0, or right after a fill that flipped
    the position from long to short (or back). Spot fills are ignored."""
    f = fills[~(fills.coin.str.startswith("@") | fills.coin.str.contains("/"))]
    f = f.sort_values(["address", "coin", "time_ms"], kind="stable")
    flip = f.dir.fillna("").str.contains(">")
    grp = (f.address != f.address.shift()) | (f.coin != f.coin.shift())
    new = grp | (f.start_position.fillna(0) == 0) | flip.shift(fill_value=False)
    return f.assign(trade=new.cumsum())


def top_trade_share(fills: pd.DataFrame, pnl_90d: pd.Series, now_ms: int, days: int = 90) -> pd.Series:
    """Biggest single trade's closed PnL in the window, as a share of the account's 90-day profit.

    Only closed PnL counts (an open trade's paper gain isn't included), and only the fills
    we hold, so this can understate concentration for wallets with patchy fill history."""
    if fills.empty or "start_position" not in fills:
        return pd.Series(dtype=float)
    t = trade_pnls(fills[fills.time_ms <= now_ms])
    t = t[t.time_ms >= now_ms - days * DAY_MS]
    best = t.groupby(["address", "trade"]).closed_pnl.sum().groupby(level=0).max().clip(lower=0)
    denom = pnl_90d.where(pnl_90d > 0)
    return (best.reindex(denom.index).fillna(0) / denom).rename("top_trade_share")


def wallet_metrics(data: dict[str, pd.DataFrame], now_ms: int | None = None) -> pd.DataFrame:
    now_ms = now_ms or int(pd.Timestamp.now(tz="UTC").value // 1_000_000)
    curve = pnl_curve(data["curves"])
    equity = equity_curve(data["curves"])
    eq_by = {a: (g.t_ms.to_numpy(), g.value.to_numpy()) for a, g in equity.groupby("address")}
    rows = []
    for addr, g in curve.groupby("address"):
        g = g.sort_values("t_ms")
        t, v = g.t_ms.to_numpy(), g.value.to_numpy()
        et, ev = eq_by.get(addr, (np.array([]), np.array([])))

        def window(days):
            start = now_ms - days * DAY_MS
            keep = t >= start
            # include the value at the window start so the first interval is counted
            if start > t[0] and keep.any():
                tt = np.r_[start, t[keep]]
                vv = np.r_[np.interp(start, t, v), v[keep]]
            else:
                tt, vv = t, v
            return tt, vv

        def pnl_since(days):
            tt, vv = window(days)
            return vv[-1] - vv[0]

        t90, v90 = window(90)
        st = _return_stats(*interval_returns(t90, v90, et, ev))
        e90 = ev[et >= now_ms - 90 * DAY_MS] if len(et) else ev
        base = float(np.median(e90[e90 > 0])) if (e90 > 0).any() else np.nan
        rows.append({
            "address": addr,
            "pnl_7d": pnl_since(7), "pnl_30d": pnl_since(30), "pnl_90d": pnl_since(90),
            "typical_account_value": base,
            "return_7d": _return_stats(*interval_returns(*window(7), et, ev))["twr"] if len(window(7)[0]) >= 4 else np.nan,
            "return_30d": _return_stats(*interval_returns(*window(30), et, ev))["twr"],
            "return_90d": st["twr"],
            "sharpe_90d": st["sharpe"],
            "drawdown_90d": st["drawdown"],
            "win_time_ratio_90d": st["wins"],
            # money moved in (+) or out (-) over 30 days = change in account value minus PnL
            "net_flows_30d": ((np.interp(now_ms, et, ev) - np.interp(now_ms - 30 * DAY_MS, et, ev)) - pnl_since(30))
                             if len(et) else np.nan,
            "points_90d": int(len(t90)),
            "curve_pnl_all_time": v[-1],               # fallback when the wallet isn't on the leaderboard
            "curve_account_value": ev[-1] if len(ev) else np.nan,
            "track_record_days": (t[-1] - t[0]) / DAY_MS,
        })
    m = pd.DataFrame(rows)
    if m.empty:
        return m

    # All-time PnL and account value from the latest leaderboard snapshot
    lb = data["leaderboard"]
    at = lb[lb.period == "allTime"][["address", "pnl", "account_value"]].rename(
        columns={"pnl": "pnl_all_time", "account_value": "account_value"})
    m = m.merge(at, on="address", how="left")
    # Wallets outside the leaderboard's active pool (e.g. small Liquid accounts) have no snapshot row:
    # fall back to their own all-time PnL curve and latest account value.
    m["pnl_all_time"] = m.pnl_all_time.fillna(m.curve_pnl_all_time)
    m["account_value"] = m.account_value.fillna(m.curve_account_value)
    m = m.drop(columns=["curve_pnl_all_time", "curve_account_value"])

    # Current leverage from the latest run: total notional across DEXs / total account value
    acc = data["accounts"].groupby("address")[["account_value", "total_ntl_pos"]].sum()
    lev = (acc.total_ntl_pos / acc.account_value.where(acc.account_value > 0)).rename("effective_leverage")
    m = m.merge(lev, left_on="address", right_index=True, how="left")
    pos = data["positions"]
    if len(pos):
        p = pos.assign(notional=pos.position_value.abs(), stock=pos.coin.str.contains(":"))
        mix = p.groupby("address").apply(
            lambda d: pd.Series({
                "open_positions": len(d),
                "max_position_leverage": d.leverage.max(),
                "stock_share_of_notional": d.loc[d.stock, "notional"].sum() / d.notional.sum() if d.notional.sum() else 0,
            }), include_groups=False)
        m = m.merge(mix, left_on="address", right_index=True, how="left")

    # Trading activity from fills (last 30 days)
    f = data["fills"]
    f30 = f[f.time_ms >= now_ms - 30 * DAY_MS]
    act = f30.groupby("address").agg(fills_30d=("time_ms", "size"), fees_30d=("fee", "sum"),
                                      closed_pnl_30d=("closed_pnl", "sum"))
    m = m.merge(act, left_on="address", right_index=True, how="left")
    m[["fills_30d", "fees_30d", "closed_pnl_30d"]] = m[["fills_30d", "fees_30d", "closed_pnl_30d"]].fillna(0)
    m["fee_drag_30d"] = m.fees_30d / m.closed_pnl_30d.abs().where(m.closed_pnl_30d.abs() > 0)
    m["top_trade_share"] = m.address.map(top_trade_share(f, m.set_index("address").pnl_90d, now_ms))

    w = data["wallets"][["address", "display_name", "is_liquid", "liquid_name", "high_frequency"]]
    return m.merge(w, on="address", how="left")


def score(metrics: pd.DataFrame, rules: ScoreRules = ScoreRules()) -> pd.DataFrame:
    """Add `fail_reasons`, `passes` and a 0-100 `score` (percentile composite among passers)."""
    m = metrics.copy()
    reasons = pd.Series([[] for _ in range(len(m))], index=m.index)

    def fail(mask, why):
        for i in m.index[mask.fillna(True)]:
            reasons[i].append(why)

    for col in rules.require_positive:
        fail(~(m[col] > 0), f"{col}<=0")
    fail(m.effective_leverage > rules.max_effective_leverage, f"leverage>{rules.max_effective_leverage:g}x")
    fail(m.return_90d.isna(), "too little PnL history")
    fail(m.return_90d < rules.min_return_90d, f"return90d<{rules.min_return_90d:.0%}")
    fail(m.track_record_days < rules.min_track_record_days, f"track<{rules.min_track_record_days}d")
    fail(m.fills_30d < rules.min_fills_30d, f"fills30d<{rules.min_fills_30d}")
    is_liquid = m["is_liquid"].fillna(0).astype(bool) if "is_liquid" in m else False
    min_acct = np.where(is_liquid, rules.min_account_value_liquid, rules.min_account_value)
    fail((m.account_value < min_acct) | (m.typical_account_value < min_acct), "small account")
    their_lev = m.effective_leverage.clip(lower=1).fillna(1)   # unknown or under 1x: assume 1x (no shrink)
    m["drawdown_at_copy"] = m.drawdown_90d * rules.copy_leverage / their_lev
    fail(m.drawdown_at_copy > rules.max_copy_drawdown,
         f"drawdown@{rules.copy_leverage:g}x>{rules.max_copy_drawdown:.0%}")
    if rules.max_drawdown_pct is not None:
        fail(m.drawdown_90d > rules.max_drawdown_pct, f"raw drawdown>{rules.max_drawdown_pct:.0%}")
    if rules.max_top_trade_share is not None and "top_trade_share" in m:
        fail(m.top_trade_share > rules.max_top_trade_share,
             f"one trade>{rules.max_top_trade_share:.0%} of profit")
    if rules.exclude_high_frequency:
        fail(m.high_frequency == 1, "high frequency")

    m["fail_reasons"] = reasons.map(lambda r: ", ".join(r))
    m["passes"] = reasons.map(len) == 0
    m["neg_drawdown_at_copy"] = -m.drawdown_at_copy
    m["neg_effective_leverage"] = -m.effective_leverage.fillna(0)

    passers = m[m.passes]
    composite = pd.Series(0.0, index=passers.index)
    for col, wt in rules.weights:
        composite += wt * passers[col].rank(pct=True).fillna(0)
    m["score"] = (composite * 100).round(1)
    m = m.drop(columns=["neg_drawdown_at_copy", "neg_effective_leverage"])
    return m.sort_values(["passes", "score"], ascending=[False, False]).reset_index(drop=True)


# Markets never to act on. The Anthropic pre-IPO perp is excluded by the project's
# own rule: Claude (made by Anthropic) helped build this, so it's a conflict of interest.
EXCLUDED_COINS = ("xyz:ANT", "ANTHROPIC")


def consensus(scored: pd.DataFrame, positions: pd.DataFrame, top_n: int = 25,
              min_traders: int = 3, min_agreement: float = 0.7,
              max_holder_leverage: float | None = 7.0,
              exclude_coins: tuple[str, ...] = EXCLUDED_COINS) -> pd.DataFrame:
    """What do the top-scoring traders currently hold? One row per market.

    `agreement` is the share of those traders on the majority side. A row is a
    `signal` when at least `min_traders` hold it and `agreement` >= `min_agreement`.
    Only traders whose whole-account leverage is at most `max_holder_leverage` count,
    so a few max-leverage gamblers can't make a signal on their own.
    """
    top = scored[scored.passes].head(top_n)
    if max_holder_leverage is not None and "effective_leverage" in top:
        top = top[top.effective_leverage.fillna(0) <= max_holder_leverage]
    p = positions[positions.address.isin(top.address) & (positions.szi != 0)
                  & ~positions.coin.isin(exclude_coins)].copy()
    if p.empty:
        return pd.DataFrame(columns=["coin", "traders", "longs", "shorts", "side", "agreement",
                                     "net_notional", "avg_leverage", "signal"])
    p["side"] = np.where(p.szi > 0, "long", "short")
    p["signed_notional"] = np.sign(p.szi) * p.position_value.abs()
    g = p.groupby("coin").agg(traders=("address", "nunique"),
                              longs=("side", lambda s: (s == "long").sum()),
                              shorts=("side", lambda s: (s == "short").sum()),
                              net_notional=("signed_notional", "sum"),
                              avg_leverage=("leverage", "mean")).reset_index()
    g["side"] = np.where(g.longs >= g.shorts, "long", "short")
    g["agreement"] = g[["longs", "shorts"]].max(axis=1) / g.traders
    g["signal"] = (g.traders >= min_traders) & (g.agreement >= min_agreement)
    return g.sort_values(["signal", "traders", "agreement"], ascending=False).reset_index(drop=True)
