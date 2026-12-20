---
tags: [data, nq, forward-test]
---
# NQ Forward Log

Paper only: what the frozen NQ noise-boundary setup (daytrade-lab, "Improving the NQ rule") would have done each session on real NQ futures. Updated by the `nq-forward` workflow after each close. Nothing is traded.

## Account (Topstep 50K model)
- Attempt 1, stage **combine**, Combine P&L $861, day 1
- Passes so far: 0. Fees paid: $49. Payouts kept: $0. **Net: $-49**
- Size next session: 1 NQ

## Trades so far
- 1 trades on 1 days of 1 sessions; win rate 100%; avg +43.0 pts; avg R +0.74; total $861

## Last 15 sessions

| Day | Stage | Size | Trades | P&L | Event |
|---|---|---|---|---|---|
| 20261218 | combine | 1 NQ | 1 | $861 |  |

Rule, costs and account rules: `src/lcr/nqfwd.py`. Raw log: `data/nq_forward/`.
