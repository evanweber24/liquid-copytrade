import sqlite3

import pandas as pd

from lcr import copier


class NoFunding:
    def funding_history(self, *a, **k):
        return []


def pos(rows):
    return pd.DataFrame(rows, columns=["address", "coin", "szi", "position_value", "leverage"])


def test_copier_ignores_old_positions_and_follows_new_trades():
    conn = copier.connect(sqlite3.connect(":memory:"))
    c, r = NoFunding(), copier.CopyRules(top_n=2)
    acct = pd.Series({"a": 10_000.0})
    marks = {"BTC": 100.0, "ETH": 10.0}
    # first sight: they already hold BTC -> we copy nothing
    copier.cycle(conn, c, marks, 1, ["a"], pos([("a", "BTC", 10.0, 1000, 1)]), acct, rules=r)
    assert copier.holdings(conn).empty
    # they open ETH short worth $5,000 (0.5x their account) -> we short 0.5x of our $250 slice = $125
    copier.cycle(conn, c, marks, 2, ["a"], pos([("a", "BTC", 10.0, 1000, 1), ("a", "ETH", -500.0, 5000, 1)]), acct, rules=r)
    h = copier.holdings(conn).set_index("coin")
    assert list(h.index) == ["ETH"] and abs(h.loc["ETH", "size"] * 10 + 125) < 1e-6
    # they cut ETH in half -> we cut in half; they add to old BTC -> we copy only the added part
    out = copier.cycle(conn, c, marks, 3, ["a"], pos([("a", "BTC", 20.0, 2000, 1), ("a", "ETH", -250.0, 2500, 1)]), acct, rules=r)
    h = copier.holdings(conn).set_index("coin")
    assert abs(h.loc["ETH", "size"] + 6.25) < 1e-6
    eq = out["equity"]
    assert abs(h.loc["BTC", "size"] * 100 - 10 * (eq / 2 / 10_000) * 100) < 0.5
    # they leave the watchlist -> we close everything we copied from them
    copier.cycle(conn, c, marks, 4, [], pos([]), pd.Series(dtype=float), rules=r)
    assert copier.holdings(conn).empty
    assert copier.load(conn)["trades"].cost.sum() > 0


def test_book_walk_cost():
    from lcr import liquidity
    asks = [{"px": "101", "sz": "1"}, {"px": "102", "sz": "10"}]
    # $101 fills at 101 (1% from mid 100); $303 fills 101 + 2x102
    assert abs(liquidity.walk_cost_bps(asks, 101, 100.0) - 100) < 1e-6
    assert abs(liquidity.walk_cost_bps(asks, 101 + 204, 100.0) - (101 * 100 + 204 * 200) / 305) < 1e-6
    assert liquidity.walk_cost_bps(asks, 1e6, 100.0) == liquidity.MAX_BPS
    t = pd.DataFrame([dict(coin="BTC", cost_500_bps=1, cost_5k_bps=2, cost_50k_bps=4)])
    assert liquidity.cost_rate(t, "BTC", 500) == 1e-4 and liquidity.cost_rate(None, "X", 5) == 5e-4
