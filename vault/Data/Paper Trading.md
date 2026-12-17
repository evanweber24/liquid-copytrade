---
tags: [paper-trading]
updated: 2026-12-17
---
# Paper Trading

Simulated only. No real orders are placed. Written by the daily job after the data pull.

**Equity:** $482 (started at $500, -3.6%) · **Closed trades:** 1, 0 won

## Rules
- Enter only when 4+ top traders hold it and 75%+ agree. Otherwise no trade.
- 3x leverage, equity split across up to 3 positions, none moving together (daily-return correlation under 0.7).
- Stop-loss at 10% of margin (3.33% of price). Exit when holders drop below 2 or agreement below 55%.
- Fees 0.095% a side, 0.05% slippage, hourly funding.

## Open positions
| market | side | opened | entry | stop | size | funding |
|---|---|---|---|---|---|---|
| – | none | | | | | |

## Latest decisions
Every signal from the morning run, plus any trade the 15-minute checker made since (UTC times).

| time | market | side | holders | action | why |
|---|---|---|---|---|---|
| 12-17 05:23 | [[BTC]] | short | 6 | hold | already open |
| 12-17 05:23 | [[ETH]] | short | 6 | skip | moves with open BTC (corr 0.89) |
| 12-17 05:23 | [[HYPE]] | short | 3 | skip | below entry bar (4+ holders, 75%+ agree) |
| 12-17 17:15 | [[BTC]] | short |  | close | stop-loss; pnl -17.80 |

## Closed trades
| market | side | opened | closed | entry | exit | PnL | reason |
|---|---|---|---|---|---|---|---|
| [[BTC]] | short | 2026-12-17 | 2026-12-17 | 44898.5 | 46418.4 | -17.80 | stop-loss |

## Account 2: mirror the top traders
Holds a blend of what the top 25 traders hold (score-weighted, skipping anyone above 7x), at half their exposure and never more than 3x in total. Rebalanced once a day; a market is only traded when it's more than 15% of equity off target. Picked by the overnight backtest research: it was the only approach that made money in both halves of the 158-day test.

**Equity:** $492 (-1.6%) · **Exposure:** 1.20x gross, -0.47x net

| market | side | size | share of equity |
|---|---|---|---|
| [[BTC]] | short | $226 | -46% |
| [[ETH]] | short | $185 | -38% |
| xyz:NVDA | long | $90 | +18% |
| xyz:ORCL | long | $90 | +18% |

Last rebalance: 2026-12-17 05:23 UTC, 4 trades, $0.82 in fees and slippage
