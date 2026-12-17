---
tags: [paper-trading]
updated: 2026-12-17
---
# Paper Trading

Simulated only. No real orders are placed. Written by the daily job after the data pull.

**Equity:** $500 (started at $500, -0.1%) · **Closed trades:** 0

## Rules
- Enter only when 4+ top traders hold it and 75%+ agree. Otherwise no trade.
- 3x leverage, equity split across up to 3 positions, none moving together (daily-return correlation under 0.7).
- Stop-loss at 5% of margin (1.67% of price). Exit when holders drop below 2 or agreement below 55%.
- Fees 0.095% a side, 0.05% slippage, hourly funding.

## Open positions
| market | side | opened | entry | stop | size | funding |
|---|---|---|---|---|---|---|
| [[BTC]] | short | 2026-12-17 | 44898.5 | 45646.8 | $500 | +0.00 |

## Latest decisions
Every signal from the morning run, plus any trade the 15-minute checker made since (UTC times).

| time | market | side | holders | action | why |
|---|---|---|---|---|---|
| 12-17 02:13 | [[BTC]] | short | 6 | hold | already open |
| 12-17 02:13 | [[ETH]] | short | 6 | skip | moves with open BTC (corr 0.89) |
| 12-17 02:13 | [[HYPE]] | short | 3 | skip | below entry bar (4+ holders, 75%+ agree) |

## Closed trades
| market | side | opened | closed | entry | exit | PnL | reason |
|---|---|---|---|---|---|---|---|
| – | none yet | | | | | | |
