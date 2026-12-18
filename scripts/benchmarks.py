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
        out.append(pd.DataFrame({"date": pd.to_datetime(d["Date"]).dt.date, "asset": name, "close": d["Close"]}))
    except Exception as e:
        print("stooq", sym, "failed:", e)
df = pd.concat(out)
Path("data").mkdir(exist_ok=True)
df.to_csv("data/benchmarks.csv", index=False)
print(df.groupby("asset").date.agg(["min", "max", "count"]))
