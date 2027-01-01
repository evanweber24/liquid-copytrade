---
tags: [paper-trading]
updated: 2027-01-01
---
# Paper Trading

Simulated only. No real orders are placed. Written by the daily job after the data pull.

**Equity:** $442 (started at $500, -11.6%) · **Closed trades:** 9, 3 won

## Rules
- Enter only when 4+ top traders hold it and 75%+ agree. Otherwise no trade.
- 3x leverage, equity split across up to 3 positions, none moving together (daily-return correlation under 0.7).
- Stop-loss at 10% of margin (3.33% of price). Exit when holders drop below 2 or agreement below 55%.
- Fees 0.095% a side, 0.05% slippage, hourly funding.

## Open positions
| market | side | opened | entry | stop | size | funding |
|---|---|---|---|---|---|---|
| [[BTC]] | short | 2027-01-01 | 49107 | 50743.9 | $441 | +0.02 |

## Latest decisions
Every signal from the morning run, plus any trade the 15-minute checker made since (UTC times).

| time | market | side | holders | action | why |
|---|---|---|---|---|---|
| 12-21 22:07 | [[BTC]] | short | 4 | hold | already open |
| 12-21 22:07 | [[ZEC]] | short | 3 | skip | below entry bar (4+ holders, 75%+ agree) |
| 12-22 13:11 | [[BTC]] | short |  | close | consensus faded: only 1 holders, 100% agree; pnl +14.09 |
| 12-22 20:30 | [[ETH]] | short | 4 | open | $462 at 3x, stop 1556.66 |
| 12-22 20:32 | [[ETH]] | short |  | close | consensus faded: consensus flipped to long; pnl +0.66 |
| 12-28 07:46 | [[HYPE]] | short | 4 | open | $463 at 3x, stop 69.7786 |
| 12-28 14:36 | [[HYPE]] | short |  | close | consensus faded: consensus flipped to long; pnl -7.59 |
| 12-28 16:48 | [[BTC]] | long | 4 | open | $455 at 3x, stop 46880.4 |
| 12-28 23:53 | [[BTC]] | long |  | close | consensus faded: only 2 holders, 50% agree; pnl +4.31 |
| 12-29 07:31 | XMR | short | 4 | open | $460 at 3x, stop 405.025 |
| 12-29 21:20 | XMR | short |  | close | consensus faded: consensus flipped to long; pnl -2.34 |
| 12-30 00:22 | [[HYPE]] | short | 4 | open | $457 at 3x, stop 66.9292 |
| 12-31 00:37 | [[HYPE]] | short |  | close | stop-loss; pnl -16.04 |
| 01-01 16:55 | [[BTC]] | short | 5 | open | $441 at 3x, stop 50743.9 |

## Closed trades
| market | side | opened | closed | entry | exit | PnL | reason |
|---|---|---|---|---|---|---|---|
| [[HYPE]] | short | 2026-12-30 | 2026-12-31 | 64.7702 | 66.9305 | -16.04 | stop-loss |
| XMR | short | 2026-12-29 | 2026-12-29 | 391.96 | 393.275 | -2.34 | consensus faded: consensus flipped to long |
| [[BTC]] | long | 2026-12-28 | 2026-12-28 | 48497 | 49053 | +4.31 | consensus faded: only 2 holders, 50% agree |
| [[HYPE]] | short | 2026-12-28 | 2026-12-28 | 67.5276 | 68.5124 | -7.59 | consensus faded: consensus flipped to long |
| [[ETH]] | short | 2026-12-22 | 2026-12-22 | 1506.45 | 1501.45 | +0.66 | consensus faded: consensus flipped to long |
| [[BTC]] | short | 2026-12-20 | 2026-12-22 | 46753.1 | 45209.9 | +14.09 | consensus faded: only 1 holders, 100% agree |
| [[HYPE]] | long | 2026-12-17 | 2026-12-17 | 65.4407 | 63.2277 | -17.24 | stop-loss |
| [[ETH]] | short | 2026-12-17 | 2026-12-18 | 1485.76 | 1535.33 | -16.93 | stop-loss |
| [[BTC]] | short | 2026-12-17 | 2026-12-17 | 44898.5 | 46418.4 | -17.80 | stop-loss |

## Account 2: mirror the top traders
Holds a blend of what the top 25 traders hold (score-weighted, skipping anyone above 7x), at half their exposure and never more than 3x in total. Rebalanced once a day; a market is only traded when it's more than 15% of equity off target. Picked by the overnight backtest research: it was the only approach that made money in both halves of the 158-day test.

**Equity:** $472 (-5.5%) · **Exposure:** 1.08x gross, -0.64x net

| market | side | size | share of equity |
|---|---|---|---|
| [[SOL]] | short | $17 | -4% |
| xyz:XYZ100 | short | $88 | -19% |
| [[BTC]] | short | $91 | -19% |
| [[ETH]] | long | $21 | +5% |
| [[HYPE]] | short | $104 | -22% |
| STRK | short | $108 | -23% |
| xyz:PURRDAT | long | $83 | +18% |

Last rebalance: 2026-12-21 22:07 UTC, 1 trades, $0.09 in fees and slippage

## Account 3: copy new trades within a minute
Never adopts positions a trader already held. Each of the top 25 traders gets 1/25 of our equity; when one opens, adds, cuts or closes a position, we do the same share within about a minute, at our own (later) price. Total exposure capped at 3x. Charged Hyperliquid's 0.045% fee plus order-book cost since 12-18 20:20 UTC (Liquid-style 0.095% before), to compare fast copying with Account 4 at the same cost.

**Equity:** $489 (-2.3%) · **Exposure:** 0.20x gross, -0.19x net · watching 25 traders

| market | side | size | share of equity |
|---|---|---|---|
| [[ZEC]] | long | $2 | +0% |
| PENGU | short | $97 | -20% |

Latest copied moves (UTC):

| time | trader | market | what they did | our size after |
|---|---|---|---|---|
| 01-01 20:23 | 0x6fdc… | PENGU | opened | $97 |
| 01-01 20:02 | 0xc481… | [[ZEC]] | added | $2 |
| 01-01 19:20 | 0xc481… | [[ZEC]] | added | $2 |
| 01-01 19:19 | 0xc481… | [[ZEC]] | added | $2 |
| 01-01 19:04 | 0xc481… | [[ZEC]] | cut | $2 |
| 01-01 17:59 | 0x4a0b… | xyz:SOXS | added | $1 |
| 01-01 17:58 | 0x4a0b… | xyz:SOXL | added | $1 |
| 01-01 17:43 | 0xc481… | [[ZEC]] | added | $2 |
| 01-01 17:41 | 0xc481… | [[ZEC]] | added | $2 |
| 01-01 17:40 | 0xc481… | [[ZEC]] | added | $2 |
| 01-01 17:14 | 0xc481… | PUMP | opened | $0 |
| 01-01 17:13 | 0xc481… | [[ZEC]] | added | $2 |

## Account 4: low-fee copy of the stricter picks
Top 25 traders with 90-day return 20%+ and drawdown 10% or less, ranked by Sharpe. Each trader is scaled by their own usual position size (30-day median), not their account value. Adjusts every 4 hours, only markets more than 3% off target. Charged Hyperliquid's 0.045% fee plus each market's order-book cost. Total exposure capped at 3x.

**Equity:** $498 (-0.3%) · **Exposure:** 0.10x gross, -0.06x net · 25 traders · **Costs paid:** $0.25

| market | side | size | share of equity |
|---|---|---|---|
| [[BTC]] | short | $3 | -1% |
| [[ETH]] | short | $1 | -0% |
| xyz:EWY | long | $0 | +0% |
| [[ZEC]] | short | $2 | -0% |
| xyz:SKHX | long | $2 | +0% |
| xyz:CL | short | $17 | -3% |
| PURR | short | $5 | -1% |
| xyz:SKHY | short | $2 | -0% |
| [[HYPE]] | short | $9 | -2% |
| xyz:PURRDAT | long | $9 | +2% |

Last adjustment: 12-21 10:25 UTC, 1 trades, $0.01 in costs

## How closely we follow them
Since 2026-12-17, measured at each daily run. The traders' number is what they made on their own accounts; ours are at our own prices, after costs, at our smaller size, so a gap is expected. A gap that keeps growing means the copying itself is losing money.

| | return | gap vs traders |
|---|---|---|
| Traders we follow (avg, time-weighted) | +13.7% | – |
| Account 1: consensus | -5.2% | -18.9% |
| Account 2: mirror | -2.1% | -15.8% |
| Account 3: copy new trades | -1.9% | -15.6% |
| Account 4: low-fee copy | +0.1% | -13.6% |
