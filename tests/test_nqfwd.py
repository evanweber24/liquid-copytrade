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
