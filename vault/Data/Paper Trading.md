---
tags: [paper-trading]
updated: 2026-12-20
---
# Paper Trading

Simulated only. No real orders are placed. Written by the daily job after the data pull.

**Equity:** $448 (started at $500, -10.4%) · **Closed trades:** 3, 0 won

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
| 12-18 18:47 | [[BTC]] | short | 4 | skip | stopped out in the last 3 days |
| 12-18 18:47 | [[ETH]] | short | 4 | hold | already open |
| 12-18 21:56 | [[ETH]] | short |  | close | stop-loss; pnl -16.93 |

## Closed trades
| market | side | opened | closed | entry | exit | PnL | reason |
|---|---|---|---|---|---|---|---|
| [[HYPE]] | long | 2026-12-17 | 2026-12-17 | 65.4407 | 63.2277 | -17.24 | stop-loss |
| [[ETH]] | short | 2026-12-17 | 2026-12-18 | 1485.76 | 1535.33 | -16.93 | stop-loss |
| [[BTC]] | short | 2026-12-17 | 2026-12-17 | 44898.5 | 46418.4 | -17.80 | stop-loss |

## Account 2: mirror the top traders
Holds a blend of what the top 25 traders hold (score-weighted, skipping anyone above 7x), at half their exposure and never more than 3x in total. Rebalanced once a day; a market is only traded when it's more than 15% of equity off target. Picked by the overnight backtest research: it was the only approach that made money in both halves of the 158-day test.

**Equity:** $491 (-1.8%) · **Exposure:** 0.60x gross, +0.28x net

| market | side | size | share of equity |
|---|---|---|---|
| xyz:NVDA | long | $93 | +19% |
| xyz:ORCL | long | $91 | +19% |
| [[ETH]] | long | $34 | +7% |
| [[BTC]] | short | $79 | -16% |

Last rebalance: 2026-12-19 18:20 UTC, 1 trades, $0.20 in fees and slippage

## Account 3: copy new trades within a minute
Never adopts positions a trader already held. Each of the top 25 traders gets 1/25 of our equity; when one opens, adds, cuts or closes a position, we do the same share within about a minute, at our own (later) price. Total exposure capped at 3x. Charged Hyperliquid's 0.045% fee plus order-book cost since 12-18 20:20 UTC (Liquid-style 0.095% before), to compare fast copying with Account 4 at the same cost.

**Equity:** $498 (-0.5%) · **Exposure:** 0.53x gross, -0.46x net · watching 25 traders

| market | side | size | share of equity |
|---|---|---|---|
| [[ETH]] | short | $48 | -10% |
| xyz:ORCL | long | $14 | +3% |
| COMP | short | $4 | -1% |
| NEAR | short | $15 | -3% |
| UNI | long | $2 | +0% |
| ALGO | short | $10 | -2% |
| FET | short | $13 | -3% |
| GMT | short | $4 | -1% |
| RUNE | short | $10 | -2% |
| ZEC | short | $29 | -6% |
| PAXG | short | $23 | -5% |
| POL | short | $7 | -1% |
| [[HYPE]] | short | $82 | -16% |

Latest copied moves (UTC):

| time | trader | market | what they did | our size after |
|---|---|---|---|---|
| 12-20 12:28 | 0x0a39… | [[HYPE]] | opened | $82 |
| 12-20 11:58 | 0x102c… | xyz:BMNR | opened | $0 |
| 12-20 11:16 | 0x102c… | MORPHO | closed | $0 |
| 12-20 11:16 | 0x102c… | MON | closed | $0 |
| 12-20 11:15 | 0x102c… | STRK | closed | $0 |
| 12-20 10:25 | 0x314d… | [[BTC]] | added | $0 |
| 12-20 09:03 | 0x314d… | [[HYPE]] | opened | $0 |
| 12-20 07:51 | 0x0a39… | [[HYPE]] | closed | $0 |
| 12-20 07:50 | 0x0a39… | [[HYPE]] | cut | $6 |
| 12-20 07:49 | 0x0a39… | [[HYPE]] | added | $12 |
| 12-20 07:47 | 0x0a39… | [[HYPE]] | added | $12 |
| 12-20 07:41 | 0x0a39… | [[HYPE]] | opened | $0 |

## Account 4: low-fee copy of the stricter picks
Top 25 traders with 90-day return 20%+ and drawdown 10% or less, ranked by Sharpe. Each trader is scaled by their own usual position size (30-day median), not their account value. Adjusts every 4 hours, only markets more than 3% off target. Charged Hyperliquid's 0.045% fee plus each market's order-book cost. Total exposure capped at 3x.

**Equity:** $501 (+0.2%) · **Exposure:** 0.13x gross, -0.04x net · 25 traders · **Costs paid:** $0.13

| market | side | size | share of equity |
|---|---|---|---|
| ZEC | short | $15 | -3% |
| [[BTC]] | short | $2 | -0% |
| [[ETH]] | short | $1 | -0% |
| XMR | long | $6 | +1% |
| xyz:SKHY | short | $24 | -5% |
| xyz:SKHX | long | $16 | +3% |
| xyz:EWY | long | $0 | +0% |

Last adjustment: 12-20 02:37 UTC, 1 trades, $0.01 in costs

## How closely we follow them
Since 2026-12-17, measured at each daily run. The traders' number is what they made on their own accounts; ours are at our own prices, after costs, at our smaller size, so a gap is expected. A gap that keeps growing means the copying itself is losing money.

| | return | gap vs traders |
|---|---|---|
| Traders we follow (avg, time-weighted) | -1.6% | – |
| Account 1: consensus | -7.1% | -5.5% |
| Account 2: mirror | -0.5% | +1.1% |
| Account 3: copy new trades | -0.4% | +1.1% |
| Account 4: low-fee copy | +0.2% | +1.8% |
