"""Turn data/research/chart_data.json into the CSV files behind the interactive backtest chart.

    python scripts/chart_csv.py data/research/chart_data.json data/research/chart
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

src, out = Path(sys.argv[1]), Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
d = json.loads(src.read_text())
S = d["series"]
ORDER = ["mirror", "consensus", "mirror_ex", "trend20", "random", "short", "btc"]


def ser(curve):
    t, v = zip(*curve)
    return pd.Series(v, index=pd.to_datetime(np.array(t, dtype="int64"), unit="ms", utc=True))


base = ser(S["mirror"]["curve"])
eq = pd.DataFrame(index=base.index)
for k in ("mirror", "consensus", "mirror_ex", "trend20", "short", "btc"):
    s = ser(S[k]["curve"]).sort_index()
    eq[k] = s.reindex(eq.index, method="ffill").fillna(500.0)
R = pd.concat([ser(c).reindex(eq.index, method="ffill") for c in S["random"]["curves"]], axis=1)
eq["random_median"] = R.median(axis=1)
eq["random_low"] = R.quantile(0.1, axis=1)
eq["random_high"] = R.quantile(0.9, axis=1)
eq = eq.round(2)
eq.index.name = "time"
eq.index = eq.index.strftime("%Y-%m-%dT%H:%MZ")
eq.to_csv(out / "equity.csv")

rows = []
for k in ORDER:
    v = S[k]
    r = {"strategy": k, "label": v["label"]}
    for ph in ("train", "test", "full"):
        st = v.get(ph) or {}
        r[f"{ph}_return"] = st.get("return")
        r[f"{ph}_max_drawdown"] = st.get("max_drawdown")
    f = v.get("full") or {}
    r["sharpe"] = f.get("sharpe")
    r["return_ex_best_trade"] = f.get("return_ex_best_trade")
    r["return_ex_best_coin"] = f.get("return_ex_best_coin")
    r["best_coin"] = ((f.get("best_coin") or [""])[0] or "").replace("xyz:", "")
    rows.append(r)
st = pd.DataFrame(rows)
num = st.select_dtypes("number").columns
st[num] = st[num].round(4)
st.to_csv(out / "stats.csv", index=False)

coins = pd.DataFrame(list(S["mirror"]["by_coin"].items()), columns=["coin", "pnl"])
coins["coin"] = coins.coin.str.replace("xyz:", "", regex=False)
coins.to_csv(out / "coins.csv", index=False)

ex = pd.DataFrame(d["exposure"], columns=["t", "gross", "net"])
ex.insert(0, "date", pd.to_datetime(ex.pop("t"), unit="ms", utc=True).dt.strftime("%Y-%m-%d"))
ex.to_csv(out / "exposure.csv", index=False)
print({p.name: len(pd.read_csv(p)) for p in out.glob("*.csv")})
