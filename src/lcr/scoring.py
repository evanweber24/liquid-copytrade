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
    exclude_high_frequency: bool = True     # bots / market makers: uncopyable after fees
    # Drawdown is judged at *your* leverage, not theirs: copying a trader running 8x at
    # 2.5x shrinks every move by 2.5/8. drawdown_at_copy = drawdown_90d * copy_leverage / their leverage.
    copy_leverage: float = 2.5
    max_copy_drawdown: float = 0.15         # max drawdown you'd feel copying them at copy_leverage
    max_drawdown_pct: float | None = None   # optional extra cap on their raw (whole-account) drawdown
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
    out["fills"] = q("SELECT address, time_ms, coin, dir, px, sz, closed_pnl, fee FROM fills")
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


def _interval_stats(t_ms: np.ndarray, pnl: np.ndarray, base: float) -> tuple[float, float]:
    """Sharpe-like ratio and win ratio from an irregularly sampled PnL curve.

    Each step's PnL change is scaled by sqrt(days) so short and long gaps are
    comparable (random-walk scaling), then annualized.
    """
    if len(pnl) < 4 or not base or base <= 0:
        return np.nan, np.nan
    dt = np.diff(t_ms) / DAY_MS
    dp = np.diff(pnl) / base
    keep = dt > 0
    dt, dp = dt[keep], dp[keep]
    if len(dt) < 3:
        return np.nan, np.nan
    vol = np.std(dp / np.sqrt(dt), ddof=1)
    drift = dp.sum() / dt.sum()
    sharpe = drift / vol * np.sqrt(365) if vol > 0 else np.nan
    wins = dt[dp > 0].sum() / dt[dp != 0].sum() if (dp != 0).any() else np.nan
    return sharpe, wins


def wallet_metrics(data: dict[str, pd.DataFrame], now_ms: int | None = None) -> pd.DataFrame:
    now_ms = now_ms or int(pd.Timestamp.now(tz="UTC").value // 1_000_000)
    curve = pnl_curve(data["curves"])
    eq_all = data["curves"][(data["curves"].kind == "account_value") & (data["curves"].period == "allTime")]
    rows = []
    for addr, g in curve.groupby("address"):
        g = g.sort_values("t_ms")
        t, v = g.t_ms.to_numpy(), g.value.to_numpy()

        def pnl_since(days):
            start = now_ms - days * DAY_MS
            return v[-1] - (np.interp(start, t, v) if start > t[0] else v[0])

        in90 = t >= now_ms - 90 * DAY_MS
        e = eq_all[(eq_all.address == addr) & (eq_all.t_ms >= now_ms - 90 * DAY_MS)].value
        base = float(e[e > 0].median()) if (e > 0).any() else np.nan  # typical account size
        w = v[in90]
        dd = float(np.max(np.maximum.accumulate(w) - w)) if len(w) else np.nan
        sharpe, wins = _interval_stats(t[in90], w, base)
        rows.append({
            "address": addr,
            "pnl_7d": pnl_since(7), "pnl_30d": pnl_since(30), "pnl_90d": pnl_since(90),
            "typical_account_value": base,
            "return_90d": pnl_since(90) / base if base and base > 0 else np.nan,
            "sharpe_90d": sharpe,
            "drawdown_90d": dd / base if base and base > 0 else np.nan,
            "win_time_ratio_90d": wins,
            "points_90d": int(in90.sum()),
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
    fail(m.track_record_days < rules.min_track_record_days, f"track<{rules.min_track_record_days}d")
    fail(m.fills_30d < rules.min_fills_30d, f"fills30d<{rules.min_fills_30d}")
    fail(m.account_value < rules.min_account_value, "small account")
    their_lev = m.effective_leverage.clip(lower=1).fillna(1)   # unknown or under 1x: assume 1x (no shrink)
    m["drawdown_at_copy"] = m.drawdown_90d * rules.copy_leverage / their_lev
    fail(m.drawdown_at_copy > rules.max_copy_drawdown,
         f"drawdown@{rules.copy_leverage:g}x>{rules.max_copy_drawdown:.0%}")
    if rules.max_drawdown_pct is not None:
        fail(m.drawdown_90d > rules.max_drawdown_pct, f"raw drawdown>{rules.max_drawdown_pct:.0%}")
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
              exclude_coins: tuple[str, ...] = EXCLUDED_COINS) -> pd.DataFrame:
    """What do the top-scoring traders currently hold? One row per market.

    `agreement` is the share of those traders on the majority side. A row is a
    `signal` when at least `min_traders` hold it and `agreement` >= `min_agreement`.
    """
    top = scored[scored.passes].head(top_n)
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
