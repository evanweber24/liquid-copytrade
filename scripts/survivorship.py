"""How much does survivorship bias flatter the skill test?

The universe is today's leaderboard: accounts with $10k+ now, OR all-time volume of $10M+.
A trader who shrank below $10k (blew up or withdrew) is only in the data if they traded $10M+.
So the 'volume-qualified' group ($10M+ volume) is free of that bias: its members are in the data
whatever happened to them. If the skill test looks the same inside that group, survivorship
bias is small. We also re-score assuming every picked trader who is now below $10k lost 100%.
"""
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from lcr import skill  # noqa: E402

db = sys.argv[1]
out = Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
con = sqlite3.connect(db)
lb = pd.read_sql("SELECT address, account_value, vlm FROM lb WHERE period='allTime' AND snapshot_date="
                 "(SELECT MAX(snapshot_date) FROM lb)", con)
con.close()
vq = set(lb.loc[lb.vlm >= 10_000_000, "address"])
small_now = set(lb.loc[lb.account_value < 10_000, "address"])
W = skill.load(db)
tst = skill.Test(min_return=0.20, max_drawdown=0.10)
rows = []
for c in range(int(pd.Timestamp("2024-01-01", tz="UTC").value // 1_000_000),
               int(pd.Timestamp("2026-11-18", tz="UTC").value // 1_000_000), 14 * skill.DAY):
    f = skill.features(W, c, tst)
    live = f[f.fwd.notna()]
    for grp, g in {"all": live, "volume_qualified": live[live.address.isin(vq)]}.items():
        p = g[(g.ret >= tst.min_return) & (g.dd <= tst.max_drawdown) & (g.pnl > 0)].nlargest(25, "sharpe")
        if len(p) < 10 or len(g) < 100:
            continue
        careful = g[g.dd <= 0.15]
        rnd = np.mean([careful.fwd.clip(-1, 1).sample(25, random_state=i).mean() for i in range(200)])
        pf = p.fwd.clip(-1, 1)
        worst = np.where(p.address.isin(small_now), -1.0, pf)       # assume every shrunken pick lost it all
        rows.append({"cutoff": pd.Timestamp(c, unit="ms").date(), "group": grp, "n": len(p),
                     "picks": pf.mean(), "careful_random": rnd, "excess": pf.mean() - rnd,
                     "share_now_small": p.address.isin(small_now).mean(), "excess_worst_case": worst.mean() - rnd})
    print(pd.Timestamp(c, unit="ms").date(), flush=True)
df = pd.DataFrame(rows)
df.to_csv(out / "survivorship.csv", index=False)
print(df.groupby("group")[["n", "picks", "careful_random", "excess", "share_now_small", "excess_worst_case"]].mean().round(4))
