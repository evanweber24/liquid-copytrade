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

def _exit(g, d, em, side, S):
    """Bracket + 30-min time stop. Returns (xm, xp, worst_pts, reason)."""
    ep = g.O[d, em]
    stop, tgt = ep - side * K_STOP * S, ep + side * M_TGT * S
    end = min(em + HOLD, C1600)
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
    xm = min(em + HOLD, NCOL - 1)
    xp = g.O[d, xm]
    return xm, xp, worst(xp), "time"


def day_signals(g: Grid, F: dict, d: int) -> list[dict]:
    """All trades the rule takes on grid row d (before the day layer)."""
    if np.isnan(F["sig"][d, 0]) or np.isnan(F["pdc"][d]):
        return []
    rows, busy = [], -1
    for cmin in CHECKS:
        i = O930 + cmin - 1
        if i < busy:
            continue
        ub = F["up"][d] * (1 + MULT * F["sig"][d, cmin - 1])
        lb = F["dn"][d] * (1 - MULT * F["sig"][d, cmin - 1])
        px = g.C[d, i]
        side = 1 if px > ub else (-1 if px < lb else 0)
        if not side:
            continue
        em = i + 1
        ep = g.O[d, em]
        lvl = max(ub, F["vwap"][d, i]) if side > 0 else min(lb, F["vwap"][d, i])
        S = max(side * (ep - lvl), 0.25 * F["sig"][d, cmin - 1] * F["op"][d])
        xm, xp, w, why = _exit(g, d, em, side, S)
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


# ---------------------------------------------------------------- the log

LOG_DIR = os.path.join("data", "nq_forward")
STATE = os.path.join(LOG_DIR, "state.json")
TRADES = os.path.join(LOG_DIR, "trades.csv")
DAYS = os.path.join(LOG_DIR, "days.csv")
NOTE = os.path.join("vault", "Data", "NQ Forward Log.md")
TRADE_COLS = ["day", "attempt", "stage", "entry_et", "exit_et", "dir", "reason", "inst", "qty",
              "net_pts", "R", "usd"]
PD_DIR = os.path.join(LOG_DIR, "pdhl")
SETUPS = {   # name: (state, trades, days, trade columns, label)
    "core": (STATE, TRADES, DAYS, TRADE_COLS, "Core: noise-boundary setup"),
    "pdhl": (os.path.join(PD_DIR, "state.json"), os.path.join(PD_DIR, "trades.csv"),
             os.path.join(PD_DIR, "days.csv"), TRADE_COLS + ["src"],
             "Core + prior-day high/low breakout (lead, exploratory)"),
}
DAY_COLS = ["day", "attempt", "stage", "size", "trades", "pnl_usd", "worst_usd", "balance", "event"]


def load_state(path: str = STATE) -> Account:
    if os.path.exists(path):
        d = json.load(open(path))
        return Account(**d)
    return Account()


def process(g: Grid, acct: Account, after: int, until: int | None = None, setup: str = "core"):
    """Run every complete session with day > after (and <= until). Returns
    (trade rows, day rows)."""
    F = band_feats(g)
    LF = level_feats(g)
    trades, days = [], []
    for d in range(len(g.days)):
        day = int(g.days[d])
        if day <= after or (until and day > until):
            continue
        if np.isnan(F["sig"][d, 0]) or np.isnan(F["pdc"][d]):
            continue                                  # not enough lookback
        small = acct.small()
        stage, attempt = acct.stage, acct.attempt
        sig = day_signals(g, F, d) if setup == "core" else combo_signals(g, F, LF, d)
        pnl, worst, taken = apply_day(sig, small)
        ev = acct.step(day, pnl, worst)
        for t in taken:
            trades.append({"day": day, "attempt": attempt, "stage": stage, "entry_et": minute_label(t["em"]),
                           "exit_et": minute_label(t["xm"]), "dir": "long" if t["dir"] > 0 else "short",
                           "reason": t["reason"], "inst": t["inst"], "qty": t["qty"],
                           "net_pts": round(t["net_pts"], 2), "R": round(t["R"], 3), "usd": round(t["usd"], 2),
                           **({"src": t["src"]} if setup != "core" else {})})
        bal = (acct.bal - START) if acct.stage == "combine" else acct.fbal
        days.append({"day": day, "attempt": attempt, "stage": stage, "size": "5 MNQ" if small else "1 NQ",
                     "trades": len(taken), "pnl_usd": round(pnl, 2), "worst_usd": round(worst, 2),
                     "balance": round(bal, 2), "event": ev})
    return trades, days


def _append(path, rows, cols):
    if not rows:
        return
    df = pd.DataFrame(rows, columns=cols)
    new = not os.path.exists(path)
    df.to_csv(path, mode="a", header=new, index=False)


def _section(name: str, acct: Account) -> list[str]:
    _, tp, dp, cols, label = SETUPS[name]
    td = pd.read_csv(tp) if os.path.exists(tp) else pd.DataFrame(columns=cols)
    dd = pd.read_csv(dp) if os.path.exists(dp) else pd.DataFrame(columns=DAY_COLS)
    lines = [f"## {label}", "",
             "### Account (Topstep 50K model)",
             f"- Attempt {acct.attempt}, stage **{acct.stage}**"
             + (f", Combine P&L ${acct.bal - START:,.0f}, day {acct.cdays}" if acct.stage == "combine"
                else f", funded balance ${acct.fbal:,.0f}, day {acct.fdays}, payouts {acct.npay}"),
             f"- Passes so far: {acct.passes}. Fees paid: ${acct.fees:,.0f}. Payouts kept: ${acct.paid:,.0f}. "
             f"**Net: ${acct.paid - acct.fees:,.0f}**",
             f"- Size next session: {'5 MNQ (near drawdown)' if acct.small() else '1 NQ'}",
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
    lines += ["### Last 15 sessions", "", "| Day | Stage | Size | Trades | P&L | Event |", "|---|---|---|---|---|---|"]
    for r in dd.tail(15).iloc[::-1].itertuples():
        ev = r.event if isinstance(r.event, str) else ""
        lines.append(f"| {r.day} | {r.stage} | {r.size} | {r.trades} | ${r.pnl_usd:,.0f} | {ev} |")
    return lines + [""]


def write_note(accts: dict) -> None:
    lines = ["---", "tags: [data, nq, forward-test]", "---", "# NQ Forward Log",
             "",
             "Paper only: what the frozen NQ setups from daytrade-lab would have done each session on "
             "real NQ futures, each with its own simulated Topstep account. Updated by the `nq-forward` "
             "workflow after each close. Nothing is traded.",
             ""]
    for name, acct in accts.items():
        lines += _section(name, acct)
    lines += ["Rules, costs and account rules: `src/lcr/nqfwd.py`. Raw logs: `data/nq_forward/` "
              "(core) and `data/nq_forward/pdhl/` (core + prior-day breakout)."]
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


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start-after", type=int, default=0,
                    help="first run only: log sessions after this yyyymmdd (default: only the latest session)")
    a = ap.parse_args(argv)
    os.makedirs(PD_DIR, exist_ok=True)
    g = build_grid(fetch_bars())
    if not len(g.days):
        print("no complete sessions in the pulled bars")
        return
    # the session is complete once its 16:00 bar is in; today's session only after 16:00 ET
    now_et = pd.Timestamp.now(tz=ET)
    today = int(now_et.strftime("%Y%m%d"))
    until = int(g.days[-1]) if (int(g.days[-1]) < today or now_et.hour * 60 + now_et.minute >= 16 * 60 + 5) \
        else int(g.days[-2]) if len(g.days) > 1 else 0
    accts = {}
    for name, (sp, tp, dp, cols, _) in SETUPS.items():
        acct = load_state(sp)
        after = acct.last_day or a.start_after
        if not after:
            after = int(g.days[g.days < until][-1]) if (g.days < until).any() else 0
        trades, days = process(g, acct, after, until, setup=name)
        _append(tp, trades, cols)
        _append(dp, days, DAY_COLS)
        with open(sp, "w") as f:
            json.dump(asdict(acct), f, indent=1)
        accts[name] = acct
        # public log: no prices
        print(f"{name}: sessions logged {len(days)}, trades {len(trades)}, attempt {acct.attempt} ({acct.stage})")
    write_note(accts)

if __name__ == "__main__":
    main()
