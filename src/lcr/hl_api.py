"""Thin client for Hyperliquid's public, keyless data endpoints.

Hyperliquid limits each IP to a total request *weight* per minute (1200 at the
time of writing). Most info requests weigh 20; a few light ones weigh 2; fill
history adds extra weight per item returned. We stay under a configurable
budget with a simple sliding-window limiter and back off on HTTP 429.
"""

from __future__ import annotations

import time
from collections import deque
from typing import Any

import requests

INFO_URL = "https://api.hyperliquid.xyz/info"
LEADERBOARD_URL = "https://stats-data.hyperliquid.xyz/Mainnet/leaderboard"

# Request weights per Hyperliquid's rate-limit docs. Unknown types default to 20.
LIGHT_TYPES = {"clearinghouseState", "allMids", "l2Book", "orderStatus", "spotClearinghouseState", "exchangeStatus"}
FILLS_PAGE_SIZE = 2000


class RateLimiter:
    """Sliding 60-second window over request weights."""

    def __init__(self, weight_per_minute: int, clock=time.monotonic, sleep=time.sleep):
        self.budget = weight_per_minute
        self.clock = clock
        self.sleep = sleep
        self.window: deque[tuple[float, int]] = deque()

    def _used(self, now: float) -> int:
        while self.window and now - self.window[0][0] >= 60:
            self.window.popleft()
        return sum(w for _, w in self.window)

    def acquire(self, weight: int) -> None:
        weight = min(weight, self.budget)
        while True:
            now = self.clock()
            if self._used(now) + weight <= self.budget:
                self.window.append((now, weight))
                return
            oldest = self.window[0][0]
            self.sleep(max(0.05, 60 - (now - oldest)))

    def charge(self, extra: int) -> None:
        """Record weight that is only known after a response (e.g. per-item fill weight)."""
        if extra > 0:
            self.window.append((self.clock(), extra))


class HyperliquidClient:
    def __init__(self, weight_per_minute: int = 1000, timeout: float = 30, max_retries: int = 5,
                 session: requests.Session | None = None, limiter: RateLimiter | None = None):
        self.session = session or requests.Session()
        self.limiter = limiter or RateLimiter(weight_per_minute)
        self.timeout = timeout
        self.max_retries = max_retries

    # -- transport -------------------------------------------------------
    def _request(self, method: str, url: str, **kwargs) -> Any:
        delay = 2.0
        for attempt in range(self.max_retries + 1):
            try:
                resp = self.session.request(method, url, timeout=self.timeout, **kwargs)
            except requests.RequestException:
                if attempt == self.max_retries:
                    raise
            else:
                if resp.status_code == 429 or resp.status_code >= 500:
                    if attempt == self.max_retries:
                        resp.raise_for_status()
                else:
                    resp.raise_for_status()
                    return resp.json()
            time.sleep(delay)
            delay = min(delay * 2, 60)
        raise RuntimeError("unreachable")

    def info(self, body: dict) -> Any:
        self.limiter.acquire(2 if body.get("type") in LIGHT_TYPES else 20)
        return self._request("POST", INFO_URL, json=body)

    # -- endpoints -------------------------------------------------------
    def leaderboard(self) -> list[dict]:
        """Full Hyperliquid leaderboard (~50k rows, ~40 MB). Undocumented static file."""
        data = self._request("GET", LEADERBOARD_URL)
        return data.get("leaderboardRows", [])

    def perp_dexs(self) -> list[str]:
        """Names of perp DEXs. "" is the main (crypto) DEX; others are HIP-3 builder DEXs (stocks etc.)."""
        raw = self.info({"type": "perpDexs"})
        return [("" if d is None else d.get("name", "")) for d in raw]

    def clearinghouse_state(self, user: str, dex: str = "") -> dict:
        body = {"type": "clearinghouseState", "user": user}
        if dex:
            body["dex"] = dex
        return self.info(body)

    def portfolio(self, user: str) -> list:
        return self.info({"type": "portfolio", "user": user})

    def user_fills_by_time(self, user: str, start_ms: int, end_ms: int | None = None) -> list[dict]:
        # aggregateByTime merges the partial fills of one crossing order into a single fill,
        # so fill counts reflect decisions, not order-book fragmentation.
        body = {"type": "userFillsByTime", "user": user, "startTime": start_ms, "aggregateByTime": True}
        if end_ms is not None:
            body["endTime"] = end_ms
        fills = self.info(body)
        self.limiter.charge(len(fills) // 20)
        return fills

    def meta_and_asset_ctxs(self, dex: str = "") -> tuple[list[dict], list[dict]]:
        """Market list plus live context (mark price, funding) for one DEX.
        Coin names are returned as positions name them: "BTC" on the main DEX, "xyz:TSLA" on HIP-3."""
        body = {"type": "metaAndAssetCtxs"}
        if dex:
            body["dex"] = dex
        meta, ctxs = self.info(body)
        universe = meta.get("universe", [])
        for u in universe:
            if dex and not u["name"].startswith(dex + ":"):
                u["name"] = f"{dex}:{u['name']}"
        return universe, ctxs

    def l2_book(self, coin: str) -> dict:
        """Order book snapshot: {"levels": [bids, asks]}, each a list of {px, sz, n} (20 levels a side)."""
        return self.info({"type": "l2Book", "coin": coin})

    def candles(self, coin: str, interval: str, start_ms: int, end_ms: int) -> list[dict]:
        """OHLCV candles: dicts with t (open ms), o, h, l, c, v as strings."""
        out = self.info({"type": "candleSnapshot",
                         "req": {"coin": coin, "interval": interval, "startTime": start_ms, "endTime": end_ms}})
        self.limiter.charge(len(out) // 60)
        return out

    def funding_history(self, coin: str, start_ms: int, end_ms: int | None = None) -> list[dict]:
        """Hourly funding: dicts with time (ms), fundingRate (string)."""
        body = {"type": "fundingHistory", "coin": coin, "startTime": start_ms}
        if end_ms is not None:
            body["endTime"] = end_ms
        out = self.info(body)
        self.limiter.charge(len(out) // 20)
        return out

    def fills_since(self, user: str, start_ms: int, max_pages: int) -> tuple[list[dict], bool]:
        """Page forward from start_ms. Returns (fills, truncated) where truncated means
        we hit max_pages while full pages kept coming (a high-frequency wallet)."""
        out: dict[int, dict] = {}
        cursor = start_ms
        for _ in range(max_pages):
            page = self.user_fills_by_time(user, cursor)
            for f in page:
                out[f["tid"]] = f
            if len(page) < FILLS_PAGE_SIZE:
                return sorted(out.values(), key=lambda f: (f["time"], f["tid"])), False
            cursor = max(f["time"] for f in page)
        return sorted(out.values(), key=lambda f: (f["time"], f["tid"])), True
