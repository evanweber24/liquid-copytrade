import sqlite3

import pandas as pd

from lcr import lowfee


class NoFunding:
    def funding_history(self, *a, **k):
        return []


def pos(rows):
    return pd.DataFrame(rows, columns=["address", "coin", "szi", "position_value", "leverage"])


def watch():
    return pd.DataFrame({"address": ["a", "b"], "score": [99.0, 99.0], "typical": [10_000.0, 1_000.0],
                         "ret90": [0.3, 0.3], "dd90": [0.05, 0.05], "sharpe": [3.0, 3.0]})


def test_targets_scale_by_usual_size_and_skip_oversized():
    r = lowfee.LowFeeRules()
    # a holds BTC long at its usual size (1x); b is at 5x its usual size -> skipped
    t = lowfee.targets(watch(), pos([("a", "BTC", 1.0, 10_000, 5), ("b", "ETH", -50.0, 5_000, 5)]), r)
    assert list(t.index) == ["BTC"] and abs(t["BTC"] - 0.5) < 1e-9   # half the weight, 1x of it


def test_cycle_rebalances_only_when_given_positions_and_charges_fees():
    conn = sqlite3.connect(":memory:")
    lowfee.connect(conn)
    t0 = 10 * lowfee.H
    lowfee.save_watch(conn, watch().rename(columns={"ret90": "ret", "dd90": "dd"}), t0)
    marks = {"BTC": 100.0}
    assert lowfee.due(conn, t0)
    out = lowfee.cycle(conn, NoFunding(), marks, t0, positions=pos([("a", "BTC", 1.0, 10_000, 5)]))
    assert out["trades"] == 1 and out["positions"] == 1
    h = lowfee.holdings(conn).set_index("coin")
    eq = out["equity"]
    assert eq < 500 and abs(h.loc["BTC", "size"] * 100 - 0.5 * eq) < 0.5
    assert not lowfee.due(conn, t0 + lowfee.H)
    # price up 10%: marked every call, no trade without positions
    out = lowfee.cycle(conn, NoFunding(), {"BTC": 110.0}, t0 + lowfee.H)
    assert out["trades"] == 0 and out["equity"] > eq
    assert lowfee.due(conn, t0 + 4 * lowfee.H)
    # trader closes -> we close
    out = lowfee.cycle(conn, NoFunding(), {"BTC": 110.0}, t0 + 4 * lowfee.H, positions=pos([]))
    assert out["positions"] == 0 and lowfee.load(conn)["trades"].cost.sum() > 0
