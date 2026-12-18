"""Extra risk numbers for backtests: Monte Carlo trade shuffle, Sortino, and daily VaR.

A single backtest gives one equity path, and that path depends on the order the trades
happened to arrive in. The Monte Carlo check redraws the closed trades at random (with
replacement) thousands of times and replays each draw from the starting capital. The spread
of outcomes shows how much of a result came from a lucky order: the range of final equity
and of max drawdown, the chance of ending below the start, and the chance of touching zero.

The bootstrap idea and its reported fields are adapted from LSE Terminal's
`lse_terminal/backtest/research.py` (https://github.com/londonstrategicedge/lse-terminal),
MIT License, Copyright (c) 2026 London Strategic Edge. This version uses numpy and is
vectorised; the seed is fixed so the same trades always give the same numbers, and a strategy
change can be told apart from a reshuffle.

Caveats: trades are treated as independent and replayed one after another in dollars, so
overlapping positions and compounding position sizes are ignored. With fewer than about
20 trades the ranges are wide and should be read as rough.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

DAY_MS = 86_400_000


def _pct(values: np.ndarray) -> dict:
    q = np.percentile(values, [5, 25, 50, 75, 95])
    return {"p5": float(q[0]), "p25": float(q[1]), "p50": float(q[2]), "p75": float(q[3]),
            "p95": float(q[4]), "mean": float(values.mean())}


def monte_carlo(trade_pnls, capital: float, runs: int = 5000, seed: int = 7) -> dict | None:
    """Bootstrap closed-trade PnLs ($) from `capital`. Returns None when there are no trades."""
    pnls = np.asarray(list(trade_pnls), dtype=float)
    if pnls.size == 0:
        return None
    if not np.all(np.isfinite(pnls)):
        # A NaN PnL means a trade closed on bad data; resampling it would poison every path.
        raise ValueError("trade PnLs contain non-finite values; cannot resample")
    if runs < 1:
        raise ValueError("runs must be >= 1")
    rng = np.random.default_rng(seed)
    draws = pnls[rng.integers(0, pnls.size, size=(runs, pnls.size))]
    paths = capital + np.cumsum(draws, axis=1)
    paths = np.hstack([np.full((runs, 1), float(capital)), paths])
    peak = np.maximum.accumulate(paths, axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        dd = np.where(peak > 0, (peak - paths) / peak, 0.0)
    final = paths[:, -1]
    return {
        "runs": int(runs),
        "seed": int(seed),
        "trades": int(pnls.size),
        "final_return": _pct(final / capital - 1),
        "max_drawdown": _pct(dd.max(axis=1)),
        "prob_loss": float((final < capital).mean()),
        "risk_of_ruin": float((paths <= 0).any(axis=1).mean()),   # touched zero at any point
    }


def daily_returns(ts_ms, equity) -> pd.Series:
    """Day-over-day returns from an equity curve sampled at millisecond timestamps."""
    s = pd.Series(np.asarray(equity, dtype=float), index=np.asarray(ts_ms, dtype="int64") // DAY_MS)
    return s.groupby(level=0).last().pct_change().dropna()


def sortino(daily: pd.Series, periods: int = 365) -> float:
    """Annualised mean return over downside deviation (target 0). NaN with no losing days."""
    d = np.asarray(daily, dtype=float)
    if d.size < 2:
        return float("nan")
    downside = np.sqrt(np.mean(np.minimum(d, 0.0) ** 2))
    return float(d.mean() / downside * np.sqrt(periods)) if downside > 0 else float("nan")


def var_cvar(daily: pd.Series, level: float = 0.95) -> tuple[float, float]:
    """Historical one-day VaR and CVaR at `level`, as positive loss fractions of equity."""
    d = np.asarray(daily, dtype=float)
    if d.size == 0:
        return float("nan"), float("nan")
    cut = np.quantile(d, 1 - level)
    tail = d[d <= cut]
    return float(max(-cut, 0.0)), float(max(-tail.mean(), 0.0))


def curve_stats(ts_ms, equity) -> dict:
    """Sortino plus 95% one-day VaR and CVaR for an equity curve."""
    d = daily_returns(ts_ms, equity)
    v, cv = var_cvar(d)
    return {"sortino": sortino(d), "var_95": v, "cvar_95": cv}


def mc_line(mc: dict | None) -> str:
    """One readable line for reports."""
    if not isinstance(mc, dict):          # None, or NaN once it has passed through a DataFrame
        return "no closed trades"
    fr, dd = mc["final_return"], mc["max_drawdown"]
    return (f"{mc['trades']} trades, {mc['runs']} shuffles: return {fr['p5']:+.1%} to {fr['p95']:+.1%} "
            f"(median {fr['p50']:+.1%}), max drawdown median {dd['p50']:.1%} / worst 5% {dd['p95']:.1%}, "
            f"chance of loss {mc['prob_loss']:.0%}, risk of ruin {mc['risk_of_ruin']:.1%}")
