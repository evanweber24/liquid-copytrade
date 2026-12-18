"""Daily closes for market benchmarks (BTC, ETH from Hyperliquid; Nasdaq 100 and S&P 500 from Stooq).
Run on GitHub Actions (the research container can't reach these hosts). Writes data/benchmarks.csv."""
import io, sys, time
from pathlib import Path
import pandas as pd
import requests
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from lcr.hl_api import HyperliquidClient  # noqa: E402

out = []
c = HyperliquidClient()
now = int(time.time() * 1000)
for coin in ("BTC", "ETH"):
    rows = c.candles(coin, "1d", now - 1500 * 86_400_000, now)
    out.append(pd.DataFrame({"date": pd.to_datetime([int(r["t"]) for r in rows], unit="ms").date,
                             "asset": coin, "close": [float(r["c"]) for r in rows]}))
for sym, name in (("^ndx", "NDX"), ("^spx", "SPX")):
    try:
        r = requests.get(f"https://stooq.com/q/d/l/?s={sym}&i=d", timeout=30)
        d = pd.read_csv(io.StringIO(r.text))
        if "Date" not in d:
            raise ValueError(r.text[:80])
        out.append(pd.DataFrame({"date": pd.to_datetime(d["Date"]).dt.date, "asset": name, "close": d["Close"]}))
    except Exception as e:
        print("stooq", sym, "failed:", e)
have = {d.asset.iloc[0] for d in out if len(d)}
for sym, name in (("%5ENDX", "NDX"), ("%5EGSPC", "SPX")):
    if name in have:
        continue
    try:
        r = requests.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=5y&interval=1d",
                         headers={"User-Agent": "Mozilla/5.0"}, timeout=30).json()["chart"]["result"][0]
        out.append(pd.DataFrame({"date": pd.to_datetime(r["timestamp"], unit="s").date, "asset": name,
                                 "close": r["indicators"]["quote"][0]["close"]}).dropna())
    except Exception as e:
        print("yahoo", sym, "failed:", e)
if "NDX" not in {d.asset.iloc[0] for d in out if len(d)}:
    rows = c.candles("xyz:XYZ100", "1d", now - 1500 * 86_400_000, now)   # Hyperliquid's Nasdaq-100 perp
    out.append(pd.DataFrame({"date": pd.to_datetime([int(r["t"]) for r in rows], unit="ms").date,
                             "asset": "NDX", "close": [float(r["c"]) for r in rows]}))
df = pd.concat(out)
Path("data").mkdir(exist_ok=True)
df.to_csv("data/benchmarks.csv", index=False)
print(df.groupby("asset").date.agg(["min", "max", "count"]))
