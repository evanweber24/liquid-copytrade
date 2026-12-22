---
tags: [paper-trading]
updated: 2026-12-22
---
# Paper Trading

Simulated only. No real orders are placed. Written by the daily job after the data pull.

**Equity:** $462 (started at $500, -7.6%) · **Closed trades:** 4, 1 won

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
| 12-21 22:07 | [[BTC]] | short | 4 | hold | already open |
| 12-21 22:07 | [[ZEC]] | short | 3 | skip | below entry bar (4+ holders, 75%+ agree) |
| 12-22 13:11 | [[BTC]] | short | 1 | close | consensus faded: only 1 holders, 100% agree; pnl +14.09 |

## Closed trades
| market | side | opened | closed | entry | exit | PnL | reason |
|---|---|---|---|---|---|---|---|
| [[BTC]] | short | 2026-12-20 | 2026-12-22 | 46753.1 | 45209.9 | +14.09 | consensus faded: only 1 holders, 100% agree |
| [[HYPE]] | long | 2026-12-17 | 2026-12-17 | 65.4407 | 63.2277 | -17.24 | stop-loss |
| [[ETH]] | short | 2026-12-17 | 2026-12-18 | 1485.76 | 1535.33 | -16.93 | stop-loss |
| [[BTC]] | short | 2026-12-17 | 2026-12-17 | 44898.5 | 46418.4 | -17.80 | stop-loss |

## Account 2: mirror the top traders
Holds a blend of what the top 25 traders hold (score-weighted, skipping anyone above 7x), at half their exposure and never more than 3x in total. Rebalanced once a day; a market is only traded when it's more than 15% of equity off target. Picked by the overnight backtest research: it was the only approach that made money in both halves of the 158-day test.

**Equity:** $493 (-1.4%) · **Exposure:** 0.59x gross, -0.10x net

| market | side | size | share of equity |
|---|---|---|---|
| xyz:ORCL | long | $89 | +18% |
| [[ETH]] | long | $32 | +6% |
| [[BTC]] | short | $171 | -35% |

Last rebalance: 2026-12-21 22:07 UTC, 1 trades, $0.09 in fees and slippage

## Account 3: copy new trades within a minute
Never adopts positions a trader already held. Each of the top 25 traders gets 1/25 of our equity; when one opens, adds, cuts or closes a position, we do the same share within about a minute, at our own (later) price. Total exposure capped at 3x. Charged Hyperliquid's 0.045% fee plus order-book cost since 12-18 20:20 UTC (Liquid-style 0.095% before), to compare fast copying with Account 4 at the same cost.

**Equity:** $510 (+2.0%) · **Exposure:** 0.37x gross, -0.34x net · watching 25 traders

| market | side | size | share of equity |
|---|---|---|---|
| ALGO | short | $11 | -2% |
| BIO | short | $9 | -2% |
| COMP | short | $6 | -1% |
| NEAR | short | $15 | -3% |
| RUNE | long | $0 | +0% |
| [[ZEC]] | short | $17 | -3% |
| AXS | short | $8 | -2% |
| GMT | short | $5 | -1% |
| ICP | short | $8 | -2% |
| PAXG | short | $13 | -3% |
| PENGU | short | $10 | -2% |
| SKY | short | $6 | -1% |
| UNI | long | $0 | +0% |
| ETC | short | $7 | -1% |
| INJ | short | $7 | -1% |
| LINK | short | $11 | -2% |
| xyz:SOXL | short | $14 | -3% |
| xyz:SMH | short | $20 | -4% |
| xyz:ORCL | long | $8 | +2% |
| XTEN | short | $12 | -2% |

Latest copied moves (UTC):

| time | trader | market | what they did | our size after |
|---|---|---|---|---|
| 12-22 14:33 | 0xb133… | XTEN | opened | $12 |
| 12-22 13:19 | 0xb133… | [[BTC]] | closed | $0 |
| 12-22 13:18 | 0xb133… | [[BTC]] | opened | $0 |
| 12-22 13:08 | 0xb133… | [[BTC]] | closed | $0 |
| 12-22 13:07 | 0xb133… | [[BTC]] | opened | $0 |
| 12-22 12:09 | 0xb133… | [[BTC]] | closed | $0 |
| 12-22 12:08 | 0xb133… | [[BTC]] | cut | $0 |
| 12-22 12:07 | 0xb133… | [[BTC]] | opened | $0 |
| 12-22 12:06 | 0xb133… | [[BTC]] | closed | $0 |
| 12-22 12:05 | 0xb133… | [[BTC]] | opened | $0 |
| 12-22 11:44 | 0xaf6f… | [[HYPE]] | closed | $0 |
| 12-22 11:43 | 0xaf6f… | [[HYPE]] | cut | $0 |

## Account 4: low-fee copy of the stricter picks
Top 25 traders with 90-day return 20%+ and drawdown 10% or less, ranked by Sharpe. Each trader is scaled by their own usual position size (30-day median), not their account value. Adjusts every 4 hours, only markets more than 3% off target. Charged Hyperliquid's 0.045% fee plus each market's order-book cost. Total exposure capped at 3x.

**Equity:** $503 (+0.6%) · **Exposure:** 0.14x gross, -0.03x net · 25 traders · **Costs paid:** $0.25

| market | side | size | share of equity |
|---|---|---|---|
| [[ZEC]] | short | $14 | -3% |
| [[BTC]] | short | $2 | -0% |
| [[ETH]] | short | $1 | -0% |
| XMR | long | $6 | +1% |
| xyz:SKHY | short | $23 | -4% |
| xyz:EWY | long | $0 | +0% |
| xyz:SKHX | long | $22 | +4% |
| [[HYPE]] | short | $4 | -1% |

Last adjustment: 12-22 14:13 UTC, 1 trades, $0.01 in costs

## How closely we follow them
Since 2026-12-17, measured at each daily run. The traders' number is what they made on their own accounts; ours are at our own prices, after costs, at our smaller size, so a gap is expected. A gap that keeps growing means the copying itself is losing money.

| | return | gap vs traders |
|---|---|---|
| Traders we follow (avg, time-weighted) | +1.8% | – |
| Account 1: consensus | -3.6% | -5.4% |
| Account 2: mirror | +0.7% | -1.1% |
| Account 3: copy new trades | +1.5% | -0.3% |
| Account 4: low-fee copy | +0.6% | -1.2% |
