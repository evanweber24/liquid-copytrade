import pandas as pd

from lcr import nqfwd
from tests.test_orochi import synth


def test_grid_and_signals_run():
    g = nqfwd.build_grid(synth(days=30))
    assert len(g.days) >= 18
    F = nqfwd.band_feats(g)
    for d in range(len(g.days)):
        for t in nqfwd.day_signals(g, F, d):
            assert t["dir"] in (1, -1)
            assert t["xm"] - t["em"] <= nqfwd.HOLD
            assert t["reason"] in ("stop", "target", "time")
            assert t["S"] > 0


def _with_gaps(df, gaps):
    """Add a constant to all bars from each given UTC time on (a jump at a session start)."""
    df = df.copy()
    for ts, x in gaps:
        m = df.index >= pd.Timestamp(ts, tz="UTC")
        df.loc[m, ["open", "high", "low", "close"]] += x
    return df


def test_roll_detector_skips_weekend_gap():
    # Sep 2026 case: a -400 weekend gap (Sun 13 Sep open) and a +290 roll (Mon 14 Sep evening)
    df = synth(days=30, start="2026-08-24")
    df = _with_gaps(df, [("2026-09-13 22:00", -400.0), ("2026-09-14 22:00", 290.0)])
    g = nqfwd.build_grid(df)
    assert g.rolls == [20260915]


def test_day_layer_stops_after_loss():
    tr = [{"pts": -30.0, "worst_pts": -30.0, "S": 30.0, "em": 1, "xm": 2, "dir": 1, "reason": "stop"},
          {"pts": 10.0, "worst_pts": -1.0, "S": 30.0, "em": 3, "xm": 4, "dir": 1, "reason": "time"}]
    pnl, worst, taken = nqfwd.apply_day(tr, small=False)
    assert len(taken) == 1                       # -$600 - costs <= -$500: no second trade
    assert pnl == worst < -600
    pnl, _, taken = nqfwd.apply_day(tr, small=True)
    assert len(taken) == 2 and taken[0]["inst"] == "MNQ" and taken[0]["qty"] == 5


def test_account_pass_and_payout():
    a = nqfwd.Account()
    for i in range(3):
        ev = a.step(20260101 + i, 1100.0, -50.0)
    assert a.stage == "funded" and a.passes == 1 and "PASSED" in ev
    assert a.fees == nqfwd.FEE_MONTH + nqfwd.FEE_ACT
    evs = [a.step(20260201 + i, 700.0, -10.0) for i in range(5)]
    assert a.npay == 1 and "PAYOUT" in evs[-1]
    assert abs(a.paid - 0.9 * min(0.5 * 3500.0, 5000.0)) < 1e-9


def test_account_fail_restarts():
    a = nqfwd.Account()
    a.step(20260101, 0.0, -2100.0)
    assert a.attempt == 2 and a.stage == "combine" and a.bal == nqfwd.START
    assert a.small() is False


def test_step_down_near_floor():
    a = nqfwd.Account()
    a.step(20260101, -1200.0, -1200.0)
    assert a.small() is True                      # cushion $800 < $1,000


def test_combo_one_position_at_a_time():
    g = nqfwd.build_grid(synth(days=30))
    F, LF = nqfwd.band_feats(g), nqfwd.level_feats(g)
    n = 0
    for d in range(len(g.days)):
        tr = nqfwd.combo_signals(g, F, LF, d)
        for a, b in zip(tr, tr[1:]):
            assert b["em"] >= a["xm"]
        for t in tr:
            assert t["src"] in ("core", "pdhl")
            if t["src"] == "pdhl":
                n += 1
                assert t["xm"] - t["em"] <= nqfwd.PD_HOLD and t["S"] > 0
    assert n > 0


def test_vxn_pct_prior_day_and_stale():
    import numpy as np
    idx = pd.bdate_range("2025-01-01", periods=300)
    v = pd.Series(np.arange(300, dtype=float), index=idx)          # rising: latest close is the max
    days = np.array([int(d.strftime("%Y%m%d")) for d in idx[-3:]])
    p = nqfwd.vxn_pct(v, days)
    assert p[0] == 100.0 and p[1] == 100.0                        # uses the prior date, which exists
    p = nqfwd.vxn_pct(v[:-2], days)                                # file stops 2 days early
    assert p[1] == 100.0 and np.isnan(p[2])     # the last day: its prior session is not in the file yet
    assert np.isnan(nqfwd.vxn_pct(None, days)).all()


def test_vxn_rule_switch():
    import numpy as np
    g = nqfwd.build_grid(synth(days=30))
    F = nqfwd.band_feats(g)
    n_loose = n_core = 0
    for d in range(len(g.days)):
        a, ra = nqfwd.vxn_signals(g, F, d, 80.0)
        b, rb = nqfwd.vxn_signals(g, F, d, 20.0)
        c, rc = nqfwd.vxn_signals(g, F, d, np.nan)
        assert (ra, rb, rc) == ("loose", "normal", "normal (no VXN)")
        assert b == c == nqfwd.day_signals(g, F, d)
        assert a == nqfwd.day_signals(g, F, d, 1.25, nqfwd.CHECKS15)
        assert nqfwd.vxn_signals(g, F, d, 50.0)[1] == "loose"      # at the median counts
        n_loose += len(a); n_core += len(b)
    assert n_loose > 0


def _tenam_grid():
    """20 flat sessions around 21,000 with a 100-pt 10-11 AM range; the last one runs the setup."""
    import numpy as np
    n = 20
    a = np.full((n, nqfwd.NCOL), 21_000.0)
    O, H, L, C = a.copy(), a + 0.5, a - 0.5, a.copy()
    H[:-1, 980], L[:-1, 985] = 21_050.0, 20_950.0                  # A = 100
    d = n - 1
    # 10:00-10:01 up 20 with no trade 2 pts below, 10:02-10:03 close below, 10:05 back to the open, then down
    H[d, 960:962], C[d, 960:962] = 21_020.0, 21_010.0
    O[d, 961:963] = 21_010.0
    H[d, 962] = 21_010.0
    C[d, 962:965], O[d, 963:965], L[d, 962:965], H[d, 963:965] = 20_992.0, 20_992.0, 20_990.0, 20_994.0
    O[d, 965], C[d, 965], H[d, 965], L[d, 965] = 20_992.0, 20_995.0, 21_001.0, 20_991.0
    O[d, 966:], C[d, 966:], H[d, 966:], L[d, 966:] = 20_995.0, 20_995.0, 20_996.0, 20_994.0
    return nqfwd.Grid(np.arange(20260101, 20260101 + n), O, H, L, C, np.ones_like(a), np.ones_like(a, bool), []), d


def test_tenam_short_after_push_up():
    g, d = _tenam_grid()
    F, TF = nqfwd.band_feats(g), nqfwd.tenam_feats(g)
    t, = nqfwd.tenam_signals(g, F, TF, d)
    assert (t["dir"], t["em"], t["xm"], t["reason"]) == (-1, 965, nqfwd.C1130, "time")
    assert abs(t["S"] - 12.0) < 1e-9 and t["pts"] == 5.0 and t["worst_pts"] == -1.0
    g.L[d, 1000] = 20_900.0                                       # far enough for any 3-5R target
    t, = nqfwd.tenam_signals(g, F, TF, d)
    assert t["reason"] == "target" and t["xm"] == 1000 and 36.0 - 1e-9 <= t["pts"] <= 60.0 + 1e-9
    g.H[d, 990] = 21_012.0                                        # stop first, 1 tick worse
    t, = nqfwd.tenam_signals(g, F, TF, d)
    assert t["reason"] == "stop" and t["xm"] == 990 and abs(t["pts"] + 12.25) < 1e-9


def test_tenam_no_trade_cases():
    g, d = _tenam_grid()
    TF = nqfwd.tenam_feats(g)
    F = nqfwd.band_feats(g)
    F["up"][d] = 20_000.0                                         # core's 10:00 signal is long: no short
    assert nqfwd.tenam_signals(g, F, TF, d) == []
    F = nqfwd.band_feats(g)
    g.L[d, 960] = 20_997.0                                        # traded 2+ pts below the open first
    assert nqfwd.tenam_signals(g, F, TF, d) == []
    assert nqfwd.tenam_signals(g, F, TF, 5) == []                 # not enough lookback


def test_tenam_runs_through_process():
    g, d = _tenam_grid()
    tr, days = nqfwd.process(g, nqfwd.Account(), int(g.days[d]) - 1, setup="tenam")
    assert len(days) == 1 and len(tr) == 1 and tr[0]["dir"] == "short" and tr[0]["entry_et"] == "10:05"
    assert set(tr[0]) == set(nqfwd.TRADE_COLS)


def _core_long_grid():
    """20 sessions with a 20-pt drift by the close; on the last one 9:59 breaks out long at 21,100."""
    import numpy as np
    n, o = 20, nqfwd.O930
    a = np.full((n, nqfwd.NCOL), 21_000.0)
    C = a.copy()
    C[:, o:nqfwd.C1600] = 21_010.0
    d = n - 1
    C[d, o + 29:] = 21_100.0
    O = a.copy()
    O[d, o + 30:] = 21_100.0
    H, L = np.maximum(O, C) + 0.5, np.minimum(O, C) - 0.5
    return nqfwd.Grid(np.arange(20261201, 20261201 + n), O, H, L, C, np.ones_like(a), np.ones_like(a, bool), []), d


def test_long_hold_exits():
    g, d = _core_long_grid()
    F = nqfwd.band_feats(g)
    core, t = nqfwd.day_signals(g, F, d)[0], nqfwd.long_signals(g, F, d)[0]
    assert (t["em"], t["dir"], t["S"]) == (core["em"], core["dir"], core["S"]) and t["em"] == 960
    assert (core["xm"], core["reason"]) == (990, "time")
    assert (t["xm"], t["reason"]) == (nqfwd.C1600, "time")         # held to 16:00
    g.H[d, 1200] = 21_100.0 + 3 * t["S"] + 1
    t = nqfwd.long_signals(g, F, d)[0]
    assert (t["xm"], t["reason"]) == (1200, "target") and abs(t["pts"] - 3 * t["S"]) < 1e-6
    g.L[d, 1100] = 21_100.0 - t["S"] - 1
    t = nqfwd.long_signals(g, F, d)[0]
    assert (t["xm"], t["reason"]) == (1100, "stop") and abs(t["pts"] + t["S"]) < 1e-6


def test_long_hold_fed_pause():
    g, d = _core_long_grid()
    o = nqfwd.O930
    for a in (g.O, g.H, g.L, g.C):                                 # break out only from 13:59 on
        a[d, o + 29:o + 269] = 21_010.0
    F = nqfwd.band_feats(g)
    assert nqfwd.long_signals(g, F, d)[0]["em"] == o + 270         # 14:00 on a normal day
    g.days[d] = 20270127
    assert nqfwd.long_signals(g, F, d)[0]["em"] == o + 330         # 14:00 and 14:30 skipped


def test_long_hold_runs_through_process():
    g, d = _core_long_grid()
    tr, days = nqfwd.process(g, nqfwd.Account(), int(g.days[d]) - 1, setup="long")
    assert len(days) == 1 and tr[0]["entry_et"] == "10:00" and tr[0]["exit_et"] == "16:00"
    assert set(tr[0]) == set(nqfwd.TRADE_COLS)


def test_half_arrived_session_waits():
    # The feed has stopped at 15:20 ET on the newest day: 350 bars, enough for the grid,
    # but the exits after 15:20 would be made up. It must not be logged yet.
    df = synth(days=30)
    g = nqfwd.build_grid(df)
    day, prev = int(g.days[-1]), int(g.days[-2])
    later = pd.Timestamp(str(day), tz=nqfwd.ET) + pd.Timedelta(days=1, hours=17)
    assert nqfwd.last_complete(g, later) == day
    et = df.index.tz_convert(nqfwd.ET)
    cut = pd.Timestamp(str(day), tz=nqfwd.ET) + pd.Timedelta(hours=15, minutes=20)
    part = nqfwd.build_grid(df[et < cut])
    assert int(part.days[-1]) == day                       # the grid itself accepts it
    assert nqfwd.last_complete(part, later) == prev
    # same day, before the close: never, even with bars
    assert nqfwd.last_complete(g, cut) == prev
