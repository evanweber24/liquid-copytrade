import json

import numpy as np
import pandas as pd

from lcr import orochi


def synth(days=25, seed=1, start="2026-11-17"):
    """Fake 1-min NQ-like bars on the CME schedule (Sun 18:00 - Fri 17:00 ET, 17-18 ET break)."""
    rng = np.random.default_rng(seed)
    idx = pd.date_range(start, periods=days * 1440, freq="1min", tz=orochi.ET)
    mins = idx.hour * 60 + idx.minute
    wd = idx.weekday
    open_ = ~((mins >= 1020) & (mins < 1080))
    open_ &= ~((wd == 5) | ((wd == 4) & (mins >= 1020)) | ((wd == 6) & (mins < 1080)))
    idx = idx[open_]
    r = rng.normal(0, 4, len(idx))
    c = 21000 + np.cumsum(r)
    o = np.r_[c[0], c[:-1]]
    h = np.maximum(o, c) + rng.uniform(0, 3, len(idx))
    l = np.minimum(o, c) - rng.uniform(0, 3, len(idx))
    m = idx.hour * 60 + idx.minute
    v = rng.gamma(2, 50, len(idx)) * np.where((m >= 570) & (m < 960), 6, 1)
    df = pd.DataFrame({"open": o, "high": h, "low": l, "close": c, "volume": v}, index=idx.tz_convert("UTC"))
    return df


def test_sessions():
    t = pd.DatetimeIndex(["2026-12-13 23:30", "2026-12-14 14:30", "2026-12-14 21:59"], tz="UTC")
    s = orochi.add_sessions(pd.DataFrame({"x": [1, 2, 3]}, index=t))
    # Sun 18:30 ET and Mon 9:30 ET both belong to Monday 12-14
    assert list(s["day"].dt.strftime("%m-%d")) == ["12-14", "12-14", "12-14"]
    assert list(s["rth"]) == [False, True, False]
    assert list(s["tpo"]) == [-1, 0, -1]


def test_value_area_symmetric():
    w = np.array([1, 2, 5, 10, 5, 2, 1], float)
    lo, hi = orochi.value_area(w, 3)
    assert w[lo:hi + 1].sum() >= 0.7 * w.sum()
    assert lo <= 3 <= hi


def test_build_runs_and_is_json():
    df = synth()
    out = orochi.build("NQ", df)
    json.dumps(out)
    assert out["bars"] and out["levels"] and out["summary"]
    p = out["profiles"]["today"]
    assert p["val"] <= p["poc"] < p["vah"]
    names = {l["name"] for l in out["levels"]}
    assert {"Prior high", "Prior low", "Prior POC", "Week open"} <= names
    # VWAP band present on the last bar
    assert out["bars"][-1][9] is not None


def test_delta_sign():
    b = pd.DataFrame({"open": [10, 10], "high": [11, 11], "low": [9, 9], "close": [11, 9], "volume": [100, 100]})
    d = orochi.est_delta(b)
    assert d.iloc[0] == 100 and d.iloc[1] == -100


class FakeLSE:
    """Stands in for lse.LSE: futures NQ/ES found, bars from synth()."""

    def __init__(self):
        self.df = {"NQH7": synth(days=40, seed=2), "ESH7": synth(days=40, seed=4)}

    def pairs(self, market, q=None, **kw):
        return [{"symbol": "NQH7", "name": "NQ futures 2027-03"}, {"symbol": "MNQH7", "name": "Micro NQ"},
                {"symbol": "ESH7", "name": "ES futures 2027-03"}]

    def candles(self, sym, tf, start=None, end=None, limit=0, market=None):
        df = self.df[sym]
        if tf == "1d":
            df = df.resample("1D").agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}).dropna()
        df = df[(df.index >= pd.Timestamp(start, tz="UTC")) & (df.index < pd.Timestamp(end, tz="UTC"))]
        return [dict(timestamp=t.isoformat(), **r) for t, r in df.iterrows()]


def test_feed_payload_roundtrip(monkeypatch):
    from datetime import datetime, timezone
    from lcr import orochi_feed as f

    c = FakeLSE()
    assert f.discover(c, "NQ") == ("futures", "NASDAQ100")
    c.df = {"NASDAQ100": c.df["NQH7"], "SP500": c.df["ESH7"]}
    end = c.df["NASDAQ100"].index[-1].to_pydatetime() + pd.Timedelta(minutes=5)

    class FixedDT(datetime):
        @classmethod
        def now(cls, tz=None):
            return end

    monkeypatch.setattr(f, "datetime", FixedDT)
    feed = f.Feed(c)
    feed.setup()
    assert not feed.notes, feed.notes
    p = feed.payload()
    assert set(p["roots"]) == {"NQ", "ES"}
    blob = f.encrypt(p, "pw")
    assert f.decrypt(blob, "pw")["roots"]["NQ"]["last"] == p["roots"]["NQ"]["last"]


def test_market_open():
    from datetime import datetime, timezone
    from lcr.orochi_feed import market_open
    assert market_open(datetime(2026, 12, 21, 15, 0, tzinfo=timezone.utc))      # Mon 10:00 ET
    assert not market_open(datetime(2026, 12, 19, 15, 0, tzinfo=timezone.utc))  # Saturday
    assert not market_open(datetime(2026, 12, 21, 22, 30, tzinfo=timezone.utc))  # 17:30 ET break
