import numpy as np
import pandas as pd
import pytest

from lcr import riskstats

DAY = riskstats.DAY_MS


def test_monte_carlo_is_deterministic_and_keeps_the_total_when_all_trades_equal():
    mc = riskstats.monte_carlo([10.0] * 5, 500.0, runs=200, seed=3)
    assert mc["final_return"]["p5"] == pytest.approx(0.10)
    assert mc["final_return"]["p95"] == pytest.approx(0.10)
    assert mc["max_drawdown"]["p95"] == 0.0
    assert mc["prob_loss"] == 0.0 and mc["risk_of_ruin"] == 0.0
    assert riskstats.monte_carlo([5, -3, 8], 100, seed=1) == riskstats.monte_carlo([5, -3, 8], 100, seed=1)


def test_monte_carlo_spreads_mixed_trades_and_counts_ruin():
    mc = riskstats.monte_carlo([60.0, -60.0], 100.0, runs=4000, seed=0)
    # two draws of +-60 from 100: +120, 0 (twice as likely), or -120
    assert mc["final_return"]["p5"] == pytest.approx(-1.2)
    assert mc["final_return"]["p95"] == pytest.approx(1.2)
    assert 0.2 < mc["prob_loss"] < 0.3
    assert 0.2 < mc["risk_of_ruin"] < 0.3            # only -60, -60 goes below zero
    assert riskstats.monte_carlo([], 500.0) is None
    with pytest.raises(ValueError):
        riskstats.monte_carlo([1.0, float("nan")], 500.0)


def test_sortino_and_var_from_a_curve():
    eq = [100, 110, 99, 108.9, 98.01]                     # +10%, -10%, +10%, -10%
    ts = [i * DAY for i in range(len(eq))]
    d = riskstats.daily_returns(ts, eq)
    assert list(np.round(d, 6)) == [0.1, -0.1, 0.1, -0.1]
    st = riskstats.curve_stats(ts, eq)
    assert st["sortino"] == pytest.approx(0.0)
    assert st["var_95"] == pytest.approx(0.1)
    assert st["cvar_95"] == pytest.approx(0.1)
    up = riskstats.curve_stats(ts, [100, 101, 102, 103, 104])
    assert np.isnan(up["sortino"]) and up["var_95"] == 0.0


def test_daily_returns_use_the_last_value_each_day():
    ts = [0, DAY // 2, DAY, DAY + 5]
    d = riskstats.daily_returns(ts, [100, 105, 120, 110])
    assert list(d.round(4)) == [round(110 / 105 - 1, 4)]
    assert "chance of loss" in riskstats.mc_line(riskstats.monte_carlo([1, -1], 10))


def test_mc_line_handles_missing_results_from_a_dataframe():
    assert riskstats.mc_line(float("nan")) == "no closed trades"
    assert riskstats.mc_line(None) == "no closed trades"
