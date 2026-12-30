---
tags: [paper-trading]
updated: 2026-12-30
---
# Paper Trading

Simulated only. No real orders are placed. Written by the daily job after the data pull.

**Equity:** $459 (started at $500, -8.2%) · **Closed trades:** 8, 3 won

## Rules
- Enter only when 4+ top traders hold it and 75%+ agree. Otherwise no trade.
- 3x leverage, equity split across up to 3 positions, none moving together (daily-return correlation under 0.7).
- Stop-loss at 10% of margin (3.33% of price). Exit when holders drop below 2 or agreement below 55%.
- Fees 0.095% a side, 0.05% slippage, hourly funding.

## Open positions
| market | side | opened | entry | stop | size | funding |
|---|---|---|---|---|---|---|
| [[HYPE]] | short | 2026-12-30 | 64.7702 | 66.9292 | $457 | +0.09 |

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
| 12-29 21:19 | XMR | short | 1 | close | consensus faded: consensus flipped to long; pnl -2.34 |
| 12-30 00:22 | [[HYPE]] | short | 4 | open | $457 at 3x, stop 66.9292 |

## Closed trades
| market | side | opened | closed | entry | exit | PnL | reason |
|---|---|---|---|---|---|---|---|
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

**Equity:** $486 (-2.8%) · **Exposure:** 1.00x gross, -0.60x net

| market | side | size | share of equity |
|---|---|---|---|
| [[SOL]] | short | $16 | -3% |
| xyz:XYZ100 | short | $89 | -18% |
| [[BTC]] | short | $89 | -18% |
| [[ETH]] | long | $21 | +4% |
| [[HYPE]] | short | $93 | -19% |
| STRK | short | $100 | -20% |
| xyz:PURRDAT | long | $76 | +16% |

Last rebalance: 2026-12-30 20:42 UTC, 3 trades, $0.24 in fees and slippage

## Account 3: copy new trades within a minute
Never adopts positions a trader already held. Each of the top 25 traders gets 1/25 of our equity; when one opens, adds, cuts or closes a position, we do the same share within about a minute, at our own (later) price. Total exposure capped at 3x. Charged Hyperliquid's 0.045% fee plus order-book cost since 12-18 20:20 UTC (Liquid-style 0.095% before), to compare fast copying with Account 4 at the same cost.

**Equity:** $491 (-1.7%) · **Exposure:** 0.34x gross, -0.15x net · watching 25 traders

| market | side | size | share of equity |
|---|---|---|---|
| xyz:XYZ100 | short | $20 | -4% |
| STRK | short | $54 | -11% |
| [[HYPE]] | short | $44 | -9% |
| xyz:PURRDAT | long | $46 | +9% |

Latest copied moves (UTC):

| time | trader | market | what they did | our size after |
|---|---|---|---|---|
| 12-30 20:42 | 0x22c6… | xyz:GOLD | left watchlist | $0 |
| 12-30 20:42 | 0x22c6… | [[SOL]] | left watchlist | $0 |
| 12-30 18:19 | 0x0a39… | [[HYPE]] | closed | $0 |
| 12-30 18:18 | 0x0a39… | [[HYPE]] | cut | $0 |
| 12-30 18:17 | 0x0a39… | [[HYPE]] | cut | $0 |
| 12-30 18:16 | 0x0a39… | [[HYPE]] | added | $0 |
| 12-30 18:15 | 0x0a39… | [[HYPE]] | opened | $0 |
| 12-30 18:02 | 0xc360… | LINK | added | $0 |
| 12-30 18:01 | 0x22c6… | [[SOL]] | opened | $22 |
| 12-30 17:58 | 0xc360… | LINK | opened | $0 |
| 12-30 16:40 | 0x22c6… | xyz:GOLD | added | $17 |
| 12-30 16:38 | 0xe1b4… | NEAR | closed | $0 |

## Account 4: low-fee copy of the stricter picks
Top 25 traders with 90-day return 20%+ and drawdown 10% or less, ranked by Sharpe. Each trader is scaled by their own usual position size (30-day median), not their account value. Adjusts every 4 hours, only markets more than 3% off target. Charged Hyperliquid's 0.045% fee plus each market's order-book cost. Total exposure capped at 3x.

**Equity:** $500 (+0.0%) · **Exposure:** 0.30x gross, -0.05x net · 25 traders · **Costs paid:** $0.97

| market | side | size | share of equity |
|---|---|---|---|
| [[BTC]] | short | $2 | -0% |
| [[ETH]] | short | $1 | -0% |
| xyz:EWY | long | $0 | +0% |
| [[ZEC]] | short | $2 | -0% |
| xyz:SKHX | long | $2 | +0% |
| xyz:CL | short | $16 | -3% |
| PURR | short | $5 | -1% |
| xyz:SKHY | short | $2 | -0% |
| [[HYPE]] | short | $60 | -12% |
| xyz:PURRDAT | long | $61 | +12% |

Last adjustment: 12-30 21:11 UTC, 2 trades, $0.07 in costs

## How closely we follow them
Since 2026-12-17, measured at each daily run. The traders' number is what they made on their own accounts; ours are at our own prices, after costs, at our smaller size, so a gap is expected. A gap that keeps growing means the copying itself is losing money.

| | return | gap vs traders |
|---|---|---|
| Traders we follow (avg, time-weighted) | +13.7% | – |
| Account 1: consensus | -5.2% | -18.9% |
| Account 2: mirror | -2.1% | -15.8% |
| Account 3: copy new trades | -1.9% | -15.6% |
| Account 4: low-fee copy | +0.1% | -13.6% |
