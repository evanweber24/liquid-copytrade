import numpy as np
import pandas as pd

from lcr import backtest

H = 3_600_000


def test_book_rebuilds_positions_from_fills():
    fills = pd.DataFrame({
        "address": ["a"] * 3 + ["a"],
        "time_ms": [10 * H, 20 * H, 30 * H, 15 * H],
        "coin": ["BTC", "BTC", "BTC", "@107"],             # spot fill is ignored
        "side": ["A", "A", "B", "B"],
        "sz": [1.0, 2.0, 3.0, 5.0],
        "start_position": [0.5, -0.5, -2.5, 0.0],          # held 0.5 long before the window
    })
    snap = pd.DataFrame({"address": ["a", "a"], "coin": ["BTC", "ETH"], "szi": [0.5, -4.0]})
    book, check = backtest.build_book(fills, snap)
    at = lambda t: dict(zip(*book.at(["a"], t)[["coin", "szi"]].T.values))
    assert at(10 * H - 1) == {"BTC": 0.5, "ETH": -4.0}
    assert at(25 * H) == {"BTC": -2.5, "ETH": -4.0}
    assert at(31 * H)["BTC"] == 0.5
    assert check == {"checked": 1, "match": 1}


def test_historical_client_never_returns_the_future():
    t = np.arange(0, 100) * H
    hourly = {"BTC": pd.DataFrame({"t": t, "o": t / H, "h": t / H + 0.5, "l": t / H - 0.5, "c": t / H + 0.1})}
    c = backtest.HistoricalClient(hourly, {"BTC": pd.DataFrame({"time": t, "rate": 0.0001})})
    c.now = 50 * H
    assert max(x["t"] for x in c.candles("BTC", "1h", 0, 99 * H)) + H <= c.now
    assert max(x["time"] for x in c.funding_history("BTC", 0, 99 * H)) <= c.now
    uni, ctx = c.meta_and_asset_ctxs()
    assert float(ctx[0]["markPx"]) == 50.0                # open of the current hour
    assert [x["t"] for x in c.candles("BTC", "1d", 0, 99 * H)] == [0, 24 * H]   # completed days only
