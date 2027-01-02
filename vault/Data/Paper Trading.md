---
tags: [paper-trading]
updated: 2027-01-02
---
# Paper Trading

Simulated only. No real orders are placed. Written by the daily job after the data pull.

**Equity:** $459 (started at $500, -8.3%) · **Closed trades:** 9, 3 won

## Rules
- Enter only when 4+ top traders hold it and 75%+ agree. Otherwise no trade.
- 3x leverage, equity split across up to 3 positions, none moving together (daily-return correlation under 0.7).
- Stop-loss at 10% of margin (3.33% of price). Exit when holders drop below 2 or agreement below 55%.
- Fees 0.095% a side, 0.05% slippage, hourly funding.

## Open positions
| market | side | opened | entry | stop | size | funding |
|---|---|---|---|---|---|---|
| [[BTC]] | short | 2027-01-01 | 49107 | 50743.9 | $441 | +0.05 |

## Latest decisions
Every signal from the morning run, plus any trade the 15-minute checker made since (UTC times).

| time | market | side | holders | action | why |
|---|---|---|---|---|---|
| 01-02 19:31 | [[BTC]] | short | 6 | hold | already open |
| 01-02 19:31 | [[HYPE]] | short | 3 | skip | below entry bar (4+ holders, 75%+ agree) |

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

**Equity:** $479 (-4.2%) · **Exposure:** 1.30x gross, -0.65x net

| market | side | size | share of equity |
|---|---|---|---|
| [[SOL]] | short | $16 | -3% |
| [[HYPE]] | short | $100 | -21% |
| xyz:PURRDAT | long | $79 | +16% |
| STRK | long | $1 | +0% |
| BNB | short | $86 | -18% |
| [[BTC]] | short | $186 | -39% |
| [[ETH]] | short | $79 | -16% |
| xyz:BRENTOIL | long | $76 | +16% |

Last rebalance: 2027-01-02 19:31 UTC, 5 trades, $0.44 in fees and slippage

## Account 3: copy new trades within a minute
Never adopts positions a trader already held. Each of the top 25 traders gets 1/25 of our equity; when one opens, adds, cuts or closes a position, we do the same share within about a minute, at our own (later) price. Total exposure capped at 3x. Charged Hyperliquid's 0.045% fee plus order-book cost since 12-18 20:20 UTC (Liquid-style 0.095% before), to compare fast copying with Account 4 at the same cost.

**Equity:** $489 (-2.3%) · **Exposure:** 0.35x gross, -0.33x net · watching 25 traders

| market | side | size | share of equity |
|---|---|---|---|
| AVAX | short | $1 | -0% |
| xyz:SOXL | short | $2 | -0% |
| xyz:SOXS | short | $2 | -0% |
| ADA | short | $0 | -0% |
| [[SOL]] | short | $4 | -1% |
| STRK | long | $4 | +1% |
| [[BTC]] | short | $148 | -30% |
| [[ETH]] | short | $8 | -2% |

Latest copied moves (UTC):

| time | trader | market | what they did | our size after |
|---|---|---|---|---|
| 01-02 19:31 | 0x0ddf… | [[BTC]] | added | $141 |
| 01-02 19:31 | 0xe1b4… | xyz:SNDK | left watchlist | $0 |
| 01-02 19:31 | 0xb1b6… | [[ETH]] | left watchlist | $0 |
| 01-02 19:31 | 0x8bae… | xyz:SSI | left watchlist | $0 |
| 01-02 19:31 | 0x8bae… | ORDI | left watchlist | $0 |
| 01-02 19:31 | 0x696c… | WLD | left watchlist | $0 |
| 01-02 19:31 | 0x696c… | PUMP | left watchlist | $0 |
| 01-02 18:45 | 0x102c… | xyz:SP500 | cut | $0 |
| 01-02 18:44 | 0x696c… | WLD | cut | $36 |
| 01-02 18:43 | 0x102c… | xyz:SP500 | cut | $0 |
| 01-02 18:42 | 0x102c… | xyz:SP500 | cut | $0 |
| 01-02 18:40 | 0x0ddf… | [[BTC]] | added | $140 |

## Account 4: low-fee copy of the stricter picks
Top 25 traders with 90-day return 20%+ and drawdown 10% or less, ranked by Sharpe. Each trader is scaled by their own usual position size (30-day median), not their account value. Adjusts every 4 hours, only markets more than 3% off target. Charged Hyperliquid's 0.045% fee plus each market's order-book cost. Total exposure capped at 3x.

**Equity:** $497 (-0.6%) · **Exposure:** 0.10x gross, -0.06x net · 25 traders · **Costs paid:** $0.25

| market | side | size | share of equity |
|---|---|---|---|
| [[BTC]] | short | $3 | -1% |
| [[ETH]] | short | $1 | -0% |
| xyz:EWY | long | $0 | +0% |
| [[ZEC]] | short | $2 | -0% |
| xyz:SKHX | long | $2 | +0% |
| xyz:CL | short | $18 | -4% |
| PURR | short | $5 | -1% |
| xyz:SKHY | short | $2 | -0% |
| [[HYPE]] | short | $9 | -2% |
| xyz:PURRDAT | long | $9 | +2% |

Last adjustment: 12-21 10:25 UTC, 1 trades, $0.01 in costs

## How closely we follow them
Since 2026-12-17, measured at each daily run. The traders' number is what they made on their own accounts; ours are at our own prices, after costs, at our smaller size, so a gap is expected. A gap that keeps growing means the copying itself is losing money.

| | return | gap vs traders |
|---|---|---|
| Traders we follow (avg, time-weighted) | +22.8% | – |
| Account 1: consensus | -4.8% | -27.6% |
| Account 2: mirror | -3.0% | -25.9% |
| Account 3: copy new trades | -2.6% | -25.5% |
| Account 4: low-fee copy | -0.6% | -23.4% |
