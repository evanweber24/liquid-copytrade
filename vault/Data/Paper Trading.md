---
tags: [paper-trading]
updated: 2026-12-18
---
# Paper Trading

Simulated only. No real orders are placed. Written by the daily job after the data pull.

**Equity:** $464 (started at $500, -7.2%) · **Closed trades:** 2, 0 won

## Rules
- Enter only when 4+ top traders hold it and 75%+ agree. Otherwise no trade.
- 3x leverage, equity split across up to 3 positions, none moving together (daily-return correlation under 0.7).
- Stop-loss at 10% of margin (3.33% of price). Exit when holders drop below 2 or agreement below 55%.
- Fees 0.095% a side, 0.05% slippage, hourly funding.

## Open positions
| market | side | opened | entry | stop | size | funding |
|---|---|---|---|---|---|---|
| [[ETH]] | short | 2026-12-17 | 1485.76 | 1535.28 | $482 | +0.07 |

## Latest decisions
Every signal from the morning run, plus any trade the 15-minute checker made since (UTC times).

| time | market | side | holders | action | why |
|---|---|---|---|---|---|
| 12-17 05:23 | [[BTC]] | short | 6 | hold | already open |
| 12-17 05:23 | [[ETH]] | short | 6 | skip | moves with open BTC (corr 0.89) |
| 12-17 05:23 | [[HYPE]] | short | 3 | skip | below entry bar (4+ holders, 75%+ agree) |
| 12-17 17:15 | [[BTC]] | short |  | close | stop-loss; pnl -17.80 |
| 12-17 18:45 | [[ETH]] | short | 4 | open | $482 at 3x, stop 1535.28 |
| 12-17 18:45 | [[HYPE]] | long | 4 | open | $482 at 3x, stop 63.2593 |
| 12-17 23:30 | [[HYPE]] | long |  | close | stop-loss; pnl -17.24 |

## Closed trades
| market | side | opened | closed | entry | exit | PnL | reason |
|---|---|---|---|---|---|---|---|
| [[HYPE]] | long | 2026-12-17 | 2026-12-17 | 65.4407 | 63.2277 | -17.24 | stop-loss |
| [[BTC]] | short | 2026-12-17 | 2026-12-17 | 44898.5 | 46418.4 | -17.80 | stop-loss |

## Account 2: mirror the top traders
Holds a blend of what the top 25 traders hold (score-weighted, skipping anyone above 7x), at half their exposure and never more than 3x in total. Rebalanced once a day; a market is only traded when it's more than 15% of equity off target. Picked by the overnight backtest research: it was the only approach that made money in both halves of the 158-day test.

**Equity:** $493 (-1.4%) · **Exposure:** 0.71x gross, +0.71x net

| market | side | size | share of equity |
|---|---|---|---|
| xyz:NVDA | long | $93 | +19% |
| xyz:ORCL | long | $91 | +19% |
| [[BTC]] | long | $134 | +27% |
| [[ETH]] | long | $32 | +7% |

Last rebalance: 2026-12-17 18:37 UTC, 2 trades, $0.84 in fees and slippage

## Account 3: copy new trades within a minute
Never adopts positions a trader already held. Each of the top 25 traders gets 1/25 of our equity; when one opens, adds, cuts or closes a position, we do the same share within about a minute, at our own (later) price. Total exposure capped at 3x.

**Equity:** $500 (+0.1%) · **Exposure:** 0.22x gross, -0.10x net · watching 18 traders

| market | side | size | share of equity |
|---|---|---|---|
| ZEC | short | $9 | -2% |
| [[HYPE]] | long | $15 | +3% |
| [[ETH]] | short | $46 | -9% |
| xyz:ORCL | long | $14 | +3% |
| [[BTC]] | short | $26 | -5% |

Latest copied moves (UTC):

| time | trader | market | what they did | our size after |
|---|---|---|---|---|
| 12-18 17:21 | 0xacb6… | [[BTC]] | added | $2 |
| 12-18 17:13 | 0x102c… | xyz:SP500 | cut | $0 |
| 12-18 17:09 | 0x102c… | xyz:XYZ100 | cut | $0 |
| 12-18 17:01 | 0x102c… | xyz:SP500 | cut | $0 |
| 12-18 16:58 | 0x300b… | [[SOL]] | opened | $0 |
| 12-18 16:48 | 0x102c… | xyz:XYZ100 | cut | $0 |
| 12-18 16:48 | 0x102c… | xyz:SP500 | cut | $0 |
| 12-18 16:46 | 0x300b… | [[SOL]] | closed | $0 |
| 12-18 16:44 | 0x102c… | xyz:SP500 | cut | $0 |
| 12-18 16:40 | 0x102c… | xyz:XYZ100 | cut | $0 |
| 12-18 16:37 | 0x102c… | xyz:SP500 | cut | $0 |
| 12-18 16:31 | 0x102c… | xyz:SP500 | cut | $0 |
