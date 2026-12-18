import sqlite3

from lcr import db
from lcr.collect import Config, run
from lcr.hl_api import FILLS_PAGE_SIZE, HyperliquidClient, RateLimiter
from lcr.leaderboard import SelectionRules, eligible, parse_rows, select_for_tracking

NOW = 1_766_000_000_000
DAY = 86_400_000


def row(addr, av, month_pnl, all_pnl, month_vlm=1e6, roi=0.1, name=None):
    perf = lambda pnl: {"pnl": str(pnl), "roi": str(roi), "vlm": str(month_vlm)}
    return {"ethAddress": addr, "accountValue": str(av), "displayName": name,
            "windowPerformances": [["day", perf(0)], ["week", perf(0)], ["month", perf(month_pnl)], ["allTime", perf(all_pnl)]]}


ROWS = [
    row("0xAAA", 50_000, 5_000, 90_000, name="alice"),
    row("0xBBB", 20_000, -1_000, 40_000),
    row("0xCCC", 5_000, 9_999, 9_999),            # too small
    row("0xDDD", 80_000, 1_000, 1_000, month_vlm=10),  # inactive
    row("0xEEE", 30_000, 2_000, -5_000),          # HF wallet
]


def fill(tid, t, coin="BTC"):
    return {"tid": tid, "time": t, "coin": coin, "side": "B", "px": "100", "sz": "1", "dir": "Open Long",
            "startPosition": "0", "closedPnl": "0", "fee": "0.05", "feeToken": "USDC", "crossed": True,
            "oid": tid, "hash": "0x"}


class FakeClient:
    def __init__(self):
        self.fill_calls = []

    def leaderboard(self):
        return ROWS

    def perp_dexs(self):
        return ["", "xyz", "other"]

    def clearinghouse_state(self, user, dex=""):
        coin = "BTC" if dex == "" else "xyz:SP500"
        return {"time": NOW, "withdrawable": "10", "marginSummary": {"accountValue": "1000", "totalNtlPos": "500", "totalMarginUsed": "100"},
                "assetPositions": [{"type": "oneWay", "position": {"coin": coin, "szi": "-2", "entryPx": "10", "positionValue": "20",
                                    "unrealizedPnl": "1", "returnOnEquity": "0.1", "leverage": {"type": "cross", "value": 3},
                                    "liquidationPx": None, "marginUsed": "7", "cumFunding": {"allTime": "0.5"}}}]}

    def portfolio(self, user):
        days = range(10, -1, -1)
        return [["allTime", {"accountValueHistory": [[NOW - d * DAY, str(1000 + 10 * (10 - d))] for d in days],
                             "pnlHistory": [[NOW - d * DAY, str(10 * (10 - d))] for d in days], "vlm": "1"}]]

    def fills_since(self, user, start, pages):
        self.fill_calls.append((user, start, pages))
        if user == "0xeee":
            return [fill(i, start + i) for i in range(FILLS_PAGE_SIZE)], True
        return [fill(1, NOW - 2 * DAY), fill(2, NOW - DAY)], False


def test_parse_and_select():
    traders = parse_rows(ROWS)
    assert traders[0].address == "0xaaa" and traders[0].get("month", "pnl") == 5000
    pool = eligible(traders, SelectionRules())
    assert {t.address for t in pool} == {"0xaaa", "0xbbb", "0xeee"}
    picked = select_for_tracking(pool, SelectionRules(top_n_all_time_pnl=1, top_n_month_pnl=1, top_n_month_roi=0), always={"0xZZZ"})
    assert picked == ["0xaaa", "0xzzz"]


def test_run_end_to_end(tmp_path):
    csv_path = tmp_path / "liquid.csv"
    csv_path.write_text("address,display_name\n0xBBB,bob_on_liquid\n0xNOTONBOARD,ghost\n")
    cfg = Config(db_path=str(tmp_path / "t.sqlite"), liquid_wallets_csv=str(csv_path), extra_wallets_file="")
    client = FakeClient()
    s = run(cfg, client, now_ms=NOW)
    assert s["errors"] == 0
    assert s["dexes"] == ["", "xyz"]
    assert s["tracked"] == 4  # aaa, bbb, eee + ghost liquid wallet

    conn = sqlite3.connect(cfg.db_path)
    q = lambda sql: conn.execute(sql).fetchall()
    assert q("SELECT COUNT(DISTINCT address) FROM leaderboard_snapshots") == [(3,)]
    assert q("SELECT is_liquid, liquid_name FROM wallets WHERE address='0xbbb'") == [(1, "bob_on_liquid")]
    assert q("SELECT high_frequency FROM wallets WHERE address='0xeee'") == [(1,)]
    assert q("SELECT COUNT(*) FROM position_snapshots WHERE coin='xyz:SP500'") == [(4,)]
    assert q("SELECT szi, leverage FROM position_snapshots WHERE address='0xaaa' AND dex=''") == [(-2.0, 3.0)]
    assert q("SELECT last_fill_ms FROM wallets WHERE address='0xaaa'") == [(NOW - DAY,)]
    # first pull starts 30 days back with 1 page
    assert ("0xaaa", NOW - 30 * DAY, 1) in client.fill_calls

    # Second day: incremental fills from cursor, HF wallet skipped, no duplicate fills
    client2 = FakeClient()
    s2 = run(cfg, client2, now_ms=NOW + DAY)
    assert ("0xaaa", NOW - DAY, 3) in client2.fill_calls
    assert not any(c[0] == "0xeee" for c in client2.fill_calls)
    assert q("SELECT COUNT(*) FROM fills WHERE address='0xaaa'") == [(2,)]
    assert q("SELECT COUNT(*) FROM runs WHERE finished_ms IS NOT NULL") == [(2,)]


def test_rate_limiter_waits():
    t = [0.0]
    slept = []
    rl = RateLimiter(100, clock=lambda: t[0], sleep=lambda s: (slept.append(s), t.__setitem__(0, t[0] + s)))
    for _ in range(5):
        rl.acquire(20)
    assert slept == []
    rl.acquire(20)
    assert slept and t[0] >= 60


class FakeSession:
    def __init__(self, pages):
        self.pages = pages
        self.bodies = []

    def request(self, method, url, timeout, json=None):
        self.bodies.append(json)
        page = self.pages.pop(0)

        class R:
            status_code = 200
            def raise_for_status(self): pass
            def json(self): return page
        return R()


def test_fills_pagination_dedupes_and_flags_truncation():
    full = [fill(i, 1000 + i // 2) for i in range(FILLS_PAGE_SIZE)]
    last_t = full[-1]["time"]
    second = [fill(FILLS_PAGE_SIZE - 1, last_t), fill(FILLS_PAGE_SIZE, last_t + 5)]
    c = HyperliquidClient(session=FakeSession([full, second]), limiter=RateLimiter(10**9))
    fills, truncated = c.fills_since("0xa", 1000, max_pages=3)
    assert not truncated and len(fills) == FILLS_PAGE_SIZE + 1
    c2 = HyperliquidClient(session=FakeSession([full]), limiter=RateLimiter(10**9))
    _, truncated2 = c2.fills_since("0xa", 1000, max_pages=1)
    assert truncated2
