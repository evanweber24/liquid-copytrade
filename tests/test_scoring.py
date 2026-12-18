import numpy as np
import pandas as pd

from lcr import scoring

DAY = 86_400_000
NOW = 1_800_000_000_000


def curves_for(addr, all_points, month_points, kind="pnl"):
    rows = [(addr, "allTime", kind, t, v) for t, v in all_points]
    rows += [(addr, "month", kind, t, v) for t, v in month_points]
    return rows


def test_pnl_curve_stitches_month_onto_all_time_baseline():
    # all-time: 0 -> 1000 over 100 days (sparse). month curve starts at 0 at day -30.
    all_pts = [(NOW - 100 * DAY, 0), (NOW - 50 * DAY, 500), (NOW - 10 * DAY, 900)]
    month_pts = [(NOW - 30 * DAY, 0), (NOW - 15 * DAY, 100), (NOW, 250)]
    df = pd.DataFrame(curves_for("0xa", all_pts, month_pts), columns=["address", "period", "kind", "t_ms", "value"])
    c = scoring.pnl_curve(df).sort_values("t_ms")
    # all-time value interpolated at day -30 is 700; month points shift onto it
    assert list(c.value) == [0, 500, 700, 800, 950]


def make_data(addr_specs):
    """addr -> (daily pnl increments, fills_30d, leverage, high_frequency)"""
    curves, wallets, accounts, fills, lb = [], [], [], [], []
    for addr, (incs, nfills, lev, hf) in addr_specs.items():
        days = len(incs)
        pnl = np.cumsum(incs)
        for i in range(days):
            t = NOW - (days - 1 - i) * DAY
            curves.append((addr, "allTime", "pnl", t, float(pnl[i])))
            curves.append((addr, "allTime", "account_value", t, 100_000.0))
        wallets.append((addr, None, 0, None, hf))
        accounts.append((addr, 100_000.0, 100_000.0 * lev))
        fills += [(addr, NOW - i * 3600_000, "BTC", "Open Long", 1.0, 1.0, 10.0, 0.1) for i in range(nfills)]
        lb.append((addr, "allTime", float(pnl[-1]), 100_000.0))
    return {
        "curves": pd.DataFrame(curves, columns=["address", "period", "kind", "t_ms", "value"]),
        "wallets": pd.DataFrame(wallets, columns=["address", "display_name", "is_liquid", "liquid_name", "high_frequency"]),
        "accounts": pd.DataFrame(accounts, columns=["address", "account_value", "total_ntl_pos"]),
        "positions": pd.DataFrame(columns=["address", "coin", "szi", "position_value", "leverage"]),
        "fills": pd.DataFrame(fills, columns=["address", "time_ms", "coin", "dir", "px", "sz", "closed_pnl", "fee"]),
        "leaderboard": pd.DataFrame(lb, columns=["address", "period", "pnl", "account_value"]),
    }


def test_score_prefers_steady_over_lucky_and_applies_filters():
    rng = np.random.default_rng(0)
    steady = rng.normal(300, 200, 120)                # consistent small gains
    lucky = np.r_[np.zeros(100), [40_000], np.zeros(19)] + rng.normal(-50, 2000, 120)
    data = make_data({
        "0xsteady": (steady, 50, 2.0, 0),
        "0xlucky": (lucky, 50, 2.0, 0),
        "0xlever": (steady, 50, 25.0, 0),   # same curve, too much leverage
        "0xbot": (steady, 50, 2.0, 1),      # flagged high frequency
        "0xidle": (steady, 2, 2.0, 0),      # too few trades
    })
    m = scoring.wallet_metrics(data, NOW)
    s = scoring.score(m).set_index("address")
    assert s.loc["0xsteady", "passes"]
    assert s.loc["0xsteady", "sharpe_90d"] > s.loc["0xlucky", "sharpe_90d"]
    assert "leverage>10x" in s.loc["0xlever", "fail_reasons"]
    assert "high frequency" in s.loc["0xbot", "fail_reasons"]
    assert "fills30d<10" in s.loc["0xidle", "fail_reasons"]
    assert s.loc["0xsteady", "track_record_days"] >= 119


def test_consensus_flags_agreement():
    scored = pd.DataFrame({"address": ["a", "b", "c", "d"], "passes": [True] * 4, "score": [90, 80, 70, 60]})
    pos = pd.DataFrame({
        "address": ["a", "b", "c", "d", "a"],
        "coin": ["xyz:SP500", "xyz:SP500", "xyz:SP500", "xyz:SP500", "BTC"],
        "szi": [1, 2, 3, -1, -1],
        "position_value": [100, 200, 300, 50, 1000],
        "leverage": [2, 3, 2, 5, 3],
    })
    c = scoring.consensus(scored, pos, top_n=4).set_index("coin")
    assert c.loc["xyz:SP500", "signal"] and c.loc["xyz:SP500", "side"] == "long"
    assert c.loc["xyz:SP500", "agreement"] == 0.75
    assert not c.loc["BTC", "signal"]


def test_consensus_excludes_anthropic_perp():
    scored = pd.DataFrame({"address": ["a", "b", "c"], "passes": [True] * 3, "score": [3, 2, 1]})
    pos = pd.DataFrame({"address": ["a", "b", "c"], "coin": ["xyz:ANT"] * 3, "szi": [1, 1, 1],
                        "position_value": [1, 1, 1], "leverage": [1, 1, 1]})
    assert scoring.consensus(scored, pos).empty


def test_drawdown_is_judged_at_copy_leverage():
    base = dict(pnl_7d=1, pnl_30d=1, pnl_90d=1, pnl_all_time=1, track_record_days=100, fills_30d=50,
                account_value=1e6, typical_account_value=1e6, high_frequency=0, sharpe_90d=1, return_90d=1,
                win_time_ratio_90d=0.6)
    m = pd.DataFrame([
        {**base, "address": "hi_lev", "drawdown_90d": 0.40, "effective_leverage": 8.0},  # 0.40*2.5/8 = 12.5%
        {**base, "address": "lo_lev", "drawdown_90d": 0.20, "effective_leverage": 2.0},  # 0.20*2.5/2 = 25%
    ])
    s = scoring.score(m).set_index("address")
    assert s.loc["hi_lev", "passes"] and abs(s.loc["hi_lev", "drawdown_at_copy"] - 0.125) < 1e-9
    assert "drawdown@2.5x>15%" in s.loc["lo_lev", "fail_reasons"]


def test_deposits_dont_count_as_returns():
    # Both wallets make the same $ PnL (+$100/day). "whale" starts at $1M; "depositor" starts at
    # $50k but deposits $500k halfway. Time-weighted return must not reward the deposit.
    days = 120
    t = [NOW - (days - 1 - i) * DAY for i in range(days)]
    pnl = [100.0 * i for i in range(days)]
    rows = []
    for i in range(days):
        rows.append(("whale", "allTime", "pnl", t[i], pnl[i]))
        rows.append(("whale", "allTime", "account_value", t[i], 1_000_000 + pnl[i]))
        rows.append(("dep", "allTime", "pnl", t[i], pnl[i]))
        rows.append(("dep", "allTime", "account_value", t[i], 50_000 + pnl[i] + (500_000 if i >= 60 else 0)))
    curves = pd.DataFrame(rows, columns=["address", "period", "kind", "t_ms", "value"])
    data = make_data({})
    data["curves"] = curves
    data["wallets"] = pd.DataFrame({"address": ["whale", "dep"], "display_name": None, "is_liquid": 0,
                                    "liquid_name": None, "high_frequency": 0})
    data["leaderboard"] = pd.DataFrame({"address": ["whale", "dep"], "period": "allTime",
                                        "pnl": [pnl[-1]] * 2, "account_value": [1e6, 5.5e5]})
    m = scoring.wallet_metrics(data, NOW).set_index("address")
    # whale: ~$9k on $1M = under 1%, fails the 10% minimum
    assert m.loc["whale", "return_90d"] < 0.01
    s = scoring.score(m.reset_index()).set_index("address")
    assert "return90d<10%" in s.loc["whale", "fail_reasons"]
    # depositor: the $500k deposit shows up as a flow, not as return
    assert m.loc["dep", "return_90d"] < 0.2
    assert abs(m.loc["dep", "net_flows_30d"]) < 1  # deposit was 60 days ago, outside the 30d window


def test_vault_writer_creates_linked_notes_and_keeps_history(tmp_path):
    import sqlite3
    from lcr import db as dbm
    from lcr.collect import Config, run
    from tests.test_pipeline import FakeClient, NOW as PNOW  # reuse the fake Hyperliquid client
    from lcr.vault import write_vault

    cfg = Config(db_path=str(tmp_path / "t.sqlite"), liquid_wallets_csv=str(tmp_path / "none.csv"), extra_wallets_file="")
    run(cfg, FakeClient(), now_ms=PNOW)
    loose = scoring.ScoreRules(require_positive=(), min_track_record_days=0, min_fills_30d=0,
                               min_return_90d=-1, max_copy_drawdown=10, exclude_high_frequency=False,
                               min_account_value=0, max_effective_leverage=1e9)
    vault = tmp_path / "vault"
    r1 = write_vault(cfg.db_path, str(vault), loose, today="2026-01-01")
    r2 = write_vault(cfg.db_path, str(vault), loose, today="2026-01-02")
    assert r1["ranked"] >= 1
    assert (vault / "Data" / "Daily" / "Data 2026-01-02.md").exists()
    index = (vault / "Data" / "Data Index.md").read_text(encoding="utf-8")
    assert "[[Data 2026-01-02]]" in index
    trader = next((vault / "Data" / "Traders").glob("*.md")).read_text(encoding="utf-8")
    assert "| 2026-01-01 |" in trader and "| 2026-01-02 |" in trader   # history accumulates


def test_top_trade_share_splits_round_trips_and_flips():
    import pandas as pd
    from lcr import scoring
    day = scoring.DAY_MS
    now = 100 * day
    f = pd.DataFrame([
        # BTC: open, close (+50), reopen, close (+10)
        ("a", now - 10 * day, "BTC", "Open Long", 0.0, 0.0),
        ("a", now - 9 * day, "BTC", "Close Long", 1.0, 50.0),
        ("a", now - 8 * day, "BTC", "Open Long", 0.0, 0.0),
        ("a", now - 7 * day, "BTC", "Close Long", 1.0, 10.0),
        # ETH: long flips to short (+20), then short closes (+20)
        ("a", now - 6 * day, "ETH", "Open Long", 0.0, 0.0),
        ("a", now - 5 * day, "ETH", "Long > Short", 1.0, 20.0),
        ("a", now - 4 * day, "ETH", "Close Short", -1.0, 20.0),
        ("a", now - 3 * day, "@107", "Buy", 0.0, 999.0),   # spot, ignored
    ], columns=["address", "time_ms", "coin", "dir", "start_position", "closed_pnl"])
    share = scoring.top_trade_share(f, pd.Series({"a": 100.0}), now)
    assert abs(share["a"] - 0.5) < 1e-9
