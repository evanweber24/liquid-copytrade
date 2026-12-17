import numpy as np
import pandas as pd

from lcr import paper, scoring

DAY = 86_400_000
HOUR = 3_600_000
NOW = 1_800_000_000_000


def cons_frame(rows):
    df = pd.DataFrame(rows, columns=["coin", "side", "traders", "agreement"])
    df["signal"] = (df.traders >= 3) & (df.agreement >= 0.7)
    return df


def rets_frame():
    rng = np.random.default_rng(1)
    btc = rng.normal(0, 0.03, 30)
    return pd.DataFrame({
        "BTC": btc,
        "ETH": btc * 1.2 + rng.normal(0, 0.005, 30),   # moves with BTC
        "xyz:GOLD": rng.normal(0, 0.01, 30),           # unrelated
        "xyz:SP500": rng.normal(0, 0.01, 30),
    })


def test_entries_need_strong_signal_and_skip_correlated(tmp_path):
    conn = paper.connect(str(tmp_path / "p.sqlite"))
    rules = paper.PaperRules()
    cons = cons_frame([
        ("BTC", "short", 6, 1.0),
        ("ETH", "short", 5, 1.0),       # strong, but tracks BTC
        ("xyz:GOLD", "long", 4, 0.75),  # strong and unrelated
        ("SOL", "short", 3, 1.0),       # a signal, but below the entry bar
    ])
    marks = {"BTC": 100_000.0, "ETH": 4_000.0, "xyz:GOLD": 2_000.0, "SOL": 200.0}
    d = pd.DataFrame(paper.decide(conn, rules, cons, marks, rets_frame(), NOW),
                     columns=["coin", "side", "holders", "agreement", "action", "reason"]).set_index("coin")
    assert d.loc["BTC", "action"] == "open"
    assert d.loc["ETH", "action"] == "skip" and "moves with open BTC" in d.loc["ETH", "reason"]
    assert d.loc["xyz:GOLD", "action"] == "open"
    assert d.loc["SOL", "action"] == "skip" and "entry bar" in d.loc["SOL", "reason"]
    t = paper.open_trades(conn).set_index("coin")
    # $500 / 3 positions = $166.67 margin, 3x = $500 notional; stop 10% of margin = 3.33% of price
    assert abs(t.loc["BTC", "size"] * t.loc["BTC", "entry_px"] - 500) < 1e-6
    assert abs(t.loc["BTC", "stop_px"] / t.loc["BTC", "entry_px"] - (1 + 0.10 / 3)) < 1e-9


def test_no_trade_when_nothing_qualifies(tmp_path):
    conn = paper.connect(str(tmp_path / "p.sqlite"))
    cons = cons_frame([("BTC", "short", 3, 0.7)])
    paper.decide(conn, paper.PaperRules(), cons, {"BTC": 1.0}, rets_frame(), NOW)
    assert paper.open_trades(conn).empty


def test_max_positions(tmp_path):
    conn = paper.connect(str(tmp_path / "p.sqlite"))
    rules = paper.PaperRules(max_correlation=1.01)     # ignore correlation for this test
    coins = ["A", "B", "C", "D"]
    rets = pd.DataFrame({c: np.random.default_rng(i).normal(0, 0.01, 30) for i, c in enumerate(coins)})
    cons = cons_frame([(c, "long", 5, 1.0) for c in coins])
    paper.decide(conn, rules, cons, {c: 10.0 for c in coins}, rets, NOW)
    assert len(paper.open_trades(conn)) == 3


def test_consensus_exit_closes_trade(tmp_path):
    conn = paper.connect(str(tmp_path / "p.sqlite"))
    rules = paper.PaperRules()
    paper.decide(conn, rules, cons_frame([("BTC", "short", 6, 1.0)]), {"BTC": 100.0}, rets_frame(), NOW)
    d = paper.decide(conn, rules, cons_frame([("BTC", "short", 4, 0.5)]), {"BTC": 90.0}, rets_frame(), NOW + DAY)
    assert any(x[4] == "close" for x in d)
    tr = pd.read_sql("SELECT * FROM paper_trades", conn).iloc[0]
    assert tr.exit_reason.startswith("consensus faded") and tr.pnl > 0   # short from 100 to 90


class FakeClient:
    def __init__(self, high):
        self.high = high

    def candles(self, coin, interval, start, end):
        return [{"t": start + i * HOUR, "o": 100, "h": self.high if i == 5 else 100.5, "l": 99.5, "c": 100}
                for i in range(10)]

    def funding_history(self, coin, start, end=None):
        return [{"time": start + (i + 1) * HOUR, "fundingRate": "0.0001"} for i in range(10)]


def test_stop_loss_from_hourly_candles_and_funding(tmp_path):
    conn = paper.connect(str(tmp_path / "p.sqlite"))
    rules = paper.PaperRules()
    paper.decide(conn, rules, cons_frame([("BTC", "short", 6, 1.0)]), {"BTC": 100.0}, rets_frame(), NOW)
    closed = paper.check_stops_and_funding(conn, FakeClient(high=104), NOW + 10 * HOUR, rules)
    assert closed and closed[0][2] == "stop-loss"
    tr = pd.read_sql("SELECT * FROM paper_trades", conn).iloc[0]
    assert tr.funding > 0                  # shorts receive positive funding (5 hours before the stop)
    assert -0.13 * tr.margin < tr.pnl < -0.10 * tr.margin   # about the 10% stop plus fees and slippage


def test_stop_not_hit_keeps_trade_open(tmp_path):
    conn = paper.connect(str(tmp_path / "p.sqlite"))
    rules = paper.PaperRules()
    paper.decide(conn, rules, cons_frame([("BTC", "short", 6, 1.0)]), {"BTC": 100.0}, rets_frame(), NOW)
    assert not paper.check_stops_and_funding(conn, FakeClient(high=103), NOW + 10 * HOUR, rules)
    assert len(paper.open_trades(conn)) == 1


def test_consensus_ignores_high_leverage_holders():
    scored = pd.DataFrame({"address": list("abcd"), "passes": [True] * 4, "score": [90, 80, 70, 60],
                           "effective_leverage": [2, 3, 9, 9.5]})
    pos = pd.DataFrame({"address": list("abcd"), "coin": ["BTC"] * 4, "szi": [-1] * 4,
                        "position_value": [100] * 4, "leverage": [3] * 4})
    c = scoring.consensus(scored, pos).set_index("coin")
    assert c.loc["BTC", "traders"] == 2 and not c.loc["BTC", "signal"]
    assert scoring.consensus(scored, pos, max_holder_leverage=None).set_index("coin").loc["BTC", "traders"] == 4


class WatchClient(FakeClient):
    """Positions for the watchlist, flat prices, no stop hit."""
    def __init__(self, positions):
        super().__init__(high=100.5)
        self.positions = positions

    def clearinghouse_state(self, user, dex=""):
        if dex:
            return {"marginSummary": {"accountValue": "0", "totalNtlPos": "0"}, "assetPositions": []}
        coin, szi = self.positions[user]
        return {"marginSummary": {"accountValue": "10000", "totalNtlPos": "20000"},
                "assetPositions": [{"position": {"coin": coin, "szi": str(szi), "positionValue": "20000",
                                                 "leverage": {"value": 5}}}]}

    def meta_and_asset_ctxs(self, dex=""):
        return ([{"name": "BTC"}], [{"markPx": "100", "funding": "0"}]) if not dex else ([], [])

    def candles(self, coin, interval, start, end):
        step = 86_400_000 if interval == "1d" else 60_000
        n = 40 if interval == "1d" else 5
        return [{"t": start + i * step, "o": 100, "h": 100.5, "l": 99.5, "c": 100 + (i % 3)} for i in range(n)]


def test_watch_trades_on_fresh_positions_of_watchlist(tmp_path):
    db = str(tmp_path / "paper.sqlite")
    conn = paper.connect(db)
    addrs = ["a", "b", "c", "d", "e"]
    conn.executemany("INSERT INTO watchlist VALUES (?,?,?,?)", [(NOW - DAY, a, 90 - i, 2.0) for i, a in enumerate(addrs)])
    conn.commit(); conn.close()
    # 4 of 5 short BTC now: clears the 4-holder, 75% bar
    pos = {"a": ("BTC", -1), "b": ("BTC", -1), "c": ("BTC", -1), "d": ("BTC", -1), "e": ("BTC", 1)}
    s = paper.watch(db, WatchClient(pos), now_ms=NOW)
    assert s["opened"] == ["BTC"]
    # 15 minutes later they've mostly closed: the trade closes, and only opens/closes are logged
    pos = {a: ("BTC", 0) for a in addrs}
    s = paper.watch(db, WatchClient(pos), now_ms=NOW + 15 * 60_000)
    assert s["closed"] == ["BTC"]
    d = paper.load_paper(db)["decisions"]
    assert set(d.action) == {"open", "close"}
    # and it can't jump straight back in
    pos = {"a": ("BTC", -1), "b": ("BTC", -1), "c": ("BTC", -1), "d": ("BTC", -1), "e": ("BTC", -1)}
    assert paper.watch(db, WatchClient(pos), now_ms=NOW + 30 * 60_000)["opened"] == []


def test_mirror_targets_blend_and_cap():
    from lcr import mirror
    watch = pd.DataFrame({"address": ["a", "b", "c"], "score": [90.0, 50.0, 80.0]})
    pos = pd.DataFrame({"address": ["a", "b", "c", "c"], "coin": ["BTC", "BTC", "ETH", "xyz:ANT"],
                        "szi": [-1, 1, 1, 1], "position_value": [20_000, 10_000, 90_000, 5_000]})
    accts = pd.Series({"a": 10_000.0, "b": 10_000.0, "c": 10_000.0})
    t = mirror.targets(watch, pos, accts, mirror.MirrorRules())
    # c runs 9.5x > 7x cap and is skipped; Anthropic perp never counts
    assert set(t.index) == {"BTC"}
    wa, wb = 91 / 142, 51 / 142
    assert abs(t["BTC"] - 0.5 * (wa * -2.0 + wb * 1.0)) < 1e-9


def test_mirror_rebalance_band_and_mark(tmp_path):
    import sqlite3
    from lcr import mirror
    conn = sqlite3.connect(str(tmp_path / "m.sqlite"))
    r = mirror.MirrorRules()

    class C:
        def funding_history(self, coin, s, e=None):
            return [{"time": s + 1, "fundingRate": "0.001"}]

    target = pd.Series({"BTC": -0.5, "ETH": 0.05})      # ETH is inside the 15% band: no trade
    mirror.cycle(conn, C(), {"BTC": 100.0, "ETH": 10.0}, NOW, r)
    mirror.rebalance(conn, target, {"BTC": 100.0, "ETH": 10.0}, NOW, r)
    h = mirror.holdings(conn).set_index("coin")
    assert list(h.index) == ["BTC"] and abs(h.loc["BTC", "size"] * 100 + 250) < 1
    s = mirror.cycle(conn, C(), {"BTC": 90.0, "ETH": 10.0}, NOW + HOUR, r)
    # short $250 of BTC, price -10% -> +$25; short receives funding 0.001 x 225 notional
    assert 524 < s["equity"] < 525.5
