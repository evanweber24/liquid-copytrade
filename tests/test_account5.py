import numpy as np
import pandas as pd
import pytest

from lcr import account5 as a5

NOW = 1_800_000_000_000
H, DAY = a5.H, a5.DAY


class Fake:
    """Serves each wallet's fills and positions; everything costs $100."""
    def __init__(self, fills, pos, fail=()):
        self.fills, self.pos, self.fail = fills, pos, set(fail)

    def fills_since(self, a, start, pages):
        return [f for f in self.fills.get(a, []) if f["time"] >= start], False

    def clearinghouse_state(self, a, dex=""):
        if (a, dex) in self.fail:
            raise RuntimeError("read failed")
        return {"assetPositions": [{"position": {"coin": c, "szi": s, "positionValue": abs(s) * 100}}
                                   for c, s in self.pos.get(a, {}).items() if c.startswith("xyz:") == bool(dex)]}

    def meta_and_asset_ctxs(self, dex=""):
        names = ["xyz:NVDA"] if dex else ["BTC", "ETH"]
        return [{"name": n} for n in names], [{"markPx": "100"} for _ in names]

    def l2_book(self, coin):
        return {"levels": [[{"px": "99.99", "sz": "1e6"}], [{"px": "100.01", "sz": "1e6"}]]}

    def funding_history(self, *a):
        return []


def fill(t, coin, signed, start):
    return {"time": t, "tid": t, "coin": coin, "side": "B" if signed > 0 else "A", "px": "100",
            "sz": str(abs(signed)), "startPosition": str(start)}


def ranked(n):
    return pd.DataFrame({"address": [f"w{i}" for i in range(n)], "score": 100.0 - np.arange(n), "ret": 0.5,
                         "dd": 0.05, "sharpe": 50.0 - np.arange(n), "pnl": 1.0})


@pytest.fixture
def setup(monkeypatch):
    def make(n, fills=None, pos=None, **k):
        monkeypatch.setattr(a5, "load_curves", lambda *a: {})
        monkeypatch.setattr(a5, "rank", lambda *a: ranked(n))
        c = Fake(fills or {f"w{i}": [fill(NOW - 20 * DAY, "BTC", 10.0, 0.0)] for i in range(n)},
                 pos or {f"w{i}": {"BTC": 10.0} for i in range(n)}, **k)
        return a5.connect(":memory:"), c
    return make


def test_usual_size_from_fills(setup):
    conn, c = setup(12)
    st = a5.refresh_pool(conn, c, "x", {"BTC": 100.0}, NOW)
    assert st["rebuilt"] == 12 and a5.typical(conn, "w0", NOW) == 1000.0


def test_stale_history_is_left_out(setup):
    # the bug in Account 4: the stored trades end in an old position the wallet no longer has
    conn, c = setup(12)
    c.pos["w3"] = {"BTC": 80.0}
    c.pos["w4"] = {}
    st = a5.refresh_pool(conn, c, "x", {"BTC": 100.0}, NOW)
    assert st["mismatch"] == 2 and a5.typical(conn, "w3", NOW) is None and a5.typical(conn, "w4", NOW) is None


def test_nothing_before_a_late_first_fill_is_used():
    f = pd.DataFrame([("w", NOW - 5 * DAY, "BTC", "B", 100.0, 1.0, 7.0)],
                     columns=["address", "time_ms", "coin", "side", "px", "sz", "start_position"])
    live = pd.DataFrame([("w", "BTC", 8.0, 800.0)], columns=["address", "coin", "szi", "position_value"])
    series, known = a5.rebuild(f, live, "w", NOW - 30 * DAY)
    assert known == NOW - 5 * DAY and a5.matches(series, live, {"BTC": 100.0})


def test_oversized_trader_is_replaced_and_weights_sum_to_one():
    p = ranked(27)
    pos = pd.DataFrame([(a, "BTC", 1.0, 100.0) for a in p.address], columns=["address", "coin", "szi", "position_value"])
    typ = {a: 100.0 for a in p.address}
    typ["w0"] = 20.0                                   # 5x its usual size
    t, used = a5.targets(p, pos, typ)
    assert len(used) == 25 and "w0" not in [u[0] for u in used] and used[-1][0] == "w25"
    assert abs(sum(u[1] for u in used) - 1) < 1e-9 and abs(t["BTC"] - 1.0) < 1e-9


def test_step_trades_then_waits_and_survives_a_failed_read(setup):
    conn, c = setup(12)
    clock = [NOW]
    now = lambda: clock[0]
    out = a5.step(conn, c, "x", now)
    assert out["trades"] == 1 and abs(out["gross"] - 1.0) < 0.01 and out["equity"] < 500
    clock[0] += H
    assert "trades" not in a5.step(conn, c, "x", now)
    clock[0] += 3 * H
    c.fail = {("w5", "xyz")}                            # one DEX of one trader can't be read
    before = a5.lowfee.holdings(conn)["size"].tolist()
    assert a5.step(conn, c, "x", now)["trades"] is None
    assert a5.lowfee.holdings(conn)["size"].tolist() == before
    c.fail = set()
    clock[0] += 15 * 60_000
    assert a5.step(conn, c, "x", now)["trades"] == 0    # retried at the next check
    assert conn.execute("SELECT COUNT(*) FROM a5_books WHERE live=1 AND address='w0'").fetchone()[0] == 2


def test_note(setup, tmp_path):
    conn, c = setup(12)
    a5.step(conn, c, "x", lambda: NOW)
    a5.write_note(conn, str(tmp_path / "n.md"))
    assert "12 traders" in (tmp_path / "n.md").read_text() and "| BTC | long |" in (tmp_path / "n.md").read_text()
