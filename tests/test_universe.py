from lcr import universe
from lcr.leaderboard import parse_rows


class FakeClient:
    def __init__(self):
        self.calls = 0

    def leaderboard(self):
        def row(addr, av, vlm):
            return {"ethAddress": addr, "accountValue": str(av), "displayName": None,
                    "windowPerformances": [["allTime", {"pnl": "1", "roi": "0.1", "vlm": str(vlm)}]]}
        return [row("0xA", 50_000, 1e6), row("0xB", 500, 2e7), row("0xC", 500, 1e5)]

    def portfolio(self, user):
        self.calls += 1
        return [["allTime", {"accountValueHistory": [[1, "100"], [2, "110"]], "pnlHistory": [[1, "0"], [2, "10"]]}],
                ["day", {"accountValueHistory": [[1, "1"]], "pnlHistory": []}]]


def test_universe_keeps_busted_heavy_traders_and_resumes(tmp_path):
    db = str(tmp_path / "u.sqlite")
    c = FakeClient()
    out = universe.run(db, c, budget_minutes=5, now_ms=10 * universe.DAY_MS)
    assert out["universe"] == 2 and out["fetched"] == 2 and out["remaining"] == 0
    conn = universe.connect(db)
    assert conn.execute("SELECT COUNT(*) FROM curves").fetchone()[0] == 8   # 2 wallets x 2 kinds x 2 points, allTime only
    out = universe.run(db, c, budget_minutes=5, now_ms=10 * universe.DAY_MS)
    assert out["fetched"] == 0   # fresh, nothing to refetch
    assert {t.address for t in universe.select(parse_rows(c.leaderboard()))} == {"0xa", "0xb"}
