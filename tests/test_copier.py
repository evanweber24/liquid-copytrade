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
