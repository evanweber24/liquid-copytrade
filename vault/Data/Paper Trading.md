---
tags: [paper-trading]
updated: 2026-12-29
---
# Paper Trading

Simulated only. No real orders are placed. Written by the daily job after the data pull.

**Equity:** $458 (started at $500, -8.4%) · **Closed trades:** 7, 3 won

## Rules
- Enter only when 4+ top traders hold it and 75%+ agree. Otherwise no trade.
- 3x leverage, equity split across up to 3 positions, none moving together (daily-return correlation under 0.7).
- Stop-loss at 10% of margin (3.33% of price). Exit when holders drop below 2 or agreement below 55%.
- Fees 0.095% a side, 0.05% slippage, hourly funding.

## Open positions
| market | side | opened | entry | stop | size | funding |
|---|---|---|---|---|---|---|
| XMR | short | 2026-12-29 | 391.96 | 405.025 | $459 | +0.07 |

## Latest decisions
Every signal from the morning run, plus any trade the 15-minute checker made since (UTC times).

| time | market | side | holders | action | why |
|---|---|---|---|---|---|
| 12-22 20:29 | [[BTC]] | short | 4 | skip | closed in the last 24 hours |
| 12-22 20:29 | [[ETH]] | short | 4 | open | $462 at 3x, stop 1556.66 |
| 12-22 20:32 | [[ETH]] | short | 2 | close | consensus faded: consensus flipped to long; pnl +0.66 |
| 12-28 07:46 | [[HYPE]] | short | 4 | open | $463 at 3x, stop 69.7786 |
| 12-28 14:36 | [[HYPE]] | short | 4 | close | consensus faded: consensus flipped to long; pnl -7.59 |
| 12-28 16:48 | [[BTC]] | long | 4 | open | $455 at 3x, stop 46880.4 |
| 12-28 23:52 | [[BTC]] | long | 2 | close | consensus faded: only 2 holders, 50% agree; pnl +4.31 |
| 12-29 07:31 | XMR | short | 4 | open | $459 at 3x, stop 405.025 |

## Closed trades
| market | side | opened | closed | entry | exit | PnL | reason |
|---|---|---|---|---|---|---|---|
| [[BTC]] | long | 2026-12-28 | 2026-12-28 | 48497 | 49053 | +4.31 | consensus faded: only 2 holders, 50% agree |
| [[HYPE]] | short | 2026-12-28 | 2026-12-28 | 67.5276 | 68.5124 | -7.59 | consensus faded: consensus flipped to long |
| [[ETH]] | short | 2026-12-22 | 2026-12-22 | 1506.45 | 1501.45 | +0.66 | consensus faded: consensus flipped to long |
| [[BTC]] | short | 2026-12-20 | 2026-12-22 | 46753.1 | 45209.9 | +14.09 | consensus faded: only 1 holders, 100% agree |
| [[HYPE]] | long | 2026-12-17 | 2026-12-17 | 65.4407 | 63.2277 | -17.24 | stop-loss |
| [[ETH]] | short | 2026-12-17 | 2026-12-18 | 1485.76 | 1535.33 | -16.93 | stop-loss |
| [[BTC]] | short | 2026-12-17 | 2026-12-17 | 44898.5 | 46418.4 | -17.80 | stop-loss |

## Account 2: mirror the top traders
Holds a blend of what the top 25 traders hold (score-weighted, skipping anyone above 7x), at half their exposure and never more than 3x in total. Rebalanced once a day; a market is only traded when it's more than 15% of equity off target. Picked by the overnight backtest research: it was the only approach that made money in both halves of the 158-day test.

**Equity:** $483 (-3.5%) · **Exposure:** 0.52x gross, -0.52x net

| market | side | size | share of equity |
|---|---|---|---|
| [[ETH]] | short | $78 | -16% |
| [[SOL]] | short | $16 | -3% |
| xyz:XYZ100 | short | $90 | -19% |
| [[ZEC]] | short | $65 | -14% |

Last rebalance: 2026-12-28 23:52 UTC, 2 trades, $0.21 in fees and slippage

## Account 3: copy new trades within a minute
Never adopts positions a trader already held. Each of the top 25 traders gets 1/25 of our equity; when one opens, adds, cuts or closes a position, we do the same share within about a minute, at our own (later) price. Total exposure capped at 3x. Charged Hyperliquid's 0.045% fee plus order-book cost since 12-18 20:20 UTC (Liquid-style 0.095% before), to compare fast copying with Account 4 at the same cost.

**Equity:** $495 (-1.1%) · **Exposure:** 0.46x gross, -0.11x net · watching 25 traders

| market | side | size | share of equity |
|---|---|---|---|
| xyz:XYZ100 | short | $20 | -4% |
| [[ETH]] | short | $28 | -6% |
| XMR | short | $4 | -1% |
| VVV | short | $4 | -1% |
| SUI | short | $2 | -0% |
| ADA | short | $1 | -0% |
| AVAX | short | $2 | -0% |
| NEAR | long | $2 | +0% |
| ALGO | long | $1 | +0% |
| UNI | long | $1 | +0% |
| xyz:SILVER | long | $20 | +4% |
| STRK | short | $25 | -5% |
| [[HYPE]] | short | $56 | -11% |
| xyz:PURRDAT | long | $56 | +11% |
| xyz:DRAM | long | $6 | +1% |

Latest copied moves (UTC):

| time | trader | market | what they did | our size after |
|---|---|---|---|---|
| 12-29 20:33 | 0x6434… | xyz:DRAM | added | $6 |
| 12-29 20:32 | 0x6434… | xyz:DRAM | added | $4 |
| 12-29 20:31 | 0x6434… | xyz:DRAM | added | $3 |
| 12-29 20:30 | 0x6434… | xyz:DRAM | opened | $1 |
| 12-29 20:20 | 0x6434… | xyz:DRAM | closed | $0 |
| 12-29 20:19 | 0x6434… | xyz:DRAM | cut | $0 |
| 12-29 20:17 | 0x6434… | xyz:DRAM | cut | $0 |
| 12-29 20:12 | 0x0a39… | [[HYPE]] | closed | $0 |
| 12-29 20:11 | 0x8eef… | xyz:PURRDAT | added | $56 |
| 12-29 20:11 | 0x8eef… | [[HYPE]] | added | $56 |
| 12-29 20:07 | 0x0a39… | [[HYPE]] | opened | $0 |
| 12-29 20:05 | 0x8eef… | xyz:PURRDAT | added | $53 |

## Account 4: low-fee copy of the stricter picks
Top 25 traders with 90-day return 20%+ and drawdown 10% or less, ranked by Sharpe. Each trader is scaled by their own usual position size (30-day median), not their account value. Adjusts every 4 hours, only markets more than 3% off target. Charged Hyperliquid's 0.045% fee plus each market's order-book cost. Total exposure capped at 3x.

**Equity:** $500 (+0.0%) · **Exposure:** 0.18x gross, -0.08x net · 25 traders · **Costs paid:** $0.85

| market | side | size | share of equity |
|---|---|---|---|
| [[BTC]] | short | $2 | -0% |
| [[ETH]] | short | $1 | -0% |
| xyz:EWY | long | $0 | +0% |
| [[ZEC]] | short | $2 | -0% |
| xyz:SKHX | long | $2 | +0% |
| xyz:CL | short | $16 | -3% |
| PURR | short | $5 | -1% |
| xyz:PURRDAT | long | $22 | +4% |
| [[HYPE]] | short | $36 | -7% |
| xyz:SKHY | short | $2 | -0% |

Last adjustment: 12-29 17:13 UTC, 2 trades, $0.02 in costs

## How closely we follow them
Since 2026-12-17, measured at each daily run. The traders' number is what they made on their own accounts; ours are at our own prices, after costs, at our smaller size, so a gap is expected. A gap that keeps growing means the copying itself is losing money.

| | return | gap vs traders |
|---|---|---|
| Traders we follow (avg, time-weighted) | +3.5% | – |
| Account 1: consensus | -4.7% | -8.2% |
| Account 2: mirror | -2.4% | -6.0% |
| Account 3: copy new trades | -0.9% | -4.4% |
| Account 4: low-fee copy | -0.3% | -3.8% |
