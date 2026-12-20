---
tags: [backtest]
updated: 2026-12-20 20:02
---
# Backtest

Generated 2026-12-20 20:02 UTC over 2026-07-13 to 2026-12-20 (161 days). Prices: Hyperliquid hourly candles and hourly funding. Top traders with known positions per day: 23-25 (median 25); wallets with backfilled older trades: 556.
Nothing here uses hindsight: each day traders are scored only on data up to that day, and each hour their positions are rebuilt from their own fills up to that hour.

## 1. Skill test: do top-ranked traders keep winning?
Rank everyone with data up to a cutoff, then measure each trader's time-weighted return over the next 7 days. A rank correlation near 0 means past rank says nothing about the next week.

### Next 7 days (recent weeks, dense data)
| cutoff | wallets | passers | rank corr | top 10 next | passers next | others next | % positive (passers vs others) |
|---|---|---|---|---|---|---|---|
| 28 days ago | 766 | 39 | +0.12 | +1.2% | +0.5% | +1.1% | 67% vs 66% |
| 21 days ago | 803 | 40 | +0.35 | +0.8% | +4.6% | +0.4% | 70% vs 53% |
| 14 days ago | 803 | 41 | -0.10 | +1.7% | +0.2% | +0.0% | 51% vs 49% |
| 7 days ago | 843 | 24 | -0.07 | +1.6% | +1.0% | +1.7% | 67% vs 65% |
| all | 3215 | 144 | +0.09 | +1.4% | +0.8% | +0.7% | 63% vs 58% |

### Next 30 days (monthly cutoffs over the whole window)
| cutoff | wallets | passers | rank corr | top 10 next | passers next | others next | % positive (passers vs others) |
|---|---|---|---|---|---|---|---|
| 150 days ago | 400 | 31 | +0.34 | +16.0% | +5.8% | +7.6% | 84% vs 69% |
| 120 days ago | 396 | 43 | +0.35 | +10.4% | +6.8% | +5.4% | 88% vs 66% |
| 90 days ago | 413 | 51 | +0.20 | +0.2% | +3.2% | +1.8% | 73% vs 57% |
| 60 days ago | 472 | 46 | +0.41 | -0.1% | +4.0% | -0.0% | 70% vs 50% |
| 30 days ago | 770 | 44 | +0.12 | +4.4% | +3.2% | +6.1% | 61% vs 68% |
| all | 2451 | 215 | +0.25 | -2.3% | +4.2% | +4.7% | 74% vs 62% |

## 2. Walk-forward backtest of the paper strategy

![[backtest-equity.png]]

| variant | return | without best trade | max drawdown | trades | win rate | stopped out | fees | funding |
|---|---|---|---|---|---|---|---|---|
| live rules (4+ holders, 75%, stop 10% of margin) | +38.5% | +5.7% | 30.8% | 73 | 44% | 36 | $84.22 | $-6.65 |
| tight stop (5% of margin) | +0.7% | -19.0% | 27.2% | 78 | 27% | 55 | $72.03 | $-4.15 |
| wide stop (20% of margin) | +46.4% | +16.8% | 34.3% | 71 | 53% | 19 | $96.53 | $-12.99 |
| no stop | +38.5% | +11.8% | 50.2% | 64 | 57% | 0 | $75.13 | $-12.69 |
| looser entry (3+ holders, 70%) | +22.9% | -19.1% | 52.4% | 134 | 36% | 75 | $130.74 | $-14.70 |
| stricter entry (5+ holders, 80%) | -22.3% | -31.1% | 29.1% | 18 | 24% | 11 | $14.04 | $-1.81 |

### Risk check: luck of the trade order
Sortino is like Sharpe but only counts down days. VaR 95% is the daily loss exceeded on 1 day in 20; CVaR is the average loss on those days. The Monte Carlo column replays each variant's closed trades in 5,000 random orders (method adapted from LSE Terminal, MIT); a wide range or a high chance of loss means the single result above leans on luck. Few trades mean rough numbers.

| variant | Sortino | VaR 95% (1 day) | CVaR 95% | Monte Carlo |
|---|---|---|---|---|
| live rules (4+ holders, 75%, stop 10% of margin) | 2.83 | 5.9% | 7.3% | 72 trades, 5000 shuffles: return -64.5% to +153.2% (median +36.7%), max drawdown median 36.0% / worst 5% 84.3%, chance of loss 29%, risk of ruin 2.3% |
| tight stop (5% of margin) | 0.55 | 4.5% | 5.7% | 78 trades, 5000 shuffles: return -56.6% to +62.8% (median -2.3%), max drawdown median 30.8% / worst 5% 64.9%, chance of loss 52%, risk of ruin 0.1% |
| wide stop (20% of margin) | 2.45 | 7.0% | 11.2% | 70 trades, 5000 shuffles: return -89.7% to +185.5% (median +49.6%), max drawdown median 44.1% / worst 5% 113.6%, chance of loss 28%, risk of ruin 8.0% |
| no stop | 2.10 | 8.0% | 12.9% | 63 trades, 5000 shuffles: return -89.5% to +164.4% (median +39.3%), max drawdown median 44.0% / worst 5% 114.9%, chance of loss 31%, risk of ruin 8.2% |
| looser entry (3+ holders, 70%) | 2.64 | 8.7% | 11.0% | 132 trades, 5000 shuffles: return -99.2% to +145.6% (median +15.6%), max drawdown median 49.4% / worst 5% 116.1%, chance of loss 42%, risk of ruin 9.7% |
| stricter entry (5+ holders, 80%) | -2.69 | 2.8% | 4.0% | 17 trades, 5000 shuffles: return -41.0% to +1.0% (median -22.7%), max drawdown median 26.1% / worst 5% 41.5%, chance of loss 94%, risk of ruin 0.0% |

| benchmark (same period) | return |
|---|---|
| hold BTC long, 1x | -27.1% |
| hold BTC short, 1x | +27.1% |

### Trades under the live rules
| opened (UTC) | market | side | entry | exit | PnL | reason |
|---|---|---|---|---|---|---|
| 07-14 10:00 | PUMP | long | 0.00142371 | 0.00137557 | -17.87 | stop-loss |
| 07-15 01:00 | xyz:SKHX | long | 1437.72 | 1389.1 | -17.18 | stop-loss |
| 07-15 14:00 | xyz:MU | long | 958.429 | 926.018 | -16.61 | stop-loss |
| 07-16 00:00 | ETH | long | 1919.06 | 1854.16 | -16.14 | stop-loss |
| 07-16 00:00 | xyz:SPCX | long | 135.958 | 131.36 | -16.14 | stop-loss |
| 07-18 02:00 | xyz:SKHX | long | 1159.98 | 1167.52 | +1.50 | consensus faded: only 4 holders, 50% agree |
| 07-20 12:00 | ETH | long | 1894.15 | 1947.03 | +10.06 | consensus faded: only 2 holders, 50% agree |
| 07-23 00:00 | xyz:SKHX | short | 1294.35 | 1306.55 | -4.74 | consensus faded: consensus flipped to long |
| 07-25 01:00 | xyz:SKHX | long | 1172.19 | 1219.19 | +14.89 | consensus faded: only 1 holders, 100% agree |
| 07-27 05:00 | xyz:GOLD | long | 4093.55 | 4085.66 | -1.92 | consensus faded: only 2 holders, 50% agree |
| 07-28 04:00 | xyz:SKHX | long | 1093.75 | 1056.76 | -15.85 | stop-loss |
| 07-28 15:00 | xyz:SKHY | long | 131.506 | 127.059 | -14.88 | stop-loss |
| 07-29 23:00 | xyz:MU | long | 730.985 | 734.113 | +0.95 | consensus faded: only 1 holders, 100% agree |
| 08-01 00:00 | xyz:KIOXIA | short | 276.981 | 286.357 | -14.51 | stop-loss |
| 08-05 01:00 | CASHCAT | long | 0.0816528 | 0.116262 | +164.26 | consensus faded: only 2 holders, 50% agree |
| 08-06 00:00 | BTC | short | 64592.7 | 65029.5 | -4.74 | consensus faded: consensus flipped to long |
| 08-08 18:00 | xyz:SPCX | short | 137.171 | 136.188 | +2.95 | consensus faded: consensus flipped to long |
| 08-10 00:00 | xyz:SKHX | long | 1030.01 | 995.183 | -20.12 | stop-loss |
| 08-10 05:00 | BTC | short | 64952.5 | 64574.3 | +2.15 | consensus faded: consensus flipped to long |
| 08-17 00:00 | xyz:KIOXIA | long | 344.172 | 401.159 | +88.16 | consensus faded: only 2 holders, 50% agree |
| 08-19 12:00 | BTC | long | 64511.2 | 78955.5 | +137.24 | consensus faded: only 1 holders, 100% agree |
| 08-19 21:00 | HYPE | long | 71.1846 | 68.7773 | -24.07 | stop-loss |
| 08-31 03:00 | HYPE | long | 80.046 | 77.3391 | -28.21 | stop-loss |
| 09-01 21:00 | xyz:SKHX | long | 1189.79 | 1149.56 | -28.32 | stop-loss |
| 09-03 00:00 | BTC | long | 77358.7 | 80904.5 | +33.46 | consensus faded: only 6 holders, 50% agree |
| 09-04 18:00 | BTC | long | 79482.7 | 76794.9 | -28.92 | stop-loss |
| 09-07 12:00 | PUMP | long | 0.00453427 | 0.00438093 | -29.03 | stop-loss |
| 09-08 12:00 | io:ANTH | short | 2235.28 | 2310.95 | -25.82 | stop-loss |
| 09-13 10:00 | ETH | long | 2485.64 | 2401.59 | -22.87 | stop-loss |
| 09-15 15:00 | BTC | long | 75937.9 | 76141.9 | +0.25 | consensus faded: only 1 holders, 100% agree |
| 09-16 00:00 | LIT | long | 4.02681 | 4.51274 | +71.58 | consensus faded: only 2 holders, 50% agree |
| 09-17 20:00 | ZEC | short | 1489.55 | 1484.64 | +1.07 | consensus faded: only 1 holders, 100% agree |
| 09-19 02:00 | ETH | short | 2612.79 | 2644.52 | -9.46 | consensus faded: consensus flipped to long |
| 09-21 00:00 | ETH | long | 2647.52 | 2721.64 | +17.39 | consensus faded: consensus flipped to short |
| 09-21 02:00 | HYPE | short | 92.6447 | 95.7807 | -23.82 | stop-loss |
| 09-21 10:00 | BTC | short | 84691.6 | 84590.3 | +0.10 | consensus faded: consensus flipped to long |
| 09-25 00:00 | HYPE | long | 92.127 | 93.5662 | +9.04 | consensus faded: consensus flipped to short |
| 09-28 04:00 | HYPE | long | 89.5417 | 86.5137 | -24.19 | stop-loss |
| 10-06 00:00 | NEAR | short | 5.29835 | 5.17379 | +14.17 | consensus faded: consensus flipped to long |
| 10-08 04:00 | BTC | short | 82690.6 | 81901.9 | +5.21 | consensus faded: consensus flipped to long |
| 10-08 16:00 | ZEC | long | 1116.16 | 1216.59 | +59.45 | consensus faded: only 1 holders, 100% agree |
| 10-17 22:00 | xyz:SOXL | short | 89.8091 | 92.8491 | -26.50 | stop-loss |
| 10-25 22:00 | xyz:NCLD | long | 14.8344 | 14.9675 | +5.23 | consensus faded: no top trader holds it now |
| 10-29 20:00 | HYPE | long | 93.995 | 90.8164 | -25.25 | stop-loss |
| 11-02 18:00 | NEAR | long | 3.93026 | 3.79736 | -24.35 | stop-loss |
| 11-04 00:00 | BTC | long | 77472.7 | 80219.9 | +21.92 | consensus faded: consensus flipped to short |
| 11-04 20:00 | HYPE | long | 83.4307 | 80.6093 | -24.41 | stop-loss |
| 11-05 18:00 | xyz:SNDK | long | 834.427 | 806.209 | -23.46 | stop-loss |
| 11-08 15:00 | HYPE | long | 77.4417 | 74.8229 | -22.58 | stop-loss |
| 11-09 14:00 | LIT | short | 3.12144 | 3.2271 | -21.79 | stop-loss |
| 11-10 21:00 | ZEC | short | 1051.27 | 1045.42 | +2.18 | consensus faded: consensus flipped to long |
| 11-12 00:00 | io:ANTH | long | 1809.7 | 1748.51 | -21.06 | stop-loss |
| 11-13 02:00 | xyz:AMD | short | 584.797 | 503.482 | +81.19 | consensus faded: only 1 holders, 100% agree |
| 11-18 20:00 | xyz:NVDA | long | 150.875 | 151.854 | +2.95 | consensus faded: only 4 holders, 50% agree |
| 11-20 00:00 | xyz:MU | long | 684.022 | 660.891 | -23.39 | stop-loss |
| 11-23 00:00 | xyz:NVDA | short | 135.362 | 139.944 | -22.18 | stop-loss |
| 11-24 14:00 | xyz:KIOXIA | long | 48.1311 | 46.5034 | -21.58 | stop-loss |
| 12-03 00:00 | xyz:NVDA | short | 149.865 | 124.912 | +98.20 | consensus faded: only 1 holders, 100% agree |
| 12-03 09:00 | BTC | short | 55847.1 | 52877.4 | +29.82 | consensus faded: consensus flipped to long |
| 12-04 00:00 | xyz:KIOXIA | long | 71.0365 | 68.6343 | -21.94 | stop-loss |
| 12-05 01:00 | BTC | long | 44002 | 42514 | -23.50 | stop-loss |
| 12-06 03:00 | STRK | short | 0.0646477 | 0.066836 | -23.18 | stop-loss |
| 12-07 00:00 | ZEC | short | 817.511 | 795.548 | +14.99 | consensus faded: consensus flipped to long |
| 12-09 16:00 | NEAR | short | 2.90855 | 2.8095 | +20.68 | consensus faded: only 1 holders, 100% agree |
| 12-10 00:00 | BTC | long | 50437.2 | 48731.6 | -22.61 | stop-loss |
| 12-10 10:00 | HYPE | long | 62.2241 | 63.8471 | +15.14 | consensus faded: only 2 holders, 50% agree |
| 12-11 01:00 | NEAR | short | 2.65017 | 2.29805 | +88.55 | consensus faded: only 1 holders, 100% agree |
| 12-15 00:00 | BTC | short | 45694.1 | 44584.3 | +17.09 | consensus faded: consensus flipped to long |
| 12-15 09:00 | STRK | short | 0.0428086 | 0.0442577 | -27.97 | stop-loss |
| 12-15 11:00 | HYPE | short | 60.2179 | 62.2563 | -28.37 | stop-loss |
| 12-16 12:00 | LIT | short | 2.17361 | 2.24719 | -25.89 | stop-loss |
| 12-17 12:00 | BTC | short | 45729.1 | 45532.8 | +1.71 | consensus faded: consensus flipped to long |
| 12-20 10:00 | BTC | short | 46432.8 |  |  | still open |

## Caveats
- Before the last 30 days, traders are ranked on PnL curves sampled about every 10 days (that's all Hyperliquid keeps), so older rankings are coarser.
- A wallet whose 10,000-fill history doesn't reach back far enough is left out until its history starts.
- The trader pool was picked from today's leaderboard, which partly rewards last month's results. That flatters every trader's "next week" a bit (survivorship); the comparison between passers and others is fairer than the absolute numbers.
- The trader pool comes from today's leaderboard; traders who blew up and left it aren't in the past pools. That survivorship flatters older periods.
- Stops are checked on hourly candles (1-minute history doesn't go back far enough), and trades react on the hour, a bit slower than the live 15-minute checker.
- Rebuilt positions matched the live snapshot for 7818/8021 wallet-market pairs (high-frequency wallets excluded; they never pass the filters).
