---
tags: [data, nq, forward-test]
---
# NQ Forward Log

Paper only: what the frozen NQ setups from daytrade-lab would have done each session on real NQ futures, each with its own simulated prop account (Topstep, or Lucid Flex where it says so). Updated by the `nq-forward` workflow after each close. Nothing is traded.

## Core: noise-boundary setup

### Account (Topstep 50K model)
- Attempt 1, stage **combine**, Combine P&L $161, day 8
- Passes so far: 0. Fees paid: $49. Payouts kept: $0. **Net: $-49**
- Size next session: 1 NQ

### Trades so far
- 4 trades on 2 days of 8 sessions; win rate 50%; avg +2.0 pts; avg R +0.05; total $161

### Last 15 sessions

| Day | Stage | Size | Trades | P&L | Event |
|---|---|---|---|---|---|
| 20261231 | combine | 1 NQ | 3 | $-700 |  |
| 20261230 | combine | 1 NQ | 0 | $0 |  |
| 20261229 | combine | 1 NQ | 0 | $0 |  |
| 20261228 | combine | 1 NQ | 0 | $0 |  |
| 20261223 | combine | 1 NQ | 0 | $0 |  |
| 20261222 | combine | 1 NQ | 0 | $0 |  |
| 20261221 | combine | 1 NQ | 0 | $0 |  |
| 20261218 | combine | 1 NQ | 1 | $861 |  |

## Core + prior-day high/low breakout (lead, exploratory)

### Account (Topstep 50K model)
- Attempt 1, stage **combine**, Combine P&L $-1,442, day 8
- Passes so far: 0. Fees paid: $49. Payouts kept: $0. **Net: $-49**
- Size next session: 5 MNQ (near drawdown)

### Trades so far
- 8 trades on 5 days of 8 sessions; win rate 50%; avg -7.1 pts; avg R -0.12; total $-1,442
- core: 3 trades, win rate 33%, total $-362
- pdhl: 5 trades, win rate 60%, total $-1,081

### Last 15 sessions

| Day | Stage | Size | Trades | P&L | Event |
|---|---|---|---|---|---|
| 20261231 | combine | 5 MNQ | 4 | $-123 |  |
| 20261230 | combine | 1 NQ | 1 | $-664 |  |
| 20261229 | combine | 1 NQ | 0 | $0 |  |
| 20261228 | combine | 1 NQ | 1 | $6 |  |
| 20261223 | combine | 5 MNQ | 1 | $436 |  |
| 20261222 | combine | 5 MNQ | 0 | $0 |  |
| 20261221 | combine | 5 MNQ | 0 | $0 |  |
| 20261218 | combine | 1 NQ | 1 | $-1,097 |  |

## VXN-loose: core, looser (1.25x band, 15-min checks) when VXN >= its 1-year median (exploratory)

### Account (Topstep 50K model)
- Attempt 1, stage **combine**, Combine P&L $1,151, day 8
- Passes so far: 0. Fees paid: $49. Payouts kept: $0. **Net: $-49**
- Size next session: 1 NQ

### Trades so far
- 5 trades on 2 days of 8 sessions; win rate 60%; avg +11.5 pts; avg R +0.19; total $1,151

- Rule used: 1 loose days, 7 normal days

### Last 15 sessions

| Day | Stage | Size | Rule | VXN pct | Trades | P&L | Event |
|---|---|---|---|---|---|---|---|
| 20261231 | combine | 1 NQ | normal | 36 | 3 | $-700 |  |
| 20261230 | combine | 1 NQ | normal | 21 | 0 | $0 |  |
| 20261229 | combine | 1 NQ | normal | 16 | 0 | $0 |  |
| 20261228 | combine | 1 NQ | normal | 7 | 0 | $0 |  |
| 20261223 | combine | 1 NQ | normal | 45 | 0 | $0 |  |
| 20261222 | combine | 1 NQ | normal | 32 | 0 | $0 |  |
| 20261221 | combine | 1 NQ | normal | 43 | 0 | $0 |  |
| 20261218 | combine | 1 NQ | loose | 69 | 2 | $1,851 |  |

## 10 AM model, 10:00-11:30 (exploratory, no edge in the backtest)

### Account (Topstep 50K model)
- Attempt 1, stage **combine**, Combine P&L $-581, day 8
- Passes so far: 0. Fees paid: $49. Payouts kept: $0. **Net: $-49**
- Size next session: 1 NQ

### Trades so far
- 1 trades on 1 days of 8 sessions; win rate 0%; avg -29.0 pts; avg R -1.03; total $-581

### Last 15 sessions

| Day | Stage | Size | Trades | P&L | Event |
|---|---|---|---|---|---|
| 20261231 | combine | 1 NQ | 0 | $0 |  |
| 20261230 | combine | 1 NQ | 0 | $0 |  |
| 20261229 | combine | 1 NQ | 1 | $-581 |  |
| 20261228 | combine | 1 NQ | 0 | $0 |  |
| 20261223 | combine | 1 NQ | 0 | $0 |  |
| 20261222 | combine | 1 NQ | 0 | $0 |  |
| 20261221 | combine | 1 NQ | 0 | $0 |  |
| 20261218 | combine | 1 NQ | 0 | $0 |  |

## Long hold: core entries, 3R target, held to the stop, target or 16:00 (exploratory)

### Account (Topstep 50K model)
- Attempt 1, stage **combine**, Combine P&L $-1,752, day 8
- Passes so far: 0. Fees paid: $49. Payouts kept: $0. **Net: $-49**
- Size next session: 5 MNQ (near drawdown)

### Trades so far
- 2 trades on 2 days of 8 sessions; win rate 0%; avg -58.1 pts; avg R -1.02; total $-1,752

### Last 15 sessions

| Day | Stage | Size | Trades | P&L | Event |
|---|---|---|---|---|---|
| 20261231 | combine | 5 MNQ | 1 | $-570 |  |
| 20261230 | combine | 5 MNQ | 0 | $0 |  |
| 20261229 | combine | 5 MNQ | 0 | $0 |  |
| 20261228 | combine | 5 MNQ | 0 | $0 |  |
| 20261223 | combine | 5 MNQ | 0 | $0 |  |
| 20261222 | combine | 5 MNQ | 0 | $0 |  |
| 20261221 | combine | 5 MNQ | 0 | $0 |  |
| 20261218 | combine | 1 NQ | 1 | $-1,182 |  |

## Long hold on Lucid Flex: 2 MNQ, evaluation days closed at +$1,500 or at the target (exploratory)

### Account (Lucid Flex 50K model)
- Attempt 1, stage **eval**, Eval P&L $-228, day 7
- Passes so far: 0. Fees paid: $105. Payouts kept: $0. **Net: $-105**
- Size next session: 2 MNQ

### Trades so far
- 1 trades on 1 days of 7 sessions; win rate 0%; avg -57.0 pts; avg R -1.02; total $-228

### Last 15 sessions

| Day | Stage | Size | Trades | P&L | Event |
|---|---|---|---|---|---|
| 20261231 | eval | 2 MNQ | 1 | $-228 |  |
| 20261230 | eval | 2 MNQ | 0 | $0 |  |
| 20261229 | eval | 2 MNQ | 0 | $0 |  |
| 20261228 | eval | 2 MNQ | 0 | $0 |  |
| 20261223 | eval | 2 MNQ | 0 | $0 |  |
| 20261222 | eval | 2 MNQ | 0 | $0 |  |
| 20261221 | eval | 2 MNQ | 0 | $0 |  |

Rules, costs and account rules: `src/lcr/nqfwd.py`. Raw logs: `data/nq_forward/` (core), `data/nq_forward/pdhl/` (core + prior-day breakout), `data/nq_forward/vxn/` (VXN-loose; VXN daily close from Cboe's public history), `data/nq_forward/tenam/` (10 AM model), `data/nq_forward/long/` (long hold) and `data/nq_forward/flex/` (long hold on Lucid Flex).
