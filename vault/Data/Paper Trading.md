---
tags: [paper-trading]
updated: 2026-12-24
---
# Paper Trading

Simulated only. No real orders are placed. Written by the daily job after the data pull.

**Equity:** $463 (started at $500, -7.4%) · **Closed trades:** 5, 2 won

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
| 12-22 20:29 | [[BTC]] | short | 4 | skip | closed in the last 24 hours |
| 12-22 20:29 | [[ETH]] | short | 4 | open | $462 at 3x, stop 1556.66 |
| 12-22 20:32 | [[ETH]] | short | 2 | close | consensus faded: consensus flipped to long; pnl +0.66 |

## Closed trades
| market | side | opened | closed | entry | exit | PnL | reason |
|---|---|---|---|---|---|---|---|
| [[ETH]] | short | 2026-12-22 | 2026-12-22 | 1506.45 | 1501.45 | +0.66 | consensus faded: consensus flipped to long |
| [[BTC]] | short | 2026-12-20 | 2026-12-22 | 46753.1 | 45209.9 | +14.09 | consensus faded: only 1 holders, 100% agree |
| [[HYPE]] | long | 2026-12-17 | 2026-12-17 | 65.4407 | 63.2277 | -17.24 | stop-loss |
| [[ETH]] | short | 2026-12-17 | 2026-12-18 | 1485.76 | 1535.33 | -16.93 | stop-loss |
| [[BTC]] | short | 2026-12-17 | 2026-12-17 | 44898.5 | 46418.4 | -17.80 | stop-loss |

## Account 2: mirror the top traders
Holds a blend of what the top 25 traders hold (score-weighted, skipping anyone above 7x), at half their exposure and never more than 3x in total. Rebalanced once a day; a market is only traded when it's more than 15% of equity off target. Picked by the overnight backtest research: it was the only approach that made money in both halves of the 158-day test.

**Equity:** $476 (-4.7%) · **Exposure:** 0.96x gross, -0.57x net

| market | side | size | share of equity |
|---|---|---|---|
| xyz:ORCL | long | $91 | +19% |
| [[BTC]] | short | $165 | -35% |
| [[SOL]] | short | $199 | -42% |

Last rebalance: 2026-12-23 20:07 UTC, 3 trades, $0.42 in fees and slippage

## Account 3: copy new trades within a minute
Never adopts positions a trader already held. Each of the top 25 traders gets 1/25 of our equity; when one opens, adds, cuts or closes a position, we do the same share within about a minute, at our own (later) price. Total exposure capped at 3x. Charged Hyperliquid's 0.045% fee plus order-book cost since 12-18 20:20 UTC (Liquid-style 0.095% before), to compare fast copying with Account 4 at the same cost.

**Equity:** $494 (-1.3%) · **Exposure:** 0.49x gross, -0.36x net · watching 25 traders

| market | side | size | share of equity |
|---|---|---|---|
| UNI | long | $0 | +0% |
| xyz:ORCL | long | $8 | +2% |
| ALGO | long | $0 | +0% |
| ATOM | short | $5 | -1% |
| AXS | long | $0 | +0% |
| [[BTC]] | short | $26 | -5% |
| COMP | short | $12 | -2% |
| FET | short | $3 | -1% |
| GMT | long | $0 | +0% |
| ICP | short | $7 | -1% |
| INJ | short | $7 | -1% |
| NEAR | short | $15 | -3% |
| PAXG | short | $11 | -2% |
| SNX | short | $6 | -1% |
| [[ZEC]] | short | $28 | -6% |
| SKY | short | $5 | -1% |
| FIL | long | $1 | +0% |
| xyz:PLTR | long | $22 | +4% |
| xyz:XYZ100 | short | $20 | -4% |
| xyz:SP500 | short | $65 | -13% |

Latest copied moves (UTC):

| time | trader | market | what they did | our size after |
|---|---|---|---|---|
| 12-24 17:27 | 0x0a39… | xyz:SP500 | opened | $65 |
| 12-24 16:37 | 0x0a39… | xyz:SP500 | closed | $0 |
| 12-24 16:26 | 0x0a39… | xyz:SP500 | opened | $0 |
| 12-24 14:48 | 0x0ddf… | xyz:XYZ100 | added | $20 |
| 12-24 14:39 | 0xc9b2… | xyz:PLTR | added | $22 |
| 12-24 14:38 | 0x0ddf… | xyz:XYZ100 | added | $19 |
| 12-24 14:34 | 0xc9b2… | xyz:PLTR | opened | $16 |
| 12-24 14:31 | 0x0ddf… | xyz:XYZ100 | added | $18 |
| 12-24 14:20 | 0x0ddf… | xyz:XYZ100 | added | $17 |
| 12-24 14:13 | 0x0ddf… | xyz:XYZ100 | added | $16 |
| 12-24 14:03 | 0x0ddf… | xyz:XYZ100 | added | $15 |
| 12-24 13:56 | 0x0ddf… | xyz:XYZ100 | added | $14 |

## Account 4: low-fee copy of the stricter picks
Top 25 traders with 90-day return 20%+ and drawdown 10% or less, ranked by Sharpe. Each trader is scaled by their own usual position size (30-day median), not their account value. Adjusts every 4 hours, only markets more than 3% off target. Charged Hyperliquid's 0.045% fee plus each market's order-book cost. Total exposure capped at 3x.

**Equity:** $498 (-0.4%) · **Exposure:** 0.12x gross, -0.01x net · 25 traders · **Costs paid:** $0.34

| market | side | size | share of equity |
|---|---|---|---|
| [[BTC]] | short | $2 | -0% |
| [[ETH]] | short | $1 | -0% |
| xyz:SKHY | short | $23 | -5% |
| xyz:EWY | long | $0 | +0% |
| xyz:SKHX | long | $23 | +5% |
| [[ZEC]] | short | $2 | -0% |
| [[HYPE]] | short | $4 | -1% |
| xyz:PURRDAT | long | $4 | +1% |

Last adjustment: 12-23 22:02 UTC, 1 trades, $0.00 in costs

## How closely we follow them
Since 2026-12-17, measured at each daily run. The traders' number is what they made on their own accounts; ours are at our own prices, after costs, at our smaller size, so a gap is expected. A gap that keeps growing means the copying itself is losing money.

| | return | gap vs traders |
|---|---|---|
| Traders we follow (avg, time-weighted) | +1.8% | – |
| Account 1: consensus | -4.0% | -5.8% |
| Account 2: mirror | -0.8% | -2.6% |
| Account 3: copy new trades | -0.2% | -2.0% |
| Account 4: low-fee copy | -0.3% | -2.1% |
