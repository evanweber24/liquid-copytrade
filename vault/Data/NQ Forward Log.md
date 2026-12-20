---
tags: [data, nq, forward-test]
---
# NQ Forward Log

Paper only: what the frozen NQ setups from daytrade-lab would have done each session on real NQ futures, each with its own simulated Topstep account. Updated by the `nq-forward` workflow after each close. Nothing is traded.

## Core: noise-boundary setup

### Account (Topstep 50K model)
- Attempt 1, stage **combine**, Combine P&L $861, day 1
- Passes so far: 0. Fees paid: $49. Payouts kept: $0. **Net: $-49**
- Size next session: 1 NQ

### Trades so far
- 1 trades on 1 days of 1 sessions; win rate 100%; avg +43.0 pts; avg R +0.74; total $861

### Last 15 sessions

| Day | Stage | Size | Trades | P&L | Event |
|---|---|---|---|---|---|
| 20261218 | combine | 1 NQ | 1 | $861 |  |

## Core + prior-day high/low breakout (lead, exploratory)

### Account (Topstep 50K model)
- Attempt 1, stage **combine**, Combine P&L $-1,097, day 1
- Passes so far: 0. Fees paid: $49. Payouts kept: $0. **Net: $-49**
- Size next session: 5 MNQ (near drawdown)

### Trades so far
- 1 trades on 1 days of 1 sessions; win rate 0%; avg -54.8 pts; avg R -1.01; total $-1,097
- pdhl: 1 trades, win rate 0%, total $-1,097

### Last 15 sessions

| Day | Stage | Size | Trades | P&L | Event |
|---|---|---|---|---|---|
| 20261218 | combine | 1 NQ | 1 | $-1,097 |  |

Rules, costs and account rules: `src/lcr/nqfwd.py`. Raw logs: `data/nq_forward/` (core) and `data/nq_forward/pdhl/` (core + prior-day breakout).
