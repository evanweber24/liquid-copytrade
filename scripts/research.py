"""Strategy research on cached history (see research_cache.py and the prices-cache workflow).

Every configuration is tuned on a TRAIN window and judged on a later TEST window it
never saw. Each run starts a fresh $500 paper account using the same lcr.paper engine
as the live trader, on Hyperliquid hourly candles and funding.

    python scripts/research.py --research data/research.pkl.gz --prices data/prices.pkl.gz \
        --split 2026-11-01 --out data/research
"""
from __future__ import annotations

import argparse
import gzip
import itertools
import json
import logging
import pickle
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass, replace
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from lcr import backtest as bt, paper, scoring  # noqa: E402

H = bt.HOUR_MS
DAY = bt.DAY_MS
log = logging.getLogger("research")


@dataclass(frozen=True)
class Signal:
    top_n: int = 25
    lev_cap: float | None = 7.0
    weight: str = "count"           # count | score | conviction
    fresh_hours: int | None = None  # enter only on positions opened/added in the last N hours
    min_score: float = 0.0          # only traders scoring at least this (0-100)


# ---------- consensus with options ------------------------------------------------

class World:
    def __init__(self, research: dict, prices: dict):
        self.book: bt.PositionBook = research["book"]
        self.px = research["prices"]               # hourly fill prices (for notional)
        self.scored = research["scored"]
        self.start, self.now = research["start"], research["now"]
        eq = research["equity"]
        self.eq = {a: (g.t_ms.to_numpy(), g.value.to_numpy()) for a, g in eq.groupby("address")}
        self.hourly, self.funding = prices["hourly"], prices["funding"]
        self.tradeable = set(self.hourly)

    def top(self, day: int, sig: Signal) -> pd.DataFrame:
        s = self.scored.get(day)
        if s is None:
            return pd.DataFrame(columns=["address", "score"])
        s = s[s.passes & s.known & (s.score >= sig.min_score)]
        return s.head(sig.top_n)[["address", "score"]]

    def acct(self, a: str, t: int) -> float:
        tt, vv = self.eq.get(a, (np.array([]), np.array([])))
        i = np.searchsorted(tt, t, side="right") - 1
        return float(vv[i]) if i >= 0 else np.nan

    def positions(self, addrs, t: int) -> pd.DataFrame:
        pos = self.book.at(addrs, t)
        i = self.px.index.searchsorted(t, side="right") - 1
        p = self.px.iloc[i] if i >= 0 else pd.Series(dtype=float)
        pos["value"] = (pos.szi.abs() * pos.coin.map(p)).fillna(0.0)
        return pos

    def consensus(self, h: int, sig: Signal) -> tuple[pd.DataFrame, pd.DataFrame | None]:
        top = self.top(h // DAY * DAY, sig)
        addrs = list(top.address)
        pos = self.positions(addrs, h)
        acct = pd.Series({a: self.acct(a, h) for a in addrs})
        lev = pos.groupby("address").value.sum() / acct.where(acct > 0)
        ok = [a for a in addrs if sig.lev_cap is None or lev.get(a, 0.0) <= sig.lev_cap]
        pos = pos[pos.address.isin(ok) & ~pos.coin.isin(scoring.EXCLUDED_COINS)]
        score = top.set_index("address").score
        cons = self._agg(pos, score, acct, sig.weight)
        entry = None
        if sig.fresh_hours:
            before = self.book.at(ok, h - sig.fresh_hours * H).set_index(["address", "coin"]).szi
            cur = pos.set_index(["address", "coin"]).szi
            prev = before.reindex(cur.index).fillna(0.0)
            fresh = ((np.sign(cur) != np.sign(prev)) | (cur.abs() > prev.abs() * 1.2)).to_numpy()
            entry = self._agg(pos[fresh], score, acct, sig.weight)
        return cons, entry

    @staticmethod
    def _agg(pos, score, acct, weight) -> pd.DataFrame:
        cols = ["coin", "traders", "longs", "shorts", "side", "agreement", "signal"]
        if pos.empty:
            return pd.DataFrame(columns=cols)
        p = pos.copy()
        if weight == "score":
            p["w"] = p.address.map(score).fillna(0) + 1
        elif weight == "conviction":
            p["w"] = (p.value / p.address.map(acct)).clip(0, 5).fillna(0)
        else:
            p["w"] = 1.0
        p["long"] = p.szi > 0
        p["wl"] = p.w * p.long
        g = p.groupby("coin").agg(traders=("address", "nunique"), longs=("long", "sum"),
                                  wl=("wl", "sum"), wt=("w", "sum")).reset_index()
        g["shorts"] = g.traders - g.longs
        g["side"] = np.where(g.wl >= g.wt - g.wl, "long", "short")
        g["agreement"] = np.where(g.wt > 0, np.maximum(g.wl, g.wt - g.wl) / g.wt.where(g.wt > 0, 1), 0)
        g["signal"] = (g.traders >= 3) & (g.agreement >= 0.7)
        return g[cols]


# ---------- running -----------------------------------------------------------------

WORLD: World | None = None


def _init(research_path, prices_path):
    global WORLD
    with gzip.open(research_path) as f:
        r = pickle.load(f)
    with gzip.open(prices_path) as f:
        p = pickle.load(f)
    WORLD = World(r, p)


def simulate(sig: Signal, rules: paper.PaperRules, start: int, end: int) -> dict:
    w = WORLD
    client = bt.HistoricalClient(w.hourly, w.funding)
    with tempfile.TemporaryDirectory() as d:
        conn = paper.connect(f"{d}/p.sqlite")
        for h in range(start, end, H):
            cons, entry = w.consensus(h, sig)
            cons = cons[cons.coin.isin(w.tradeable)]
            if entry is not None:
                entry = entry[entry.coin.isin(w.tradeable)]
            client.now = h
            paper.cycle(conn, client, rules, cons, h, dexes=("",), log_all=False, entry_cons=entry)
        res = paper.load_paper(f"{d}/p.sqlite")
        conn.close()
    s = bt.summarize_run(res, rules)
    eq = res["equity"]
    daily = eq.assign(d=eq.ts_ms // DAY).groupby("d").equity.last().pct_change().dropna()
    s["sharpe"] = float(daily.mean() / daily.std() * np.sqrt(365)) if daily.std() > 0 else 0.0
    s["coins"] = ",".join(sorted(set(res["trades"].coin)))
    s["equity_curve"] = list(zip(eq.ts_ms.tolist()[::6], eq.equity.round(2).tolist()[::6]))
    s["trade_log"] = res["trades"][["coin", "side", "opened_ms", "closed_ms", "entry_px", "exit_px",
                                    "pnl", "exit_reason"]].to_dict("records")
    return s


def _job(args):
    name, sig, rules, start, end = args
    try:
        out = simulate(sig, rules, start, end)
    except Exception as e:  # keep the sweep going
        log.exception("%s failed", name)
        out = {"error": str(e)}
    return name, asdict(sig), asdict(rules), out


def grid() -> list[tuple[str, Signal, paper.PaperRules]]:
    base_r = paper.PaperRules()
    out = []
    sigs = {
        "base": Signal(),
        "top10": Signal(top_n=10), "top50": Signal(top_n=50),
        "nolevcap": Signal(lev_cap=None), "lev5": Signal(lev_cap=5.0),
        "w_score": Signal(weight="score"), "w_conv": Signal(weight="conviction"),
        "fresh24": Signal(fresh_hours=24), "fresh72": Signal(fresh_hours=72),
    }
    entries = {"e4/75": dict(min_holders_entry=4, min_agreement_entry=0.75),
               "e3/70": dict(min_holders_entry=3, min_agreement_entry=0.70),
               "e3/80": dict(min_holders_entry=3, min_agreement_entry=0.80),
               "e5/75": dict(min_holders_entry=5, min_agreement_entry=0.75)}
    stops = {"s10": dict(stop_loss_margin_pct=0.10), "s5": dict(stop_loss_margin_pct=0.05),
             "trail5": dict(stop_loss_margin_pct=0.10, trailing_stop_pct=0.05),
             "trail10": dict(stop_loss_margin_pct=0.15, trailing_stop_pct=0.10),
             "vol1.5": dict(stop_vol_mult=1.5), "vol3": dict(stop_vol_mult=3.0),
             "tp10": dict(stop_loss_margin_pct=0.10, take_profit_pct=0.10)}
    # 1) signal shapes with the base entry and stop
    for sn, sg in sigs.items():
        out.append((f"{sn} | e4/75 | s10", sg, base_r))
    # 2) entry bars x stops on the base signal
    for (en, e), (stn, st) in itertools.product(entries.items(), stops.items()):
        if (en, stn) == ("e4/75", "s10"):
            continue
        out.append((f"base | {en} | {stn}", Signal(), replace(base_r, **e, **st)))
    # 3) promising signal shapes x a few entry/stop combos
    for sn in ("w_score", "w_conv", "fresh24", "top50", "nolevcap"):
        for en in ("e3/70", "e3/80"):
            for stn in ("s10", "trail5", "vol3"):
                out.append((f"{sn} | {en} | {stn}", sigs[sn], replace(base_r, **entries[en], **stops[stn])))
    # 4) holding rules
    for hd in (3, 7, 14):
        out.append((f"base | e4/75 | s10 | hold{hd}d", Signal(), replace(base_r, max_hold_days=hd)))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--research", default="data/research.pkl.gz")
    ap.add_argument("--prices", default="data/prices.pkl.gz")
    ap.add_argument("--split", default="2026-11-01")
    ap.add_argument("--out", default="data/research")
    ap.add_argument("--phase", choices=["train", "test", "full"], default="train")
    ap.add_argument("--names", help="file with config names to run (one per line)")
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    with gzip.open(a.research) as f:
        r = pickle.load(f)
    split = int(pd.Timestamp(a.split, tz="UTC").value // 1_000_000)
    start = r["start"] // H * H + H
    end = r["now"] // H * H
    window = {"train": (start, split), "test": (split, end), "full": (start, end)}[a.phase]
    jobs = grid()
    if a.names:
        keep = set(Path(a.names).read_text().split("\n"))
        jobs = [j for j in jobs if j[0] in keep]
    Path(a.out).mkdir(parents=True, exist_ok=True)
    outp = Path(a.out) / f"{a.phase}.jsonl"
    done = set()
    if outp.exists():
        done = {json.loads(l)["name"] for l in outp.read_text().splitlines() if l.strip()}
    todo = [(n, s, rr, *window) for n, s, rr in jobs if n not in done]
    log.info("%s window %s to %s: %d configs (%d done)", a.phase, pd.Timestamp(window[0], unit="ms"),
             pd.Timestamp(window[1], unit="ms"), len(todo), len(done))
    with ProcessPoolExecutor(a.workers, initializer=_init, initargs=(a.research, a.prices)) as ex, \
            outp.open("a") as fh:
        for name, sig, rules, res in ex.map(_job, todo):
            fh.write(json.dumps({"name": name, "signal": sig, "rules": rules, **res}, default=str) + "\n")
            fh.flush()
            if "error" not in res:
                log.info("%-36s ret %+.1f%% ex-best %+.1f%% dd %.1f%% trades %d sharpe %.2f", name,
                         100 * res["return"], 100 * res["return_without_best_trade"]
                         if res["return_without_best_trade"] == res["return_without_best_trade"] else float("nan"),
                         100 * res["max_drawdown"], res["trades"], res["sharpe"])


if __name__ == "__main__":
    main()
