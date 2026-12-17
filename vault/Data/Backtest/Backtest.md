---
tags: [backtest]
updated: 2026-12-17 03:41
---
# Backtest

Generated 2026-12-17 03:41 UTC over 2026-07-12 to 2026-12-17 (158 days). Prices: Hyperliquid hourly candles and hourly funding. Top traders with known positions per day: 1-16 (median 7); wallets with backfilled older trades: 195.
Nothing here uses hindsight: each day traders are scored only on data up to that day, and each hour their positions are rebuilt from their own fills up to that hour.

## 1. Skill test: do top-ranked traders keep winning?
Rank everyone with data up to a cutoff, then measure each trader's time-weighted return over the next 7 days. A rank correlation near 0 means past rank says nothing about the next week.

### Next 7 days (recent weeks, dense data)
| cutoff | wallets | passers | rank corr | top 10 next | passers next | others next | % positive (passers vs others) |
|---|---|---|---|---|---|---|---|
| 28 days ago | 396 | 7 | +0.35 | +6.2% | +6.2% | +0.0% | 86% vs 50% |
| 21 days ago | 418 | 14 | -0.15 | +2.2% | +4.9% | +3.5% | 64% vs 75% |
| 14 days ago | 427 | 8 | +0.33 | +11.1% | +11.1% | +2.4% | 88% vs 57% |
| 7 days ago | 458 | 9 | +0.33 | +2.8% | +2.8% | +1.0% | 78% vs 60% |
| all | 1699 | 38 | +0.23 | +2.9% | +4.2% | +1.8% | 76% vs 61% |

### Next 30 days (monthly cutoffs over the whole window)
| cutoff | wallets | passers | rank corr | top 10 next | passers next | others next | % positive (passers vs others) |
|---|---|---|---|---|---|---|---|
| 150 days ago | 157 | 1 | +0.11 | +74.6% | +74.6% | -0.0% | 100% vs 44% |
| 120 days ago | 174 | 5 | -0.39 | -6.9% | -6.9% | +3.5% | 40% vs 61% |
| 90 days ago | 199 | 4 | +0.19 | +20.3% | +20.3% | -1.6% | 75% vs 44% |
| 60 days ago | 225 | 5 | +0.03 | +13.8% | +13.8% | -1.0% | 80% vs 48% |
| 30 days ago | 390 | 8 | +0.35 | +16.5% | +16.5% | +10.3% | 88% vs 61% |
| all | 1145 | 23 | +0.16 | +16.1% | +12.6% | +0.5% | 74% vs 53% |

## 2. Walk-forward backtest of the paper strategy

![[backtest-equity.png]]

| variant | return | max drawdown | trades | win rate | stopped out | fees | funding |
|---|---|---|---|---|---|---|---|
| live rules (4+ holders, 75%, stop 10% of margin) | +56.6% | 22.5% | 16 | 33% | 5 | $16.33 | $+3.21 |
| tight stop (5% of margin) | +65.9% | 22.2% | 16 | 33% | 7 | $16.62 | $+3.10 |
| wide stop (20% of margin) | +40.6% | 22.4% | 16 | 33% | 3 | $15.67 | $+3.04 |
| no stop | +26.5% | 25.2% | 17 | 31% | 0 | $15.14 | $+2.56 |
| looser entry (3+ holders, 70%) | +35.9% | 23.1% | 30 | 29% | 11 | $34.20 | $+2.02 |
| stricter entry (5+ holders, 80%) | +9.2% | 11.0% | 4 | 25% | 3 | $4.00 | $+1.21 |

| benchmark (same period) | return |
|---|---|
| hold BTC long, 1x | -29.4% |
| hold BTC short, 1x | +29.4% |

### Trades under the live rules
| opened (UTC) | market | side | entry | exit | PnL | reason |
|---|---|---|---|---|---|---|
| 08-13 00:00 | ETH | short | 1878.56 | 1942.15 | -17.25 | stop-loss |
| 09-19 00:00 | BTC | short | 80876.5 | 81727.8 | -5.91 | consensus faded: consensus flipped to long |
| 09-24 00:00 | BTC | long | 84407.2 | 84024 | -3.31 | consensus faded: only 6 holders, 50% agree |
| 09-30 23:00 | BTC | long | 83723.8 | 83881 | -0.10 | consensus faded: only 2 holders, 50% agree |
| 10-04 00:00 | BTC | short | 84673.6 | 85328.6 | -4.33 | consensus faded: consensus flipped to long |
| 10-05 07:00 | HYPE | long | 91.8159 | 88.711 | -16.79 | stop-loss |
| 10-07 21:00 | BTC | short | 83372.3 | 81691.8 | +8.76 | consensus faded: only 1 holders, 100% agree |
| 10-17 12:00 | BTC | long | 81583.8 | 81032.5 | -4.06 | consensus faded: only 2 holders, 50% agree |
| 10-19 00:00 | PURR/USDC | long | 0.0909705 | 0.118121 | +135.40 | consensus faded: only 1 holders, 100% agree |
| 10-19 17:00 | BTC | short | 81909 | 84681.6 | -17.62 | stop-loss |
| 11-12 00:00 | BTC | short | 73943 | 64154.1 | +75.37 | consensus faded: only 1 holders, 100% agree |
| 11-18 00:00 | BTC | short | 64888.5 | 63137.6 | +16.45 | consensus faded: consensus flipped to long |
| 11-24 00:00 | BTC | short | 61214.4 | 47209.6 | +152.80 | consensus faded: consensus flipped to long |
| 12-05 00:00 | HYPE | long | 61.6128 | 59.5293 | -29.94 | stop-loss |
| 12-08 22:00 | BTC | short | 47407.3 | 49012 | -28.15 | stop-loss |
| 12-15 00:00 | BTC | short | 45694.1 |  |  | still open |

## Caveats
- Before the last 30 days, traders are ranked on PnL curves sampled about every 10 days (that's all Hyperliquid keeps), so older rankings are coarser.
- A wallet whose 10,000-fill history doesn't reach back far enough is left out until its history starts.
- The trader pool was picked from today's leaderboard, which partly rewards last month's results. That flatters every trader's "next week" a bit (survivorship); the comparison between passers and others is fairer than the absolute numbers.
- The trader pool comes from today's leaderboard; traders who blew up and left it aren't in the past pools. That survivorship flatters older periods.
- Stops are checked on hourly candles (1-minute history doesn't go back far enough), and trades react on the hour, a bit slower than the live 15-minute checker.
- Rebuilt positions matched the live snapshot for 2725/2862 wallet-market pairs (high-frequency wallets excluded; they never pass the filters).
