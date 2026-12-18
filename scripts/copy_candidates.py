"""Every trader our curve-based picks would have chosen over a period, for the fills backfill.

At each cutoff (every 3 days) apply the skill-test filters (base and stricter) to the wide
universe and keep the top N by Sharpe. Writes one address per line.

    python scripts/copy_candidates.py --db data/universe.sqlite --start 2026-06-01 --out data/copy_candidates.txt
"""
import argparse, sys
from dataclasses import replace
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from lcr import skill  # noqa: E402

RULES = {"base": skill.Test(), "strict": skill.Test(min_return=0.20, max_drawdown=0.10)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--start", default="2026-06-01")
    ap.add_argument("--end")
    ap.add_argument("--every-days", type=int, default=3)
    ap.add_argument("--top", type=int, default=40)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    W = skill.load(a.db)
    start = int(pd.Timestamp(a.start, tz="UTC").value // 1_000_000)
    end = int(pd.Timestamp(a.end, tz="UTC").value // 1_000_000) if a.end else max(w.t[-1] for w in W.values())
    picked, per = {}, []
    for c in range(start, end, a.every_days * skill.DAY):
        f = skill.features(W, c, skill.Test())
        for name, t in RULES.items():
            p = f[(f.ret >= t.min_return) & (f.dd <= t.max_drawdown) & (f.pnl > 0)].nlargest(a.top, "sharpe")
            for addr in p.address:
                picked.setdefault(addr, set()).add(name)
            per.append((pd.Timestamp(c, unit="ms").date(), name, len(p)))
    Path(a.out).write_text("\n".join(picked) + "\n")
    print(f"{len(picked)} wallets ({sum('strict' in v for v in picked.values())} from strict rules)")


if __name__ == "__main__":
    main()
