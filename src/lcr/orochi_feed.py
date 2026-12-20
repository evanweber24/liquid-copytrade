"""Pulls NQ/ES bars from LSE Data, builds the Orochi view and publishes it
encrypted for the phone page (docs/orochi/).

LSE's terms forbid passing their data to anyone else and this repo is public,
so the payload is AES-GCM encrypted with a password only Evan knows
(OROCHI_PASSWORD) and nothing price-like is printed to the (public) logs.

    python -m lcr.orochi_feed --discover          # list candidate symbols
    python -m lcr.orochi_feed --once --out x.enc  # one build
    python -m lcr.orochi_feed --loop 345          # refresh every 5 min, push to the orochi-data branch
"""
from __future__ import annotations

import argparse
import base64
import gzip
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone

import pandas as pd

from lcr import orochi

ROOTS = ("NQ", "ES")
# LSE's free `futures` market lists the full-size continuous contracts under these names
# (checked 2026-12-20); micros are MICRONASDAQ100 / MICROSP500.
DEFAULT_SYMBOLS = {"NQ": ("futures", "NASDAQ100"), "ES": ("futures", "SP500")}
FALLBACK = {"NQ": ("us_stocks", "QQQ"), "ES": ("us_stocks", "SPY")}
NAMES = {"NQ": ("NASDAQ", "NASDAQ100", "NASDAQ 100", "E-MINI NASDAQ"), "ES": ("S&P", "SP500", "S&P 500", "E-MINI S&P")}
HISTORY_DAYS = 33          # 1-min history kept: covers the month, 30d rolling VWAP and nPOCs
PBKDF2_ITER = 200_000


def log(msg: str) -> None:
    print(f"{datetime.now(timezone.utc):%H:%M:%S} {msg}", flush=True)


# ------------------------------------------------------------ LSE access

def client():
    from lse import LSE
    if not os.environ.get("LSE_API_KEY"):
        sys.exit("LSE_API_KEY is not set (add it as a repository secret)")
    return LSE(timeout=120)


def _candidates(c, root: str) -> list[dict]:
    seen, out = set(), []
    for q in (root,) + NAMES[root]:
        try:
            rows = c.pairs("futures", q=q)
        except Exception as e:  # noqa: BLE001
            log(f"pairs futures q={q!r}: {type(e).__name__} {getattr(e, 'code', '')}")
            continue
        for r in rows:
            s = str(r.get("symbol", ""))
            if s and s not in seen:
                seen.add(s)
                out.append(r)
    return out


def _score(r: dict, root: str) -> tuple:
    s = str(r.get("symbol", "")).upper()
    name = str(r.get("name", "")).upper()
    micro = s.startswith("M" + root) or s.startswith("MICRO") or "MICRO" in name
    cont = s in (root, root + "1!", root + "1", root + "=F", root + "!") or "CONTINUOUS" in name
    starts = s.startswith(root)
    last = str(r.get("tick_last") or r.get("last") or "")
    return (not micro, cont, starts, last, int(r.get("tick_count") or 0))


def discover(c, root: str) -> tuple[str, str] | None:
    """The futures-market symbol to use for a root, or None."""
    env = os.environ.get(f"OROCHI_{root}_SYMBOL")
    if env:
        mkt, _, sym = env.rpartition(":")
        return (mkt or "futures", sym)
    if root in DEFAULT_SYMBOLS:
        return DEFAULT_SYMBOLS[root]
    rows = [r for r in _candidates(c, root) if str(r.get("symbol", "")).upper().lstrip("M").startswith(root)
            or any(n in str(r.get("name", "")).upper() for n in NAMES[root])]
    if not rows:
        return None
    best = max(rows, key=lambda r: _score(r, root))
    return ("futures", str(best["symbol"]))


def _frame(rows: list[dict]) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
    df = pd.DataFrame(rows)
    df.index = pd.to_datetime(df["timestamp"], utc=True)
    df = df[["open", "high", "low", "close", "volume"]].astype(float)
    return df[~df.index.duplicated(keep="last")].sort_index()


def fetch(c, mkt: str, sym: str, tf: str, start: datetime, end: datetime | None = None) -> pd.DataFrame:
    s = start.strftime("%Y-%m-%d %H:%M:%S")
    e = (end or datetime.now(timezone.utc) + timedelta(minutes=1)).strftime("%Y-%m-%d %H:%M:%S")
    if tf == "1d":
        s, e = s[:10], e[:10]
    rows = c.candles(sym, tf, start=s, end=e, limit=100_000, market=mkt)
    return _frame(rows)


class Feed:
    def __init__(self, c):
        self.c = c
        self.src: dict[str, tuple[str, str]] = {}
        self.bars: dict[str, pd.DataFrame] = {}
        self.daily: dict[str, pd.DataFrame] = {}
        self.notes: list[str] = []

    def setup(self) -> None:
        now = datetime.now(timezone.utc)
        for root in ROOTS:
            src = discover(self.c, root)
            df = pd.DataFrame()
            if src:
                try:
                    df = fetch(self.c, *src, "1m", now - timedelta(days=HISTORY_DAYS))
                except Exception as e:  # noqa: BLE001
                    log(f"{root} {src}: {type(e).__name__} {getattr(e, 'code', '')} {getattr(e, 'message', '')}")
            if df.empty or (now - df.index[-1]) > timedelta(days=4):
                fb = FALLBACK[root]
                lag = "none" if df.empty else f"{(now - df.index[-1]).days}d old"
                self.notes.append(f"{root}: no usable futures bars on the free plan ({lag}); showing {fb[1]} instead.")
                log(f"{root}: futures data {lag}, falling back to {fb[1]}")
                src = fb
                df = fetch(self.c, *src, "1m", now - timedelta(days=HISTORY_DAYS))
            self.src[root] = src
            self.bars[root] = df
            try:
                self.daily[root] = fetch(self.c, *src, "1d", now - timedelta(days=400))
            except Exception as e:  # noqa: BLE001
                log(f"{root} daily: {type(e).__name__}")
                self.daily[root] = pd.DataFrame()
            log(f"{root}: source {src[0]}:{src[1]}, {len(df)} 1-min bars, lag {self.lag(root)}")

    def lag(self, root: str) -> str:
        df = self.bars.get(root)
        if df is None or df.empty:
            return "n/a"
        m = (datetime.now(timezone.utc) - df.index[-1].to_pydatetime()).total_seconds() / 60
        return f"{m:.0f} min"

    def update(self) -> None:
        now = datetime.now(timezone.utc)
        for root, src in self.src.items():
            df = self.bars[root]
            start = df.index[-1].to_pydatetime() - timedelta(minutes=10) if len(df) else now - timedelta(days=HISTORY_DAYS)
            try:
                new = fetch(self.c, *src, "1m", start)
            except Exception as e:  # noqa: BLE001
                log(f"{root} update: {type(e).__name__} {getattr(e, 'code', '')}")
                continue
            df = pd.concat([df, new])
            df = df[~df.index.duplicated(keep="last")].sort_index()
            self.bars[root] = df[df.index > now - timedelta(days=HISTORY_DAYS)]

    def payload(self) -> dict:
        out = {"updated": int(time.time()), "notes": self.notes, "roots": {}}
        for root, src in self.src.items():
            df = self.bars[root]
            if df.empty:
                continue
            label = root if src[0] == "futures" else src[1]
            try:
                view = orochi.build(label, df, self.daily.get(root))
            except Exception as e:  # noqa: BLE001
                log(f"{root} build failed: {type(e).__name__}: {e}")
                continue
            view["source"] = f"LSE {src[0]}:{src[1]}"
            out["roots"][label] = view
        return out


# -------------------------------------------------------------- crypto

def encrypt(payload: dict, password: str, salt: bytes | None = None) -> dict:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

    salt = salt or os.urandom(16)
    key = PBKDF2HMAC(hashes.SHA256(), 32, salt, PBKDF2_ITER).derive(password.encode())
    iv = os.urandom(12)
    raw = gzip.compress(json.dumps(payload, separators=(",", ":"), default=float).encode())
    ct = AESGCM(key).encrypt(iv, raw, None)
    b64 = lambda b: base64.b64encode(b).decode()  # noqa: E731
    return {"v": 1, "kdf": "PBKDF2-SHA256", "iter": PBKDF2_ITER, "salt": b64(salt), "iv": b64(iv),
            "ct": b64(ct), "updated": payload["updated"]}


def decrypt(blob: dict, password: str) -> dict:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

    d = base64.b64decode
    key = PBKDF2HMAC(hashes.SHA256(), 32, d(blob["salt"]), blob["iter"]).derive(password.encode())
    return json.loads(gzip.decompress(AESGCM(key).decrypt(d(blob["iv"]), d(blob["ct"]), None)))


# ------------------------------------------------------------ publish

def push(path: str, branch: str = "orochi-data") -> None:
    """Replace the data branch with a single commit holding the file (no history pile-up)."""
    repo = os.environ.get("GITHUB_REPOSITORY")
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not (repo and token):
        log("no GITHUB_REPOSITORY/GH_TOKEN; skipping push")
        return
    with tempfile.TemporaryDirectory() as d:
        run = lambda *a: subprocess.run(["git", *a], cwd=d, check=True, capture_output=True)  # noqa: E731
        run("init", "-q", "-b", branch)
        run("config", "user.name", "liquid-copytrade bot")
        run("config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com")
        with open(path, "rb") as f, open(os.path.join(d, "orochi.enc"), "wb") as g:
            g.write(f.read())
        run("add", "orochi.enc")
        run("commit", "-qm", "Orochi data (encrypted)")
        url = f"https://x-access-token:{token}@github.com/{repo}.git"
        for i in range(3):
            r = subprocess.run(["git", "push", "-q", "--force", url, f"HEAD:{branch}"], cwd=d, capture_output=True)
            if r.returncode == 0:
                return
            time.sleep(5 * (i + 1))
        log("push failed")


def market_open(now: datetime) -> bool:
    """CME equity futures hours: Sun 18:00 - Fri 17:00 ET, daily break 17-18."""
    et = pd.Timestamp(now).tz_convert(orochi.ET)
    m, wd = et.hour * 60 + et.minute, et.weekday()
    if wd == 5 or (wd == 4 and m >= 1020) or (wd == 6 and m < 1080):
        return False
    return not (1020 <= m < 1080)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--discover", action="store_true")
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--loop", type=int, default=0, help="minutes to keep refreshing")
    ap.add_argument("--every", type=int, default=300, help="seconds between refreshes while open")
    ap.add_argument("--out", default="orochi.enc")
    a = ap.parse_args(argv)

    c = client()
    if a.discover:
        for root in ROOTS:
            rows = _candidates(c, root)
            log(f"{root}: {len(rows)} candidates")
            for r in sorted(rows, key=lambda r: _score(r, root), reverse=True)[:15]:
                log(f"  {r.get('symbol')} | {r.get('name')} | first {r.get('tick_first')} last {r.get('tick_last')}")
            log(f"{root}: using {discover(c, root)}")
        try:
            u = c.usage()
            log(f"plan {u.get('plan')} markets {u.get('markets')}")
        except Exception as e:  # noqa: BLE001
            log(f"usage: {type(e).__name__}")
        return

    pw = os.environ.get("OROCHI_PASSWORD")
    if not pw:
        sys.exit("OROCHI_PASSWORD is not set (add it as a repository secret)")
    feed = Feed(c)
    feed.setup()
    salt = os.urandom(16)
    end = time.time() + a.loop * 60
    while True:
        t0 = time.time()
        p = feed.payload()
        blob = encrypt(p, pw, salt)
        # Plain status (no prices) so the setup can be checked without the password.
        blob["status"] = {r: {"source": f"{m}:{s}", "bars": len(feed.bars[r]), "lag": feed.lag(r)}
                          for r, (m, s) in feed.src.items()}
        blob["notes"] = feed.notes
        with open(a.out, "w") as f:
            json.dump(blob, f)
        if not os.environ.get("OROCHI_NO_PUSH"):
            push(a.out)
        log("published " + ", ".join(f"{r}: lag {feed.lag(r)}" for r in feed.src) + f" ({time.time() - t0:.0f}s)")
        if a.once:
            return
        wait = a.every if market_open(datetime.now(timezone.utc)) else 1800
        nxt = (time.time() // wait + 1) * wait + 20   # 20 s after the bar closes
        if nxt >= end:
            return
        time.sleep(max(0, nxt - time.time()))
        feed.update()


if __name__ == "__main__":
    main()
