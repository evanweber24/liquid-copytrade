"""Parse the Hyperliquid leaderboard and pick which wallets to track in detail."""

from __future__ import annotations

from dataclasses import dataclass, field

WINDOWS = ("day", "week", "month", "allTime")


@dataclass
class Trader:
    address: str
    account_value: float
    display_name: str | None
    perf: dict[str, dict[str, float]] = field(default_factory=dict)  # window -> {pnl, roi, vlm}

    def get(self, window: str, metric: str) -> float:
        return self.perf.get(window, {}).get(metric, 0.0)


def _f(x) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def parse_rows(rows: list[dict]) -> list[Trader]:
    traders = []
    for r in rows:
        addr = (r.get("ethAddress") or "").lower()
        if not addr:
            continue
        perf = {}
        for window, stats in r.get("windowPerformances") or []:
            perf[window] = {k: _f(stats.get(k)) for k in ("pnl", "roi", "vlm")}
        traders.append(Trader(addr, _f(r.get("accountValue")), r.get("displayName"), perf))
    return traders


@dataclass
class SelectionRules:
    min_account_value: float = 10_000
    min_month_volume: float = 100_000
    top_n_all_time_pnl: int = 150
    top_n_month_pnl: int = 150
    top_n_month_roi: int = 150


def eligible(traders: list[Trader], rules: SelectionRules) -> list[Trader]:
    """The active pool: big enough and traded recently. Everyone here gets a leaderboard snapshot."""
    return [t for t in traders
            if t.account_value >= rules.min_account_value and t.get("month", "vlm") >= rules.min_month_volume]


def select_for_tracking(pool: list[Trader], rules: SelectionRules, always: set[str] = frozenset()) -> list[str]:
    """Wallets to pull positions, fills and PnL history for.

    Union of several rankings so we don't only see last month's lucky streak:
    all-time PnL (long track record), month PnL (currently hot), month ROI
    (skill relative to size). Plus any wallet in `always` (e.g. Liquid users)
    that is on the leaderboard at all.
    """
    picked: list[str] = []
    seen: set[str] = set()

    def add(addrs):
        for a in addrs:
            if a not in seen:
                seen.add(a)
                picked.append(a)

    for window, metric, n in (("allTime", "pnl", rules.top_n_all_time_pnl),
                              ("month", "pnl", rules.top_n_month_pnl),
                              ("month", "roi", rules.top_n_month_roi)):
        ranked = sorted(pool, key=lambda t: t.get(window, metric), reverse=True)
        add(t.address for t in ranked[:n] if t.get(window, metric) > 0)
    add(sorted(a.lower() for a in always))
    return picked
