---
tags: [paper-trading]
updated: 2027-01-02
---
# Paper Trading

Simulated only. No real orders are placed. Written by the daily job after the data pull.

**Equity:** $455 (started at $500, -9.0%) · **Closed trades:** 9, 3 won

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
| 01-01 21:19 | [[BTC]] | short | 4 | hold | already open |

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

**Equity:** $478 (-4.3%) · **Exposure:** 0.82x gross, -0.40x net

| market | side | size | share of equity |
|---|---|---|---|
| [[SOL]] | short | $16 | -3% |
| xyz:XYZ100 | short | $86 | -18% |
| [[BTC]] | short | $88 | -18% |
| [[ETH]] | long | $20 | +4% |
| [[HYPE]] | short | $101 | -21% |
| xyz:PURRDAT | long | $79 | +17% |
| STRK | long | $1 | +0% |

Last rebalance: 2027-01-01 21:19 UTC, 1 trades, $0.12 in fees and slippage

## Account 3: copy new trades within a minute
Never adopts positions a trader already held. Each of the top 25 traders gets 1/25 of our equity; when one opens, adds, cuts or closes a position, we do the same share within about a minute, at our own (later) price. Total exposure capped at 3x. Charged Hyperliquid's 0.045% fee plus order-book cost since 12-18 20:20 UTC (Liquid-style 0.095% before), to compare fast copying with Account 4 at the same cost.

**Equity:** $493 (-1.4%) · **Exposure:** 0.89x gross, +0.17x net · watching 25 traders

| market | side | size | share of equity |
|---|---|---|---|
| ORDI | short | $17 | -4% |
| xyz:SSI | long | $7 | +1% |
| xyz:SNDK | short | $5 | -1% |
| AVAX | short | $1 | -0% |
| [[ETH]] | long | $68 | +14% |
| xyz:SOXL | short | $2 | -0% |
| xyz:SOXS | short | $2 | -0% |
| ADA | short | $1 | -0% |
| [[SOL]] | short | $4 | -1% |
| STRK | long | $4 | +1% |
| [[BTC]] | short | $145 | -29% |
| PUMP | long | $130 | +26% |
| WLD | long | $51 | +10% |

Latest copied moves (UTC):

| time | trader | market | what they did | our size after |
|---|---|---|---|---|
| 01-02 18:20 | 0x696c… | WLD | cut | $51 |
| 01-02 18:19 | 0x102c… | FOGO | closed | $0 |
| 01-02 18:16 | 0x0a39… | [[HYPE]] | closed | $0 |
| 01-02 18:16 | 0x696c… | WLD | opened | $54 |
| 01-02 18:13 | 0x0a39… | [[HYPE]] | opened | $0 |
| 01-02 18:06 | 0x0ddf… | [[BTC]] | added | $138 |
| 01-02 18:05 | 0x102c… | xyz:XYZ100 | added | $0 |
| 01-02 17:58 | 0x696c… | PUMP | cut | $128 |
| 01-02 17:57 | 0x102c… | ENA | opened | $0 |
| 01-02 17:57 | 0x696c… | PUMP | cut | $142 |
| 01-02 17:50 | 0x102c… | ZRO | added | $0 |
| 01-02 17:50 | 0x102c… | 0G | opened | $0 |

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
| Traders we follow (avg, time-weighted) | +17.6% | – |
| Account 1: consensus | -6.3% | -23.9% |
| Account 2: mirror | -3.4% | -20.9% |
| Account 3: copy new trades | -2.6% | -20.2% |
| Account 4: low-fee copy | -0.4% | -17.9% |
