"""Orochi-style auction-market view for index futures (display only, no trading).

Our own version of the ideas in the Orochi Trading TradingView bundle:
market profile (TPO + volume), key levels, a VWAP suite and estimated volume
delta / relative volume. Input is 1-minute OHLCV bars (UTC index); output is a
plain dict the phone page draws.

Session rules (CME equity index futures, US Eastern time):
- a trading day runs 18:00 ET the evening before to 17:00 ET; it is named by
  the date it ends on (18:00 Sunday belongs to Monday)
- RTH is 09:30-16:00 ET, the initial balance (IB) is 09:30-10:30 ET
- TPO periods are 30 minutes, lettered A, B, C... from 09:30
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

ET = "America/New_York"
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


@dataclass(frozen=True)
class Spec:
    tick: float          # price increment
    row: float           # profile row size (price units)


SPECS = {"NQ": Spec(0.25, 5.0), "ES": Spec(0.25, 1.0)}


def spec_for(root: str, price: float) -> Spec:
    if root in SPECS:
        return SPECS[root]
    # Unknown instrument (for example the QQQ/SPY fallback): ~0.05% rows.
    row = 10 ** math.floor(math.log10(max(price * 0.0005, 1e-6)))
    for m in (1, 2, 5, 10):
        if row * m >= price * 0.0004:
            row *= m
            break
    return Spec(0.01, row)


# ---------------------------------------------------------------- sessions

def add_sessions(df: pd.DataFrame) -> pd.DataFrame:
    """Tag each 1-min bar with its trading day and session flags."""
    out = df.copy()
    et = out.index.tz_convert(ET)
    out["et"] = et
    # 18:00 ET + 6h = midnight of the trading day it belongs to.
    out["day"] = (et + pd.Timedelta(hours=6)).normalize().tz_localize(None)
    mins = et.hour * 60 + et.minute
    out["rth"] = (mins >= 570) & (mins < 960)
    out["ib"] = (mins >= 570) & (mins < 630)
    out["tpo"] = np.where(out["rth"], (mins - 570) // 30, -1)
    # trading-week key: Monday of the trading day's week
    d = out["day"]
    out["week"] = d - pd.to_timedelta(d.dt.weekday, unit="D")
    out["month"] = d.dt.to_period("M").astype(str)
    out["year"] = d.dt.year
    return out


# ------------------------------------------------------------- profiles

def _row(price, row):
    return np.floor(np.asarray(price) / row + 1e-9) * row


def profile(bars: pd.DataFrame, row: float, by_tpo: bool = True) -> dict | None:
    """Market profile of a set of 1-min bars.

    TPO count per row = number of 30-min periods that traded there; volume per
    row spreads each bar's volume evenly over the rows it covered.
    """
    if bars.empty:
        return None
    lo_all = _row(bars["low"].min(), row)
    hi_all = _row(bars["high"].max(), row)
    n = int(round((hi_all - lo_all) / row)) + 1
    prices = lo_all + np.arange(n) * row
    vol = np.zeros(n)
    tpo_sets = [set() for _ in range(n)]
    lows = np.round((_row(bars["low"].values, row) - lo_all) / row).astype(int)
    highs = np.round((_row(bars["high"].values, row) - lo_all) / row).astype(int)
    periods = bars["tpo"].values if "tpo" in bars else np.zeros(len(bars), int)
    for lo, hi, v, p in zip(lows, highs, bars["volume"].values, periods):
        k = hi - lo + 1
        vol[lo:hi + 1] += v / k
        for i in range(lo, hi + 1):
            tpo_sets[i].add(int(p))
    tpo = np.array([len(s) for s in tpo_sets])
    letters = ["".join(LETTERS[p % 26] for p in sorted(s) if p >= 0) for s in tpo_sets]
    weight = tpo if by_tpo and tpo.sum() > 0 else vol
    poc_i = _poc_index(weight)
    va_lo, va_hi = value_area(weight, poc_i)
    vpoc_i = _poc_index(vol)
    return {
        "row": row,
        "prices": prices.round(4).tolist(),
        "tpo": tpo.tolist(),
        "vol": vol.round(1).tolist(),
        "letters": letters,
        "poc": float(prices[poc_i]),
        "vpoc": float(prices[vpoc_i]),
        "val": float(prices[va_lo]),
        "vah": float(prices[va_hi] + row),
        "high": float(bars["high"].max()),
        "low": float(bars["low"].min()),
    }


def _poc_index(w: np.ndarray) -> int:
    """Row with most weight; ties go to the one nearest the middle."""
    m = w.max()
    idx = np.flatnonzero(w == m)
    mid = (len(w) - 1) / 2
    return int(idx[np.argmin(np.abs(idx - mid))])


def value_area(w: np.ndarray, poc: int, share: float = 0.70) -> tuple[int, int]:
    """Classic value area: grow out from the POC, two rows at a time, toward
    the side with more weight, until 70% of the total is inside."""
    total = w.sum()
    lo = hi = poc
    inside = w[poc]
    n = len(w)
    while inside < share * total and (lo > 0 or hi < n - 1):
        up = w[hi + 1:hi + 3].sum() if hi < n - 1 else -1
        dn = w[max(lo - 2, 0):lo].sum() if lo > 0 else -1
        if up >= dn:
            step = min(2, n - 1 - hi)
            inside += w[hi + 1:hi + 1 + step].sum()
            hi += step
        else:
            step = min(2, lo)
            inside += w[lo - step:lo].sum()
            lo -= step
    return lo, hi


def structure(p: dict) -> dict:
    """Single prints, poor high/low and excess tails of an RTH TPO profile."""
    tpo = np.array(p["tpo"])
    prices = np.array(p["prices"])
    row = p["row"]
    n = len(tpo)
    out = {"poor_high": False, "poor_low": False, "excess_high": 0, "excess_low": 0, "singles": []}
    if n < 3:
        return out
    # tails: single-TPO rows at the very top / bottom
    top = 0
    while top < n and tpo[n - 1 - top] == 1:
        top += 1
    bot = 0
    while bot < n and tpo[bot] == 1:
        bot += 1
    out["excess_high"] = top if top >= 2 else 0
    out["excess_low"] = bot if bot >= 2 else 0
    out["poor_high"] = bool(tpo[-1] >= 2)
    out["poor_low"] = bool(tpo[0] >= 2)
    # single prints inside the body (not the tails): runs of 1-TPO rows
    i = bot
    while i < n - top:
        if tpo[i] == 1:
            j = i
            while j + 1 < n - top and tpo[j + 1] == 1:
                j += 1
            out["singles"].append([float(prices[i]), float(prices[j] + row)])
            i = j + 1
        else:
            i += 1
    return out


# ----------------------------------------------------------------- VWAP

def anchored_vwap(bars: pd.DataFrame, key: pd.Series) -> pd.DataFrame:
    """VWAP and volume-weighted standard deviation, reset whenever key changes."""
    tp = (bars["high"] + bars["low"] + bars["close"]) / 3
    v = bars["volume"].clip(lower=0)
    g = key.values
    pv = (tp * v).groupby(g).cumsum()
    vv = v.groupby(g).cumsum()
    p2v = (tp * tp * v).groupby(g).cumsum()
    vw = pv / vv.replace(0, np.nan)
    var = (p2v / vv.replace(0, np.nan) - vw * vw).clip(lower=0)
    return pd.DataFrame({"vwap": vw, "sd": np.sqrt(var)}, index=bars.index).ffill()


def rolling_vwap(bars: pd.DataFrame, days: int, now: pd.Timestamp) -> float | None:
    w = bars[bars.index > now - pd.Timedelta(days=days)]
    if w.empty or w["volume"].sum() <= 0:
        return None
    tp = (w["high"] + w["low"] + w["close"]) / 3
    return float((tp * w["volume"]).sum() / w["volume"].sum())


# -------------------------------------------------------- delta & RVOL

def est_delta(bars: pd.DataFrame) -> pd.Series:
    """Estimated buy-minus-sell volume from where each bar closed in its range
    (close at the high = all buying). Real delta needs trade-side data."""
    rng = (bars["high"] - bars["low"]).replace(0, np.nan)
    frac = ((2 * bars["close"] - bars["high"] - bars["low"]) / rng).fillna(0.0)
    flat = bars["high"] == bars["low"]
    frac[flat] = np.sign(bars["close"] - bars["open"])[flat]
    return bars["volume"] * frac


def five_min(bars: pd.DataFrame) -> pd.DataFrame:
    agg = bars.resample("5min", label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum", "delta": "sum"})
    return agg.dropna(subset=["open"])


def rvol_z(b5: pd.DataFrame, lookback: int = 10) -> pd.Series:
    """Volume z-score versus the same 5-min slot of the prior sessions."""
    et = b5.index.tz_convert(ET)
    slot = et.hour * 60 + et.minute
    vol = np.log1p(b5["volume"])
    z = pd.Series(np.nan, index=b5.index)
    for s in np.unique(slot):
        m = slot == s
        x = vol[m]
        mu = x.shift(1).rolling(lookback, min_periods=3).mean()
        sd = x.shift(1).rolling(lookback, min_periods=3).std()
        z[m] = (x - mu) / sd.replace(0, np.nan)
    return z


def tier(z: float) -> int:
    if z is None or not np.isfinite(z):
        return 0
    return 3 if z >= 4 else 2 if z >= 3 else 1 if z >= 2 else 0


# ---------------------------------------------------------------- levels

def _first(x: pd.Series):
    return float(x.iloc[0]) if len(x) else None


def build(root: str, bars1m: pd.DataFrame, daily: pd.DataFrame | None = None,
          now: pd.Timestamp | None = None, show_days: int = 3) -> dict:
    """Everything the phone page needs for one instrument."""
    b = bars1m.sort_index()
    b = b[~b.index.duplicated(keep="last")]
    b = add_sessions(b)
    b["delta"] = est_delta(b)
    now = now or b.index[-1]
    last = float(b["close"].iloc[-1])
    spec = spec_for(root, last)
    row = spec.row

    days = sorted(b["day"].unique())
    today = days[-1]
    tb = b[b["day"] == today]
    t_rth = tb[tb["rth"]]
    rth_days = [d for d in days if b.loc[(b["day"] == d) & b["rth"]].shape[0] >= 60]
    prior_rth_days = [d for d in rth_days if d < today]
    pday = prior_rth_days[-1] if prior_rth_days else None
    pb = b[(b["day"] == pday) & b["rth"]] if pday is not None else b.iloc[0:0]

    levels: list[dict] = []

    def lvl(name, price, kind, note=""):
        if price is not None and np.isfinite(price):
            levels.append({"name": name, "price": round(float(price), 4), "kind": kind, "note": note})

    # --- today
    lvl("Globex open", _first(tb["open"]), "open")
    on = tb[tb["et"].dt.hour * 60 + tb["et"].dt.minute < 570]
    if not on.empty:
        lvl("ON high", on["high"].max(), "range")
        lvl("ON low", on["low"].min(), "range")
    if not t_rth.empty:
        lvl("RTH open", _first(t_rth["open"]), "open")
        ib = t_rth[t_rth["ib"]]
        if not ib.empty:
            lvl("IB high", ib["high"].max(), "ib")
            lvl("IB low", ib["low"].min(), "ib")
    # --- prior day (RTH)
    prof_prev = None
    if not pb.empty:
        lvl("Prior high", pb["high"].max(), "prior")
        lvl("Prior low", pb["low"].min(), "prior")
        lvl("Prior mid", (pb["high"].max() + pb["low"].min()) / 2, "prior")
        lvl("Prior close", float(pb["close"].iloc[-1]), "prior")
        prof_prev = profile(pb, row)
        lvl("Prior POC", prof_prev["poc"], "prior")
        lvl("Prior VAH", prof_prev["vah"], "prior")
        lvl("Prior VAL", prof_prev["val"], "prior")
    # --- week / month / year
    wk = b["week"].iloc[-1]
    tw = b[b["week"] == wk]
    lvl("Week open", _first(tw["open"]), "open")
    pw = b[b["week"] < wk]
    if not pw.empty:
        lw = pw[pw["week"] == pw["week"].max()]
        lvl("Prior week high", lw["high"].max(), "prior")
        lvl("Prior week low", lw["low"].min(), "prior")
    mo = b["month"].iloc[-1]
    tm = b[b["month"] == mo]
    if len(tm) and tm["day"].iloc[0] == tm["day"].min() and b["day"].min() < tm["day"].min():
        lvl("Month open", _first(tm["open"]), "open")
    if daily is not None and not daily.empty:
        d = daily.sort_index()
        if d.index.tz is not None:
            d.index = d.index.tz_convert(ET).tz_localize(None)
        yr = d[d.index.year == now.tz_convert(ET).year]
        if len(yr):
            lvl("Year open", float(yr["open"].iloc[0]), "open")
        pm = d[d.index.to_period("M") < now.tz_convert(ET).tz_localize(None).to_period("M")]
        if len(pm):
            last_m = pm[pm.index.to_period("M") == pm.index.to_period("M").max()]
            lvl("Prior month high", last_m["high"].max(), "prior")
            lvl("Prior month low", last_m["low"].min(), "prior")

    # --- naked POCs and naked RTH opens (last 10 sessions)
    for d in prior_rth_days[-10:]:
        if d == pday:
            continue  # already shown as Prior POC / Prior open
        s = b[(b["day"] == d) & b["rth"]]
        p = profile(s, row)
        after = b[b.index > s.index[-1]]
        if after.empty:
            continue
        hit = ((after["low"] <= p["poc"]) & (after["high"] >= p["poc"])).any()
        if not hit:
            lvl(f"nPOC {pd.Timestamp(d):%a %m/%d}", p["poc"], "npoc")
        op = float(s["open"].iloc[0])
        after_open = b[b.index > s.index[0]]
        if not ((after_open["low"] <= op) & (after_open["high"] >= op)).any():
            lvl(f"Naked open {pd.Timestamp(d):%a %m/%d}", op, "open")

    # --- profiles: today RTH (or the overnight so far), plus prior RTH
    prof_today = profile(t_rth, row) if not t_rth.empty else profile(tb, row)
    if prof_today is not None:
        prof_today["label"] = "Today RTH" if not t_rth.empty else "Overnight"
        prof_today.update(structure(prof_today) if not t_rth.empty else {})
        if not t_rth.empty:
            lvl("POC", prof_today["poc"], "profile")
            lvl("VAH", prof_today["vah"], "profile")
            lvl("VAL", prof_today["val"], "profile")
    if prof_prev is not None:
        prof_prev["label"] = f"{pd.Timestamp(pday):%a %m/%d} RTH"
        prof_prev.update(structure(prof_prev))
    week_prof = profile(tw, row * 2, by_tpo=False)
    if week_prof:
        week_prof["label"] = "This week (volume)"

    # --- VWAPs
    sess = anchored_vwap(b, b["day"])
    week = anchored_vwap(b, b["week"])
    month = anchored_vwap(b, b["month"])
    lvl("Month VWAP", float(month["vwap"].iloc[-1]), "vwap")
    for n in (7, 30):
        v = rolling_vwap(b, n, now)
        if v:
            lvl(f"Rolling {n}d VWAP", v, "vwap")

    # --- 5-min bars for the chart (last show_days trading days)
    keep_days = days[-show_days:]
    cb = b[b["day"].isin(keep_days)]
    b5 = five_min(b[["open", "high", "low", "close", "volume", "delta"]])
    z = rvol_z(b5)
    b5 = b5[b5.index >= cb.index[0]]
    sv = sess.resample("5min", label="left", closed="left").last().reindex(b5.index)
    wv = week.resample("5min", label="left", closed="left").last().reindex(b5.index)
    day5 = add_sessions(b5[["open"]])["day"]
    cvd = b5["delta"].groupby(day5.values).cumsum()
    bars_out = []
    for t, r in b5.iterrows():
        bars_out.append([
            int(t.timestamp()), _r(r["open"], 2), _r(r["high"], 2), _r(r["low"], 2), _r(r["close"], 2), round(r["volume"]),
            round(r["delta"]), round(cvd.loc[t]), tier(z.get(t, np.nan)),
            _r(sv.loc[t, "vwap"]), _r(sv.loc[t, "sd"]), _r(wv.loc[t, "vwap"]), _r(wv.loc[t, "sd"]),
        ])
    day_starts = [int(b[b["day"] == d].index[0].timestamp()) for d in keep_days]
    rth_spans = []
    for d in keep_days:
        s = b[(b["day"] == d) & b["rth"]]
        if len(s):
            rth_spans.append([int(s.index[0].timestamp()), int(s.index[-1].timestamp()) + 60])

    # --- read-out
    sv_last = sess.iloc[-1]
    summary = _summary(last, prof_today, prof_prev, levels, sv_last, t_rth)

    first_px = float(pb["close"].iloc[-1]) if not pb.empty else float(tb["open"].iloc[0])
    return {
        "root": root,
        "last": last,
        "change": round(last - first_px, 4),
        "change_pct": round((last / first_px - 1) * 100, 3),
        "as_of": int(b.index[-1].timestamp()) + 60,
        "tick": spec.tick,
        "row": row,
        "bars": bars_out,
        "bar_fields": ["t", "o", "h", "l", "c", "v", "delta", "cvd", "rvol_tier",
                       "vwap", "vwap_sd", "wvwap", "wvwap_sd"],
        "day_starts": day_starts,
        "rth_spans": rth_spans,
        "profiles": {"today": prof_today, "prior": prof_prev, "week": week_prof},
        "levels": _merge(levels, spec.tick),
        "vwap_now": {"session": _r(sv_last["vwap"]), "session_sd": _r(sv_last["sd"]),
                     "week": _r(week["vwap"].iloc[-1]), "month": _r(month["vwap"].iloc[-1])},
        "summary": summary,
    }


def _merge(levels: list[dict], tick: float) -> list[dict]:
    """One line per price: levels within a tick share a label."""
    out: list[dict] = []
    for l in sorted(levels, key=lambda x: -x["price"]):
        if out and abs(out[-1]["price"] - l["price"]) < tick / 2:
            out[-1]["name"] += " / " + l["name"]
        else:
            out.append(dict(l, price=round(l["price"], 2)))
    return out


def _r(x, nd=4):
    return None if x is None or not np.isfinite(x) else round(float(x), nd)


def _fmt(x):
    return f"{x:,.2f}"


def _summary(last, today, prior, levels, sv, t_rth) -> list[str]:
    """Plain-English facts, in the order a profile trader reads them."""
    out = []
    if prior:
        if last > prior["vah"]:
            out.append(f"Price is above yesterday's value area (VAH {_fmt(prior['vah'])}).")
        elif last < prior["val"]:
            out.append(f"Price is below yesterday's value area (VAL {_fmt(prior['val'])}).")
        else:
            out.append(f"Price is inside yesterday's value ({_fmt(prior['val'])} to {_fmt(prior['vah'])}).")
        if not t_rth.empty:
            o = float(t_rth["open"].iloc[0])
            where = "above" if o > prior["vah"] else "below" if o < prior["val"] else "inside"
            out.append(f"RTH opened {where} prior value.")
    if today and today.get("label") == "Today RTH":
        out.append(f"Today's POC {_fmt(today['poc'])}, value {_fmt(today['val'])} to {_fmt(today['vah'])}.")
        if today.get("poor_high"):
            out.append("Poor high today (no tail), often revisited.")
        if today.get("poor_low"):
            out.append("Poor low today (no tail), often revisited.")
        if today.get("singles"):
            out.append(f"{len(today['singles'])} single-print zone(s) today.")
    if sv is not None and np.isfinite(sv["vwap"]) and sv["sd"] > 0:
        k = (last - sv["vwap"]) / sv["sd"]
        out.append(f"{abs(k):.1f} SD {'above' if k >= 0 else 'below'} session VWAP ({_fmt(sv['vwap'])}).")
    above = [l for l in levels if l["price"] > last]
    below = [l for l in levels if l["price"] <= last]
    if above:
        a = min(above, key=lambda l: l["price"])
        out.append(f"Next level up: {a['name']} {_fmt(a['price'])} (+{a['price'] - last:,.2f}).")
    if below:
        c = max(below, key=lambda l: l["price"])
        out.append(f"Next level down: {c['name']} {_fmt(c['price'])} (-{last - c['price']:,.2f}).")
    return out
