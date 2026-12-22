"""NQ forward paper log: the frozen best setup from the daytrade-lab
"Improving the NQ rule" round (results/nqimp, nq_improve_prereg.md), run once
per weekday after the close on real NQ futures 1-min bars from LSE Data.

Rule (frozen, do not tune here):
  * Band: sigma(t) = mean over the prior 14 sessions of |price/open - 1| at
    the same minute (RTH 9:30-16:00 ET). Upper = max(open, prior RTH close) *
    (1 + 1.5 sigma), lower = min(open, prior close) * (1 - 1.5 sigma).
  * Entry: every 30 min from 10:00 to 15:30 ET, a 1-min close beyond the band
    enters at the next minute's open, in the direction of the break; no new
    entry while a trade is open.
  * S = distance from entry to max(band, VWAP) (long; min for short) at the
    decision bar, floored at 0.25 * sigma * open.
  * Exit: hard stop 1 S, target 0.75 S (intrabar, stop first), else the open
    30 minutes after entry (never past 16:00).
  * Day layer: no new trade once the day's realized P&L <= -$500 or >= +$800.
  * Size: 1 NQ; 5 MNQ while the cushion above the trailing loss floor is
    under $1,000. Costs: 2 ticks + $4.50 (NQ) / $1.24 (MNQ) per round trip.
  * Account: Topstep-style 50K Combine ($3k target, $2k trailing EOD MLL
    locking at $50k, 55% consistency, 120-day cap), then Express Funded (60
    days; payout after 5 winning days >= $150, min(50%, $5k), 90% to the
    trader, first payout only once the funded balance >= $3,000). A failed /
    finished attempt restarts the next session. Fees $49 per started Combine
    month + $149 activation.

Five more setups get their own logs and accounts (see their sections below):
core + prior-day high/low breakout (data/nq_forward/pdhl), VXN-loose
(data/nq_forward/vxn: looser band and checks when Cboe's VXN is high), the
10 AM model (data/nq_forward/tenam: no edge in the backtest, tracked anyway),
long hold (data/nq_forward/long: the core with a 3R target, held to 16:00) and
long hold sized for a Lucid Flex account (data/nq_forward/flex).

LSE's terms forbid passing on their data and this repo is public: nothing
here stores, prints or commits prices. The log keeps times, direction, exit
reason, R, points and $ only.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

ET = "America/New_York"
NCOL = 1380                      # minutes from 18:00 ET (prior evening) to 17:00 ET
O930, C1600 = 930, 1320
CHECKS = list(range(30, 361, 30))
MULT, LOOKBACK = 1.5, 14
K_STOP, M_TGT, HOLD = 1.0, 0.75, 30
DLS, DPL = 500.0, 800.0
TICK = 0.25
SLIP_PTS = 2 * TICK
INSTR = {"NQ": (20.0, 4.50), "MNQ": (2.0, 1.24)}
FULL, HALF = ("NQ", 1), ("MNQ", 5)

START, TARGET, MLL, CONSIST = 50_000.0, 3_000.0, 2_000.0, 0.55
MAX_COMBINE_DAYS, FUNDED_DAYS = 120, 60
WIN_DAY, WIN_DAYS_NEEDED, PAYOUT_FRAC, PAYOUT_CAP, SPLIT = 150.0, 5, 0.5, 5_000.0, 0.9
STEP_CUSHION, PAYOUT_MIN_BAL = 1_000.0, 3_000.0
FEE_MONTH, FEE_ACT, MONTH_DAYS = 49.0, 149.0, 21


# ------------------------------------------------------------- session grid

@dataclass
class Grid:
    days: np.ndarray
    O: np.ndarray
    H: np.ndarray
    L: np.ndarray
    C: np.ndarray
    V: np.ndarray
    has: np.ndarray
    rolls: list


def roll_windows(y0: int, y1: int):
    """2nd Thursday to 3rd Friday of Mar/Jun/Sep/Dec, as yyyymmdd ints."""
    out = []
    for y in range(y0, y1 + 1):
        for m in (3, 6, 9, 12):
            d = pd.Timestamp(y, m, 1)
            thu = d + pd.Timedelta(days=(3 - d.weekday()) % 7 + 7)
            fri3 = d + pd.Timedelta(days=(4 - d.weekday()) % 7 + 14)
            out.append((int(thu.strftime("%Y%m%d")), int(fri3.strftime("%Y%m%d"))))
    return out


def build_grid(bars: pd.DataFrame) -> Grid:
    """bars: 1-min OHLCV indexed by UTC time (unadjusted front contract).
    Same construction as daytrade-lab lab/nqimp/lsegrid.py, with one fix to
    the roll detector: only gaps between sessions on consecutive calendar
    days count (a weekend or holiday open can move far more than the roll;
    the Sep 2026 case). Earlier sessions are back-adjusted by the roll gap."""
    t = pd.DatetimeIndex(bars.index)
    t = (t.tz_localize("UTC") if t.tz is None else t).tz_convert(ET).tz_localize(None)
    s = t + pd.Timedelta(hours=6)
    col = np.asarray(s.hour * 60 + s.minute)
    day = np.asarray(s.year * 10000 + s.month * 100 + s.day)
    keep = col < NCOL
    col, day = col[keep], day[keep]
    vals = {c: bars[c].to_numpy(float)[keep] for c in ["open", "high", "low", "close", "volume"]}
    days, di = np.unique(day, return_inverse=True)
    out = {}
    for c, v in vals.items():
        a = np.full((len(days), NCOL), np.nan)
        a[di, col] = v
        out[c] = a
    has = ~np.isnan(out["close"])
    ok = (has[:, O930:C1600].sum(axis=1) >= 300) & has[:, O930]
    ok &= pd.to_datetime(days.astype(str)).day_of_week.to_numpy() < 5
    for k in out:
        out[k] = out[k][ok]
    has, days = has[ok], days[ok]
    n = len(days)
    first_open = np.array([out["open"][i, np.argmax(has[i])] for i in range(n)])
    last_close = np.array([out["close"][i, NCOL - 1 - np.argmax(has[i][::-1])] for i in range(n)])
    gap = np.r_[0.0, first_open[1:] - last_close[:-1]]
    dts = pd.to_datetime(days.astype(str))
    consecutive = np.r_[False, (dts[1:] - dts[:-1]).days == 1]
    adj = np.zeros(n)
    rolls = []
    if n:
        for a, b in roll_windows(int(days[0] // 10000), int(days[-1] // 10000)):
            w = np.where((days >= a) & (days <= b) & consecutive)[0]
            if len(w) == 0:
                continue
            i = w[np.argmax(np.abs(gap[w]))]
            adj[:i] += gap[i]
            rolls.append(int(days[i]))
    for k in ["open", "high", "low", "close"]:
        out[k] = out[k] + adj[:, None]
    C = pd.DataFrame(out["close"]).T.ffill().bfill().T.to_numpy()
    miss = ~has
    for k in ["open", "high", "low"]:
        out[k][miss] = C[miss]
    out["volume"][miss] = 0.0
    return Grid(days, out["open"], out["high"], out["low"], C, out["volume"], has, rolls)


def band_feats(g: Grid) -> dict:
    op = g.O[:, O930]
    mv = np.abs(g.C[:, O930:C1600] / op[:, None] - 1)
    sig = pd.DataFrame(mv).rolling(LOOKBACK).mean().shift(1).to_numpy()
    rc = g.C[:, C1600 - 1]
    pdc = np.r_[np.nan, rc[:-1]]
    tp = (g.H + g.L + g.C) / 3
    v = np.where(g.has, np.maximum(g.V, 1e-9), 1e-9)
    vw = np.full_like(g.C, np.nan)
    cv = np.cumsum(v[:, O930:C1600], axis=1)
    vw[:, O930:C1600] = np.cumsum((v * tp)[:, O930:C1600], axis=1) / cv
    return dict(op=op, sig=sig, pdc=pdc, up=np.fmax(op, pdc), dn=np.fmin(op, pdc), vwap=vw)


# ------------------------------------------------------------------ trades

def _exit(g, d, em, side, S, tgt_r: float = M_TGT, hold: int = HOLD):
    """Bracket + time stop (never past 16:00). Returns (xm, xp, worst_pts, reason)."""
    ep = g.O[d, em]
    stop, tgt = ep - side * K_STOP * S, ep + side * tgt_r * S
    end = min(em + hold, C1600)
    lo = hi = ep

    def worst(xp):
        return (min(lo, xp) - ep) if side > 0 else (ep - max(hi, xp))
    for j in range(em, end):
        o, h, l = g.O[d, j], g.H[d, j], g.L[d, j]
        if j > em and ((side > 0 and o <= stop) or (side < 0 and o >= stop)):
            return j, o, worst(o), "stop"
        if (side > 0 and l <= stop) or (side < 0 and h >= stop):
            return j, stop, worst(stop), "stop"
        if j > em and ((side > 0 and o >= tgt) or (side < 0 and o <= tgt)):
            return j, o, worst(o), "target"
        if (side > 0 and h >= tgt) or (side < 0 and l <= tgt):
            return j, tgt, worst(tgt), "target"
        lo, hi = min(lo, l), max(hi, h)
    xp = g.O[d, end]
    return end, xp, worst(xp), "time"


def day_signals(g: Grid, F: dict, d: int, mult: float = MULT, checks: list = CHECKS,
                tgt_r: float = M_TGT, hold: int = HOLD) -> list[dict]:
    """All trades the rule takes on grid row d (before the day layer).
    The defaults are the core; VXN-loose passes its own mult/checks, long hold its own target/hold/checks."""
    if np.isnan(F["sig"][d, 0]) or np.isnan(F["pdc"][d]):
        return []
    rows, busy = [], -1
    for cmin in checks:
        i = O930 + cmin - 1
        if i < busy:
            continue
        ub = F["up"][d] * (1 + mult * F["sig"][d, cmin - 1])
        lb = F["dn"][d] * (1 - mult * F["sig"][d, cmin - 1])
        px = g.C[d, i]
        side = 1 if px > ub else (-1 if px < lb else 0)
        if not side:
            continue
        em = i + 1
        ep = g.O[d, em]
        lvl = max(ub, F["vwap"][d, i]) if side > 0 else min(lb, F["vwap"][d, i])
        S = max(side * (ep - lvl), 0.25 * F["sig"][d, cmin - 1] * F["op"][d])
        xm, xp, w, why = _exit(g, d, em, side, S, tgt_r, hold)
        rows.append({"em": em, "xm": xm, "dir": side, "pts": side * (xp - ep), "worst_pts": w,
                     "S": S, "reason": why})
        busy = xm
    return rows


def minute_label(col: int) -> str:
    m = (18 * 60 + col) % 1440
    return f"{m // 60:02d}:{m % 60:02d}"


def apply_day(trades: list[dict], small: bool) -> tuple[float, float, list[dict]]:
    """Day layer at the day's size. Returns (pnl, worst running pnl, taken trades)."""
    inst, n = HALF if small else FULL
    mult, comm = INSTR[inst]
    cost = n * (SLIP_PTS * mult + comm)
    cur, worst, taken = 0.0, 0.0, []
    for t in trades:
        if cur <= -DLS or cur >= DPL:
            break
        usd = n * mult * t["pts"] - cost
        worst = min(worst, cur + n * mult * t["worst_pts"] - cost)
        cur += usd
        taken.append({**t, "inst": inst, "qty": n, "usd": usd,
                      "net_pts": t["pts"] - SLIP_PTS - comm / mult, "R": (t["pts"] - SLIP_PTS - comm / mult) / t["S"]})
    return cur, worst, taken


# --------------------------------------------- second setup: core + PDHL
# Prior-day high/low breakout (daytrade-lab `levels|200|NQ`, frozen): the first
# 1-min close beyond yesterday's RTH high (low) between 9:31 and 15:29 ET enters
# at the next open in the break direction, unless the session opened beyond
# that level; stop 0.1 x ATR14, target 0.2 x ATR14 (ATR14 = mean of the prior
# 14 RTH ranges), 15-min time stop; one trade per level per day. It shares one
# account and the day layer with the core; one position at a time (a signal
# that comes while a trade is open is skipped; on a tie the core goes first).
PD_STOP, PD_TGT, PD_HOLD, PD_LAST = 0.1, 0.2, 15, 1290


def level_feats(g: Grid) -> dict:
    rh = g.H[:, O930:C1600].max(axis=1)
    rl = g.L[:, O930:C1600].min(axis=1)
    atr = pd.Series(rh - rl).rolling(14).mean().shift(1).to_numpy()
    return dict(pdh=np.r_[np.nan, rh[:-1]], pdl=np.r_[np.nan, rl[:-1]], atr=atr)


def _bracket(g, d, em, side, stop, tgt, hold):
    """daytrade-lab fut.exit_path: stop first, gaps fill at the open, time stop at
    the open of em+hold."""
    end = min(em + hold, NCOL - 1)
    for j in range(em, end):
        o, h, l = g.O[d, j], g.H[d, j], g.L[d, j]
        if side > 0:
            if j > em and o <= stop:
                return j, o, "stop"
            if l <= stop:
                return j, stop, "stop"
            if j > em and o >= tgt:
                return j, o, "target"
            if h >= tgt:
                return j, tgt, "target"
        else:
            if j > em and o >= stop:
                return j, o, "stop"
            if h >= stop:
                return j, stop, "stop"
            if j > em and o <= tgt:
                return j, o, "target"
            if l <= tgt:
                return j, tgt, "target"
    return end, g.O[d, end], "time"


def pdhl_signals(g: Grid, LF: dict, d: int) -> list[dict]:
    a = LF["atr"][d]
    if np.isnan(a) or np.isnan(LF["pdh"][d]):
        return []
    rows = []
    for lvl, up in ((LF["pdh"][d], True), (LF["pdl"][d], False)):
        if (up and g.O[d, O930] >= lvl) or ((not up) and g.O[d, O930] <= lvl):
            continue
        for i in range(O930 + 1, PD_LAST):
            if (g.C[d, i] > lvl) if up else (g.C[d, i] < lvl):
                break
        else:
            continue
        side = 1 if up else -1
        em = i + 1
        ep = g.O[d, em]
        xm, xp, why = _bracket(g, d, em, side, ep - side * PD_STOP * a, ep + side * PD_TGT * a, PD_HOLD)
        lo = min(g.L[d, em:xm].min() if xm > em else xp, xp)
        hi = max(g.H[d, em:xm].max() if xm > em else xp, xp)
        rows.append({"em": em, "xm": xm, "dir": side, "pts": side * (xp - ep),
                     "worst_pts": (lo - ep) if side > 0 else (ep - hi), "S": PD_STOP * a,
                     "reason": why, "src": "pdhl"})
    return rows


def combo_signals(g: Grid, F: dict, LF: dict, d: int) -> list[dict]:
    core = [{**t, "src": "core"} for t in day_signals(g, F, d)]
    allt = sorted(core + pdhl_signals(g, LF, d), key=lambda t: t["em"])   # stable: core first on ties
    out, busy = [], -1
    for t in allt:
        if t["em"] < busy:
            continue
        out.append(t)
        busy = t["xm"]
    return out


# --------------------------------------------- third setup: VXN-loose
# daytrade-lab Addendum F cell "pct >= 50: L5 1.25x + 15-min" (lab/nqimp/vxn.py,
# vxn_posthoc.py), frozen as tested: the core on normal days; on days when the
# prior-day VXN close is at/above its trailing-252 median, the same rule with a
# 1.25x band (not 1.5x) and checks every 15 min 10:00-15:30 ET (not 30). VXN
# percentile for day t = share of the 252 VXN closes ending at the last VXN date
# strictly before t that are <= that close, x 100. No VXN reading -> normal rule.
# Own account; same exits, day layer, sizing and costs as the core.
VXN_URL = "https://cdn.cboe.com/api/global/us_indices/daily_prices/VXN_History.csv"
VXN_PCT, VXN_WIN = 50.0, 252
LOOSE_MULT, CHECKS15 = 1.25, list(range(30, 361, 15))


def fetch_vxn(url: str = VXN_URL) -> pd.Series | None:
    """Cboe's public VXN daily history (close by date), or None if unavailable."""
    import io
    import urllib.request
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        raw = urllib.request.urlopen(req, timeout=60).read().decode()
        df = pd.read_csv(io.StringIO(raw))
        df["DATE"] = pd.to_datetime(df["DATE"], format="%m/%d/%Y")
        s = df.set_index("DATE")["CLOSE"].astype(float).dropna().sort_index()
        return s if len(s) > VXN_WIN else None
    except Exception as e:          # network, format change, ...
        print(f"VXN fetch failed ({type(e).__name__}); VXN-loose uses the normal rule")
        return None


def vxn_pct(v: pd.Series | None, days: np.ndarray) -> np.ndarray:
    """Per grid day: percentile of the prior-day VXN close in its trailing 252
    closes (lab vxn.vxn_pct). NaN where there is no reading, and where Cboe's
    file does not yet reach the prior NQ session (stale download), so a lagging
    file never stands in for yesterday's close."""
    out = np.full(len(days), np.nan)
    if v is None or not len(days):
        return out
    vd = (v.index.year * 10000 + v.index.month * 100 + v.index.day).to_numpy()
    vals = v.to_numpy()
    pct = np.full(len(vals), np.nan)
    for j in range(VXN_WIN - 1, len(vals)):
        w = vals[j - VXN_WIN + 1:j + 1]
        pct[j] = 100.0 * (w <= vals[j]).mean()
    k = np.searchsorted(vd, days, side="left") - 1
    prev = np.r_[0, days[:-1]]
    ok = (k >= 0) & (vd[-1] >= prev)
    out[ok] = pct[k[ok]]
    return out


def vxn_signals(g: Grid, F: dict, d: int, pct: float) -> tuple[list[dict], str]:
    if np.isnan(pct):
        return day_signals(g, F, d), "normal (no VXN)"
    if pct >= VXN_PCT:
        return day_signals(g, F, d, LOOSE_MULT, CHECKS15), "loose"
    return day_signals(g, F, d), "normal"


# --------------------------------------------- fifth setup: core, long hold
# The core's entries, stop, day layer, sizing and costs, but a 3R target and no
# 30-minute limit: out at the stop, the target or 16:00. On Fed decision days no
# new entry from 13:55 to 14:44 ET. Tested 2026-12-22 on 1 NQ after costs,
# without the Fed pause: 2017-24 $119/trade vs $32 for the core, 2025-26 $155 vs
# $69, but with a 34% win rate and all of the 2025-26 profit after Sep 21, 2026.
# The Fed calendar needs new dates before 2028.
LONG_TGT, LONG_HOLD = 3.0, C1600 - O930
FED_PAUSE = (265, 315)           # minutes after 9:30, entry time
FED_DAYS = frozenset((           # last day of each scheduled meeting with a decision
    20260128, 20260318, 20260429, 20260617, 20260729, 20260916, 20261028, 20261209,
    20270127, 20270317, 20270428, 20270609, 20270728, 20270915, 20271117))


def long_signals(g: Grid, F: dict, d: int) -> list[dict]:
    checks = CHECKS
    if int(g.days[d]) in FED_DAYS:
        checks = [c for c in CHECKS if not FED_PAUSE[0] <= c < FED_PAUSE[1]]
    return day_signals(g, F, d, checks=checks, tgt_r=LONG_TGT, hold=LONG_HOLD)


# --------------------------------------------- sixth setup: long hold on Lucid Flex
# The long-hold trades (Fed pause included) at 2 MNQ, 1 MNQ while the cushion is
# under $1,000, in a simulated Lucid Flex 50K account (FlexAccount below). Two
# extra rules, in the evaluation only: close everything at +$1,500 on the day, and
# the moment the target is met, open profit and costs included. Picked 2026-12-22
# on 2017-24 (daytrade-lab results/propfirms/fit_report.md): 2025-26 passed 50% and
# paid out 30% of the time, but the range includes a loss without the trades after
# Sep 20, 2026. The log starts Dec 21, the first session after the data it was
# picked on.
FLEX_FULL, FLEX_HALF, FLEX_CAP = ("MNQ", 2), ("MNQ", 1), 1_500.0
FLEX_START_AFTER = 20261218


def flex_day(g: Grid, trades: list[dict], d: int, small: bool, room: float, cap: float):
    """Day layer plus the account's own exits, minute by minute. room: the day's P&L
    at which the loss floor is hit; cap: the day's P&L at which everything is closed.
    Both end the day. Within a bar the bad side counts first. Same returns as apply_day."""
    inst, n = FLEX_HALF if small else FLEX_FULL
    mult, comm = INSTR[inst]
    cost = n * (SLIP_PTS * mult + comm)
    cur, worst, taken = 0.0, 0.0, []
    for t in trades:
        if cur <= -DLS or cur >= DPL or cur >= cap:
            break
        em, side, ep = t["em"], t["dir"], g.O[d, t["em"]]

        def eq(px):
            return cur + n * mult * side * (px - ep) - cost
        end, xm, why = eq(ep + side * t["pts"]), t["xm"], t["reason"]
        done = False
        for j in range(em, t["xm"] + (why != "time")):
            o, bad, good = eq(g.O[d, j]), g.L[d, j], g.H[d, j]
            if side < 0:
                bad, good = good, bad
            last = j == t["xm"]
            low = end if last and why == "stop" else eq(bad)
            worst = min(worst, low)
            if low <= room:
                end, xm, why, done = min(room, o) if j > em else room, j, "max loss", True
                break
            if last and why == "stop":
                break
            high = end if last else eq(good)
            if high >= cap:
                end, xm, why, done = max(cap, o) if j > em else cap, j, "day cap", True
                break
        usd = end - cur
        worst, cur = min(worst, end), end
        pts = (usd + cost) / (n * mult)
        net = pts - SLIP_PTS - comm / mult
        taken.append({**t, "xm": xm, "pts": pts, "reason": why, "inst": inst, "qty": n, "usd": usd,
                      "net_pts": net, "R": net / t["S"]})
        if done:
            break
    return cur, worst, taken


# --------------------------------------------- fourth setup: 10 AM model
# daytrade-lab lab/tenam/SPEC3.md cell "V1 band-skip + 1130", frozen as tested.
# It did NOT show an edge in the backtest (2017-24 t = 1.4, negative simulated
# Topstep value); it is logged only to judge it on days nobody has seen.
#   O = the 10:00 open, A = mean 10:00-11:00 range of the prior 14 sessions.
#   * Manipulation: by 10:29 price moves 0.15 A to one side of O without first
#     trading 2 pts (at NQ 21,000, scaled by price) to the other side. A bar that
#     does both ends the day. Trade against it: up = short, down = long.
#   * Confirmation: two 1-min closes on the trade side of O by 10:44.
#   * Entry: limit at O until 10:59, needs a 1-tick trade-through; cancelled if
#     the target prints first.
#   * Stop 0.12 A. Target 3R / 4R / 5R for a score of 0-1 / 2 / 3: +1 the
#     manipulation reached a PD array, +1 a 5-min close beyond O by the
#     confirmation, +1 O on the trade side of the prior session's midpoint.
#   * Flat at 11:30. Stops fill 1 tick worse.
#   * Skipped if the core's 10:00 noise-band signal points the other way.
# Own account; day layer, size step-down and other costs as the core.
TA_MANIP, TA_STOP, TA_TOL, TA_REF = 0.15, 0.12, 2.0, 21_000.0
TA_RR = {0: 3.0, 1: 3.0, 2: 4.0, 3: 5.0}
C0000, C1000, C1030, C1045, C1100, C1130 = 360, 960, 990, 1005, 1020, 1050


def tenam_feats(g: Grid) -> dict:
    r = g.H[:, C1000:C1100].max(axis=1) - g.L[:, C1000:C1100].min(axis=1)
    return dict(A=pd.Series(r).rolling(14).mean().shift(1).to_numpy())


def _pivot_lows(L: np.ndarray, k: int) -> np.ndarray:
    """Bars strictly below the k bars on each side."""
    if len(L) < 2 * k + 1:
        return np.array([], int)
    w = np.lib.stride_tricks.sliding_window_view(L, 2 * k + 1)
    return np.flatnonzero(w[:, k] < np.delete(w, k, axis=1).min(axis=1)) + k


def _support_tops(O, H, L, C, m: int) -> list[float]:
    """Tops of the bullish fair value gaps and order blocks on m-min candles."""
    n = len(H) // m
    o, h = O[:n * m].reshape(n, m)[:, 0], H[:n * m].reshape(n, m).max(axis=1)
    lo, c = L[:n * m].reshape(n, m).min(axis=1), C[:n * m].reshape(n, m)[:, -1]
    out = [lo[b] for b in range(2, n) if h[b - 2] < lo[b]]
    piv, last = _pivot_lows(-h, 2), -1                   # swing highs
    for b in range(1, n):                                 # order block: last down candle before a break of one
        ix = int(np.searchsorted(piv, b - 2))
        if ix == 0 or piv[ix - 1] == last:
            continue
        k = piv[ix - 1]
        if not (c[b] > h[k] and c[b - 1] <= h[k]):
            continue
        last = k
        for q in range(b - 1, max(k - 1, b - 12), -1):
            if c[q] < o[q]:
                out.append(o[q])
                break
    return out


def _pd_array(o, h, l, c, po, ph, pl, pc, ext: float) -> bool:
    """Long view (shorts pass sign-flipped prices, highs and lows swapped): did the
    manipulation low `ext` reach a level below O that existed at 10:00?"""
    O = o[C1000]
    hit = lambda x: ext <= x < O                         # noqa: E731
    if any(hit(x) for x in (o[C0000], o[O930], l[:O930].min(), pl.min(), l[O930:C1000].min())):
        return True
    O2, H2, L2, C2 = (np.r_[a, b[:C1000]] for a, b in ((po, o), (ph, h), (pl, l), (pc, c)))
    piv = _pivot_lows(L2, 3)
    return any(hit(x) for x in L2[piv[piv + 4 <= len(L2)]]) \
        or any(hit(x) for m in (5, 15) for x in _support_tops(O2, H2, L2, C2, m))


def tenam_signals(g: Grid, F: dict, TF: dict, d: int) -> list[dict]:
    A = TF["A"][d]
    if d == 0 or np.isnan(A):
        return []
    O = g.O[d, C1000]
    M, T = TA_MANIP * A, TA_TOL * O / TA_REF
    side, mj, up, dn = 0, None, False, False
    for j in range(C1000, C1030):
        hu, ld = g.H[d, j] >= O + M, g.L[d, j] <= O - M
        ht, lt = g.H[d, j] >= O + T, g.L[d, j] <= O - T
        if (hu and not dn and lt) or (ld and not up and ht):
            return []                                     # one bar touched both sides: order unknown
        if (hu and not dn) or (ld and not up):
            side, mj = (-1 if hu and not dn else 1), j
            break
        up, dn = up or ht, dn or lt
        if up and dn:
            return []
    if not side:
        return []
    closes = [j for j in range(mj, C1045) if side * (g.C[d, j] - O) > 0]
    if len(closes) < 2:
        return []
    cj = closes[1]
    if not np.isnan(F["sig"][d, 29]):
        px = g.C[d, C1000 - 1]
        band = 1 if px > F["up"][d] * (1 + MULT * F["sig"][d, 29]) else \
            (-1 if px < F["dn"][d] * (1 - MULT * F["sig"][d, 29]) else 0)
        if band == -side:
            return []
    # prices seen from the trade side: s*high/low swap for shorts
    hi, lo = (g.H, g.L) if side > 0 else (-g.L, -g.H)
    op, cl, o = side * g.O, side * g.C, side * O
    score = int(_pd_array(op[d], hi[d], lo[d], cl[d], op[d - 1], hi[d - 1], lo[d - 1], cl[d - 1],
                          lo[d, C1000:cj + 1].min())) \
        + int(any(cl[d, b] > o for b in range(C1000 + 4, cj + 1, 5))) \
        + int(o > side * 0.5 * (g.H[d - 1].max() + g.L[d - 1].min()))
    stop, tgt = o - TA_STOP * A, o + TA_RR[score] * TA_STOP * A
    em = None
    for j in range(cj + 1, C1100):
        if hi[d, j] >= tgt:
            return []
        if lo[d, j] <= o - TICK:
            em = j
            break
    if em is None:
        return []
    ep = min(op[d, em], o)
    worst, xm, xp, why = lo[d, em], C1130, op[d, C1130], "time"
    if lo[d, em] <= stop:
        worst, xm, xp, why = np.inf, em, stop - TICK, "stop"
    else:
        for j in range(em + 1, C1130):
            if lo[d, j] <= stop:                          # a gap through the stop fills at the open
                xm, xp, why = j, min(op[d, j], stop) - TICK, "stop"
                break
            if hi[d, j] >= tgt:
                xm, xp, why = j, max(op[d, j], tgt), "target"
                break
            worst = min(worst, lo[d, j])
    return [{"em": em, "xm": xm, "dir": side, "pts": xp - ep, "worst_pts": min(worst, xp, ep) - ep,
             "S": ep - stop, "reason": why}]


# ----------------------------------------------------------------- account

@dataclass
class Account:
    attempt: int = 1
    stage: str = "combine"            # combine | funded
    bal: float = START
    peak: float = START
    best: float = 0.0
    cdays: int = 0
    fbal: float = 0.0
    fpeak: float = 0.0
    fdays: int = 0
    wins: int = 0
    npay: int = 0
    paid: float = 0.0                 # trader's share, all attempts
    fees: float = 0.0                 # all attempts
    passes: int = 0
    last_day: int = 0
    history: list = field(default_factory=list)   # finished attempts

    def floor(self) -> float:
        if self.stage == "combine":
            return min(self.peak - MLL, START)
        return 0.0 if self.npay > 0 else min(self.fpeak - MLL, 0.0)

    def small(self) -> bool:
        cushion = (self.bal if self.stage == "combine" else self.fbal) - self.floor()
        return cushion < STEP_CUSHION

    def _restart(self, why: str, day: int) -> None:
        self.history.append({"attempt": self.attempt, "ended": day, "why": why})
        self.attempt += 1
        self.stage, self.bal, self.peak, self.best, self.cdays = "combine", START, START, 0.0, 0
        self.fbal = self.fpeak = 0.0
        self.fdays = self.wins = self.npay = 0

    def step(self, day: int, pnl: float, worst: float) -> str:
        """One session. Returns a short event string."""
        self.last_day = day
        if self.stage == "combine":
            if self.cdays % MONTH_DAYS == 0:
                self.fees += FEE_MONTH            # a new Combine month starts
            self.cdays += 1
            fl = self.floor()
            if self.bal + worst <= fl:
                self._restart("combine failed (intraday)", day)
                return "combine failed: max loss hit intraday; new attempt next session"
            self.bal += pnl
            if self.bal <= fl:
                self._restart("combine failed", day)
                return "combine failed: max loss hit; new attempt next session"
            self.best = max(self.best, pnl)
            need = max(TARGET, self.best / CONSIST)
            self.peak = max(self.peak, self.bal)
            if self.bal - START >= need:
                self.stage, self.passes = "funded", self.passes + 1
                self.fees += FEE_ACT
                return "COMBINE PASSED: funded account starts next session"
            if self.cdays >= MAX_COMBINE_DAYS:
                self._restart("combine unresolved after 120 days", day)
                return "combine not passed in 120 days; new attempt next session"
            return ""
        # funded
        self.fdays += 1
        fl = self.floor()
        if self.fbal + worst <= fl:
            self._restart("funded account lost (intraday)", day)
            return "funded account lost intraday; new attempt next session"
        self.fbal += pnl
        if self.fbal <= fl:
            self._restart("funded account lost", day)
            return "funded account lost; new attempt next session"
        ev = ""
        if pnl >= WIN_DAY:
            self.wins += 1
        self.fpeak = max(self.fpeak, self.fbal)
        if (self.wins >= WIN_DAYS_NEEDED and self.fbal > 0
                and (self.npay > 0 or self.fbal >= PAYOUT_MIN_BAL)):
            amt = min(PAYOUT_FRAC * self.fbal, PAYOUT_CAP)
            self.fbal -= amt
            self.paid += amt * SPLIT
            self.npay += 1
            self.wins = 0
            ev = f"PAYOUT requested: ${amt:,.0f} (you keep ${amt * SPLIT:,.0f})"
        if self.fdays >= FUNDED_DAYS:
            self._restart("funded 60 days done", day)
            ev = (ev + "; " if ev else "") + "funded window done; new attempt next session"
        return ev


@dataclass
class FlexAccount(Account):
    """Lucid Flex 50K as published 2026-12-22: $3,000 target with the best day at most
    50% of profit, $2,000 end-of-day trailing loss limit that stops at +$100, no time
    limit. Funded: a payout after 5 days of $150+ and a net gain since the last one, half
    the profit up to $2,000 ($500 minimum), 90% kept, five payouts per account. The $105
    price and the +$100 lock come from third-party pages."""
    stage: str = "eval"               # eval | funded
    cycle: float = 0.0                # funded profit since the last payout

    FEE, CONS, LOCK, CAP, MIN, MAX = 105.0, 0.5, 100.0, 2_000.0, 500.0, 5

    def floor(self) -> float:
        if self.stage == "eval":
            return min(self.peak - MLL, START + self.LOCK)
        return self.LOCK if self.npay > 0 else min(self.fpeak - MLL, self.LOCK)

    def small(self) -> bool:
        return (self.bal if self.stage == "eval" else self.fbal) - self.floor() < STEP_CUSHION

    def room(self) -> float:
        """The day's P&L at which the loss floor is hit."""
        return self.floor() - (self.bal if self.stage == "eval" else self.fbal)

    def day_cap(self) -> float:
        """The day's P&L at which everything is closed (evaluation only)."""
        if self.stage != "eval":
            return math.inf
        won = self.bal - START
        need = max(TARGET, self.best / self.CONS) - won
        if need > self.best and need > won * self.CONS / (1 - self.CONS):
            need = math.inf           # one day cannot finish it from here
        return min(FLEX_CAP, need)

    def _restart(self, why: str, day: int) -> None:
        super()._restart(why, day)
        self.stage, self.cycle = "eval", 0.0

    def step(self, day: int, pnl: float, worst: float) -> str:
        self.last_day = day
        fl = self.floor()
        if self.stage == "eval":
            if self.cdays == 0:
                self.fees += self.FEE
            self.cdays += 1
            if self.bal + min(worst, pnl) <= fl:
                self._restart("evaluation failed", day)
                return "evaluation failed: max loss hit; new attempt next session"
            self.bal += pnl
            self.best = max(self.best, pnl)
            self.peak = max(self.peak, self.bal)
            if self.bal - START >= max(TARGET, self.best / self.CONS) - 1e-6:
                self.stage, self.passes = "funded", self.passes + 1
                return "EVALUATION PASSED: funded account starts next session"
            return ""
        self.fdays += 1
        if self.fbal + min(worst, pnl) <= fl:
            self._restart("funded account lost", day)
            return "funded account lost: max loss hit; new attempt next session"
        self.fbal += pnl
        self.cycle += pnl
        self.fpeak = max(self.fpeak, self.fbal)
        self.wins += pnl >= WIN_DAY
        amt = min(PAYOUT_FRAC * self.fbal, self.CAP)
        if self.wins < WIN_DAYS_NEEDED or self.cycle <= 0 or amt < self.MIN:
            return ""
        self.fbal -= amt
        self.paid += amt * SPLIT
        self.npay += 1
        self.wins, self.cycle = 0, 0.0
        ev = f"PAYOUT requested: ${amt:,.0f} (you keep ${amt * SPLIT:,.0f})"
        if self.npay >= self.MAX:
            self._restart("five payouts taken", day)
            ev += "; five payouts taken, new attempt next session"
        return ev


# ---------------------------------------------------------------- the log

LOG_DIR = os.path.join("data", "nq_forward")
STATE = os.path.join(LOG_DIR, "state.json")
TRADES = os.path.join(LOG_DIR, "trades.csv")
DAYS = os.path.join(LOG_DIR, "days.csv")
NOTE = os.path.join("vault", "Data", "NQ Forward Log.md")
TRADE_COLS = ["day", "attempt", "stage", "entry_et", "exit_et", "dir", "reason", "inst", "qty",
              "net_pts", "R", "usd"]
PD_DIR = os.path.join(LOG_DIR, "pdhl")
VX_DIR = os.path.join(LOG_DIR, "vxn")
TA_DIR = os.path.join(LOG_DIR, "tenam")
LH_DIR = os.path.join(LOG_DIR, "long")
FX_DIR = os.path.join(LOG_DIR, "flex")
DAY_COLS = ["day", "attempt", "stage", "size", "trades", "pnl_usd", "worst_usd", "balance", "event"]
SETUPS = {   # name: (state, trades, days, trade columns, label, day columns)
    "core": (STATE, TRADES, DAYS, TRADE_COLS, "Core: noise-boundary setup", DAY_COLS),
    "pdhl": (os.path.join(PD_DIR, "state.json"), os.path.join(PD_DIR, "trades.csv"),
             os.path.join(PD_DIR, "days.csv"), TRADE_COLS + ["src"],
             "Core + prior-day high/low breakout (lead, exploratory)", DAY_COLS),
    "vxn": (os.path.join(VX_DIR, "state.json"), os.path.join(VX_DIR, "trades.csv"),
            os.path.join(VX_DIR, "days.csv"), TRADE_COLS,
            "VXN-loose: core, looser (1.25x band, 15-min checks) when VXN >= its 1-year median (exploratory)",
            DAY_COLS + ["rule", "vxn_pct"]),
    "tenam": (os.path.join(TA_DIR, "state.json"), os.path.join(TA_DIR, "trades.csv"),
              os.path.join(TA_DIR, "days.csv"), TRADE_COLS,
              "10 AM model, 10:00-11:30 (exploratory, no edge in the backtest)", DAY_COLS),
    "long": (os.path.join(LH_DIR, "state.json"), os.path.join(LH_DIR, "trades.csv"),
             os.path.join(LH_DIR, "days.csv"), TRADE_COLS,
             "Long hold: core entries, 3R target, held to the stop, target or 16:00 (exploratory)", DAY_COLS),
    "flex": (os.path.join(FX_DIR, "state.json"), os.path.join(FX_DIR, "trades.csv"),
             os.path.join(FX_DIR, "days.csv"), TRADE_COLS,
             "Long hold on Lucid Flex: 2 MNQ, evaluation days closed at +$1,500 or at the target (exploratory)",
             DAY_COLS),
}


def load_state(path: str = STATE, cls: type = Account) -> Account:
    if os.path.exists(path):
        d = json.load(open(path))
        return cls(**d)
    return cls()


def size_label(setup: str, small: bool) -> str:
    if setup == "flex":
        return "1 MNQ" if small else "2 MNQ"
    return "5 MNQ" if small else "1 NQ"


def process(g: Grid, acct: Account, after: int, until: int | None = None, setup: str = "core",
            vxn: pd.Series | None = None):
    """Run every complete session with day > after (and <= until). Returns
    (trade rows, day rows). vxn: Cboe VXN closes, used by the "vxn" setup only."""
    F = band_feats(g)
    VP = vxn_pct(vxn, g.days) if setup == "vxn" else None
    LF, TF = level_feats(g), tenam_feats(g)
    trades, days = [], []
    for d in range(len(g.days)):
        day = int(g.days[d])
        if day <= after or (until and day > until):
            continue
        if np.isnan(F["sig"][d, 0]) or np.isnan(F["pdc"][d]):
            continue                                  # not enough lookback
        small = acct.small()
        stage, attempt = acct.stage, acct.attempt
        extra = {}
        if setup == "core":
            sig = day_signals(g, F, d)
        elif setup == "pdhl":
            sig = combo_signals(g, F, LF, d)
        elif setup == "tenam":
            sig = tenam_signals(g, F, TF, d)
        elif setup in ("long", "flex"):
            sig = long_signals(g, F, d)
        else:
            sig, rule = vxn_signals(g, F, d, VP[d])
            extra = {"rule": rule, "vxn_pct": "" if np.isnan(VP[d]) else round(float(VP[d]), 1)}
        if setup == "flex":
            pnl, worst, taken = flex_day(g, sig, d, small, acct.room(), acct.day_cap())
        else:
            pnl, worst, taken = apply_day(sig, small)
        ev = acct.step(day, pnl, worst)
        if extra.get("rule") == "normal (no VXN)":
            ev = "no VXN, used normal rule" + ("; " + ev if ev else "")
        for t in taken:
            trades.append({"day": day, "attempt": attempt, "stage": stage, "entry_et": minute_label(t["em"]),
                           "exit_et": minute_label(t["xm"]), "dir": "long" if t["dir"] > 0 else "short",
                           "reason": t["reason"], "inst": t["inst"], "qty": t["qty"],
                           "net_pts": round(t["net_pts"], 2), "R": round(t["R"], 3), "usd": round(t["usd"], 2),
                           **({"src": t["src"]} if setup == "pdhl" else {})})
        bal = acct.fbal if acct.stage == "funded" else acct.bal - START
        days.append({"day": day, "attempt": attempt, "stage": stage, "size": size_label(setup, small),
                     "trades": len(taken), "pnl_usd": round(pnl, 2), "worst_usd": round(worst, 2),
                     "balance": round(bal, 2), "event": ev, **extra})
    return trades, days


def _append(path, rows, cols):
    if not rows:
        return
    df = pd.DataFrame(rows, columns=cols)
    new = not os.path.exists(path)
    df.to_csv(path, mode="a", header=new, index=False)


def _section(name: str, acct: Account) -> list[str]:
    _, tp, dp, cols, label, dcols = SETUPS[name]
    td = pd.read_csv(tp) if os.path.exists(tp) else pd.DataFrame(columns=cols)
    dd = pd.read_csv(dp) if os.path.exists(dp) else pd.DataFrame(columns=dcols)
    lines = [f"## {label}", "",
             f"### Account ({'Lucid Flex' if name == 'flex' else 'Topstep'} 50K model)",
             f"- Attempt {acct.attempt}, stage **{acct.stage}**"
             + (f", {acct.stage.capitalize()} P&L ${acct.bal - START:,.0f}, day {acct.cdays}" if acct.stage != "funded"
                else f", funded balance ${acct.fbal:,.0f}, day {acct.fdays}, payouts {acct.npay}"),
             f"- Passes so far: {acct.passes}. Fees paid: ${acct.fees:,.0f}. Payouts kept: ${acct.paid:,.0f}. "
             f"**Net: ${acct.paid - acct.fees:,.0f}**",
             f"- Size next session: {size_label(name, acct.small())}{' (near drawdown)' if acct.small() else ''}",
             ""]
    if len(td):
        w = (td["usd"] > 0).mean() * 100
        lines += ["### Trades so far",
                  f"- {len(td)} trades on {td['day'].nunique()} days of {len(dd)} sessions; win rate {w:.0f}%; "
                  f"avg {td['net_pts'].mean():+.1f} pts; avg R {td['R'].mean():+.2f}; total ${td['usd'].sum():,.0f}"]
        if "src" in td:
            for src, x in td.groupby("src"):
                lines.append(f"- {src}: {len(x)} trades, win rate {(x['usd'] > 0).mean() * 100:.0f}%, total ${x['usd'].sum():,.0f}")
        lines.append("")
    vx = "rule" in dd
    if vx and len(dd):
        lines += [f"- Rule used: {(dd['rule'] == 'loose').sum()} loose days, "
                  f"{(dd['rule'] != 'loose').sum()} normal days", ""]
    lines += ["### Last 15 sessions", "",
              "| Day | Stage | Size |" + (" Rule | VXN pct |" if vx else "") + " Trades | P&L | Event |",
              "|---|---|---|" + ("---|---|" if vx else "") + "---|---|---|"]
    for r in dd.tail(15).iloc[::-1].itertuples():
        ev = r.event if isinstance(r.event, str) else ""
        rv = ""
        if vx:
            p = "" if pd.isna(r.vxn_pct) or r.vxn_pct == "" else f"{float(r.vxn_pct):.0f}"
            rv = f" {r.rule} | {p} |"
        lines.append(f"| {r.day} | {r.stage} | {r.size} |{rv} {r.trades} | ${r.pnl_usd:,.0f} | {ev} |")
    return lines + [""]


def write_note(accts: dict) -> None:
    lines = ["---", "tags: [data, nq, forward-test]", "---", "# NQ Forward Log",
             "",
             "Paper only: what the frozen NQ setups from daytrade-lab would have done each session on "
             "real NQ futures, each with its own simulated prop account (Topstep, or Lucid Flex where it says so). Updated by the `nq-forward` "
             "workflow after each close. Nothing is traded.",
             ""]
    for name, acct in accts.items():
        lines += _section(name, acct)
    lines += ["Rules, costs and account rules: `src/lcr/nqfwd.py`. Raw logs: `data/nq_forward/` "
              "(core), `data/nq_forward/pdhl/` (core + prior-day breakout), `data/nq_forward/vxn/` "
              "(VXN-loose; VXN daily close from Cboe's public history), `data/nq_forward/tenam/` "
              "(10 AM model), `data/nq_forward/long/` (long hold) and `data/nq_forward/flex/` "
              "(long hold on Lucid Flex)."]
    os.makedirs(os.path.dirname(NOTE), exist_ok=True)
    with open(NOTE, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def fetch_bars(days_back: int = 45) -> pd.DataFrame:
    from lse import LSE
    if not os.environ.get("LSE_API_KEY"):
        sys.exit("LSE_API_KEY is not set")
    c = LSE(timeout=120)
    end = datetime.now(timezone.utc) + timedelta(minutes=1)
    start = end - timedelta(days=days_back)
    rows, cur = [], start
    while cur < end:                    # a few chunks keep each call well under the limit
        nxt = min(cur + timedelta(days=10), end)
        rows += c.candles("NASDAQ100", "1m", start=cur.strftime("%Y-%m-%d %H:%M:%S"),
                          end=nxt.strftime("%Y-%m-%d %H:%M:%S"), limit=100_000, market="futures")
        cur = nxt
    df = pd.DataFrame(rows)
    df.index = pd.to_datetime(df["timestamp"], utc=True)
    df = df[["open", "high", "low", "close", "volume"]].astype(float)
    return df[~df.index.duplicated(keep="last")].sort_index()


def last_complete(g: Grid, now_et: pd.Timestamp) -> int:
    """Newest session that can be logged: over (today only after 16:05 ET) and with the feed
    caught up to the close. build_grid accepts a day from 300 bars on and fills the rest with
    the last price, so a half-arrived day would otherwise be logged for good with wrong exits."""
    day, today = int(g.days[-1]), int(now_et.strftime("%Y%m%d"))
    over = day < today or now_et.hour * 60 + now_et.minute >= 16 * 60 + 5
    if over and g.has[-1, C1600:].any():
        return day
    return int(g.days[-2]) if len(g.days) > 1 else 0


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start-after", type=int, default=0,
                    help="first run only: log sessions after this yyyymmdd (default: only the latest session)")
    a = ap.parse_args(argv)
    os.makedirs(PD_DIR, exist_ok=True)
    os.makedirs(VX_DIR, exist_ok=True)
    os.makedirs(TA_DIR, exist_ok=True)
    os.makedirs(LH_DIR, exist_ok=True)
    os.makedirs(FX_DIR, exist_ok=True)
    g = build_grid(fetch_bars())
    if not len(g.days):
        print("no complete sessions in the pulled bars")
        return
    until = last_complete(g, pd.Timestamp.now(tz=ET))
    last = int(np.flatnonzero(g.has[-1])[-1])
    print(f"feed ends {int(g.days[-1])} {minute_label(last)} ET; logging sessions through {until}")
    vxn = fetch_vxn()
    accts = {}
    for name, (sp, tp, dp, cols, _, dcols) in SETUPS.items():
        acct = load_state(sp, FlexAccount if name == "flex" else Account)
        after = acct.last_day or a.start_after or (FLEX_START_AFTER if name == "flex" else 0)
        if not after and name != "core" and os.path.exists(DAYS):
            # a setup added later starts on the core log's first session, so all logs line up
            first = int(pd.read_csv(DAYS)["day"].min())
            after = int(g.days[g.days < first][-1]) if (g.days < first).any() else 0
        if not after:
            after = int(g.days[g.days < until][-1]) if (g.days < until).any() else 0
        trades, days = process(g, acct, after, until, setup=name, vxn=vxn)
        _append(tp, trades, cols)
        _append(dp, days, dcols)
        with open(sp, "w") as f:
            json.dump(asdict(acct), f, indent=1)
        accts[name] = acct
        # public log: no prices
        print(f"{name}: sessions logged {len(days)}, trades {len(trades)}, attempt {acct.attempt} ({acct.stage})")
    write_note(accts)

if __name__ == "__main__":
    main()
