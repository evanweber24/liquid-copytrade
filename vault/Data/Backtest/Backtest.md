---
tags: [backtest]
updated: 2026-12-27 20:20
---
# Backtest

Generated 2026-12-27 20:20 UTC over 2026-07-20 to 2026-12-27 (161 days). Prices: Hyperliquid hourly candles and hourly funding. Top traders with known positions per day: 25-25 (median 25); wallets with backfilled older trades: 573.
Nothing here uses hindsight: each day traders are scored only on data up to that day, and each hour their positions are rebuilt from their own fills up to that hour.

## 1. Skill test: do top-ranked traders keep winning?
Rank everyone with data up to a cutoff, then measure each trader's time-weighted return over the next 7 days. A rank correlation near 0 means past rank says nothing about the next week.

### Next 7 days (recent weeks, dense data)
| cutoff | wallets | passers | rank corr | top 10 next | passers next | others next | % positive (passers vs others) |
|---|---|---|---|---|---|---|---|
| 28 days ago | 976 | 44 | +0.24 | +1.5% | +5.7% | +0.8% | 70% vs 53% |
| 21 days ago | 981 | 46 | -0.02 | +0.6% | -0.0% | -0.0% | 48% vs 46% |
| 14 days ago | 1028 | 27 | -0.09 | +2.3% | +0.7% | +2.5% | 63% vs 66% |
| 7 days ago | 1050 | 30 | +0.06 | +0.1% | +0.5% | +1.7% | 67% vs 64% |
| all | 4035 | 147 | +0.07 | +0.7% | +0.7% | +0.9% | 61% vs 58% |

### Next 30 days (monthly cutoffs over the whole window)
| cutoff | wallets | passers | rank corr | top 10 next | passers next | others next | % positive (passers vs others) |
|---|---|---|---|---|---|---|---|
| 150 days ago | 499 | 43 | -0.04 | +8.7% | +8.2% | +14.9% | 79% vs 70% |
| 120 days ago | 480 | 44 | +0.47 | +6.8% | +6.6% | +8.7% | 84% vs 69% |
| 90 days ago | 499 | 57 | -0.10 | +10.1% | +3.9% | +0.4% | 81% vs 53% |
| 60 days ago | 552 | 48 | +0.29 | -20.1% | +4.0% | -7.8% | 54% vs 42% |
| 30 days ago | 984 | 41 | -0.08 | +6.9% | +6.2% | +9.4% | 83% vs 70% |
| all | 3014 | 233 | +0.07 | +7.7% | +5.8% | +6.3% | 76% vs 62% |

## 2. Walk-forward backtest of the paper strategy

![[backtest-equity.png]]

| variant | return | without best trade | max drawdown | trades | win rate | stopped out | fees | funding |
|---|---|---|---|---|---|---|---|---|
| live rules (4+ holders, 75%, stop 10% of margin) | +36.7% | -2.6% | 35.3% | 68 | 41% | 30 | $95.66 | $-11.71 |
| tight stop (5% of margin) | -8.4% | -30.4% | 29.6% | 72 | 24% | 49 | $70.05 | $-4.20 |
| wide stop (20% of margin) | +44.3% | +8.8% | 42.6% | 61 | 49% | 14 | $98.45 | $-17.28 |
| no stop | +48.0% | +12.8% | 40.9% | 59 | 51% | 0 | $95.08 | $-20.97 |
| looser entry (3+ holders, 70%) | +29.2% | -36.7% | 45.6% | 120 | 35% | 59 | $189.24 | $-21.89 |
| stricter entry (5+ holders, 80%) | -29.9% | -32.2% | 34.2% | 16 | 20% | 10 | $12.83 | $-1.93 |

### Risk check: luck of the trade order
Sortino is like Sharpe but only counts down days. VaR 95% is the daily loss exceeded on 1 day in 20; CVaR is the average loss on those days. The Monte Carlo column replays each variant's closed trades in 5,000 random orders (method adapted from LSE Terminal, MIT); a wide range or a high chance of loss means the single result above leans on luck. Few trades mean rough numbers.

| variant | Sortino | VaR 95% (1 day) | CVaR 95% | Monte Carlo |
|---|---|---|---|---|
| live rules (4+ holders, 75%, stop 10% of margin) | 2.85 | 5.8% | 7.3% | 66 trades, 5000 shuffles: return -80.0% to +163.4% (median +34.1%), max drawdown median 41.0% / worst 5% 99.4%, chance of loss 32%, risk of ruin 4.9% |
| tight stop (5% of margin) | -0.12 | 3.1% | 4.4% | 70 trades, 5000 shuffles: return -65.0% to +59.5% (median -9.2%), max drawdown median 34.9% / worst 5% 71.4%, chance of loss 59%, risk of ruin 0.2% |
| wide stop (20% of margin) | 2.60 | 6.8% | 9.4% | 59 trades, 5000 shuffles: return -96.9% to +198.7% (median +43.4%), max drawdown median 48.5% / worst 5% 122.3%, chance of loss 30%, risk of ruin 10.1% |
| no stop | 2.64 | 7.9% | 10.0% | 57 trades, 5000 shuffles: return -114.8% to +214.9% (median +53.1%), max drawdown median 51.7% / worst 5% 140.4%, chance of loss 30%, risk of ruin 15.3% |
| looser entry (3+ holders, 70%) | 2.61 | 8.5% | 10.1% | 117 trades, 5000 shuffles: return -138.9% to +227.5% (median +28.6%), max drawdown median 64.5% / worst 5% 160.1%, chance of loss 40%, risk of ruin 23.5% |
| stricter entry (5+ holders, 80%) | -4.01 | 2.8% | 3.8% | 15 trades, 5000 shuffles: return -40.7% to -17.2% (median -30.2%), max drawdown median 30.8% / worst 5% 40.8%, chance of loss 100%, risk of ruin 0.0% |

| benchmark (same period) | return |
|---|---|
| hold BTC long, 1x | -22.2% |
| hold BTC short, 1x | +22.2% |

### Trades under the live rules
| opened (UTC) | market | side | entry | exit | PnL | reason |
|---|---|---|---|---|---|---|
| 07-20 12:00 | ETH | long | 1894.15 | 1947.03 | +12.04 | consensus faded: only 2 holders, 50% agree |
| 07-23 00:00 | xyz:SKHX | short | 1294.35 | 1306.55 | -5.68 | consensus faded: consensus flipped to long |
| 07-25 01:00 | xyz:SKHX | long | 1172.19 | 1219.19 | +17.83 | consensus faded: only 1 holders, 100% agree |
| 07-27 05:00 | xyz:GOLD | long | 4093.55 | 4085.66 | -2.30 | consensus faded: only 2 holders, 50% agree |
| 07-28 04:00 | xyz:SKHX | long | 1093.75 | 1056.76 | -18.98 | stop-loss |
| 07-28 15:00 | xyz:SKHY | long | 131.506 | 127.059 | -17.82 | stop-loss |
| 07-29 23:00 | xyz:MU | long | 730.985 | 734.113 | +1.14 | consensus faded: only 1 holders, 100% agree |
| 08-01 00:00 | xyz:KIOXIA | short | 276.981 | 286.357 | -17.37 | stop-loss |
| 08-05 01:00 | CASHCAT | long | 0.0816528 | 0.116262 | +196.68 | consensus faded: only 2 holders, 50% agree |
| 08-06 00:00 | BTC | short | 64592.7 | 65029.5 | -5.68 | consensus faded: consensus flipped to long |
| 08-08 18:00 | xyz:SPCX | short | 137.171 | 136.188 | +3.53 | consensus faded: consensus flipped to long |
| 08-10 00:00 | xyz:SKHX | long | 1030.01 | 995.183 | -24.09 | stop-loss |
| 08-10 05:00 | BTC | short | 64952.5 | 64574.3 | +2.58 | consensus faded: consensus flipped to long |
| 08-17 00:00 | xyz:KIOXIA | long | 344.172 | 401.159 | +105.57 | consensus faded: only 2 holders, 50% agree |
| 08-19 12:00 | BTC | long | 64511.2 | 78955.5 | +164.33 | consensus faded: only 1 holders, 100% agree |
| 08-19 21:00 | HYPE | long | 71.1846 | 68.7773 | -28.82 | stop-loss |
| 08-31 12:00 | HYPE | long | 81.8279 | 79.0607 | -33.48 | stop-loss |
| 09-01 21:00 | xyz:SKHX | long | 1189.79 | 1149.56 | -33.17 | stop-loss |
| 09-03 00:00 | BTC | long | 77358.7 | 80904.5 | +39.20 | consensus faded: only 6 holders, 50% agree |
| 09-04 18:00 | BTC | long | 79482.7 | 76794.9 | -33.87 | stop-loss |
| 09-07 12:00 | PUMP | long | 0.00453427 | 0.00438093 | -34.01 | stop-loss |
| 09-08 12:00 | io:ANTH | short | 2235.28 | 2310.95 | -30.25 | stop-loss |
| 09-11 00:00 | ETH | long | 2438.42 | 2355.96 | -27.84 | stop-loss |
| 09-15 19:00 | BTC | long | 75995 | 76141.9 | -0.22 | consensus faded: only 1 holders, 100% agree |
| 09-16 00:00 | LIT | long | 4.02681 | 4.51274 | +85.88 | consensus faded: only 2 holders, 50% agree |
| 09-17 20:00 | ZEC | short | 1489.55 | 1484.64 | +1.28 | consensus faded: only 1 holders, 100% agree |
| 09-19 02:00 | ETH | short | 2612.79 | 2644.52 | -11.35 | consensus faded: consensus flipped to long |
| 09-21 00:00 | ETH | long | 2647.52 | 2721.64 | +20.86 | consensus faded: consensus flipped to short |
| 09-21 02:00 | HYPE | short | 92.6447 | 95.7807 | -28.58 | stop-loss |
| 09-21 10:00 | BTC | short | 84691.6 | 84590.3 | +0.12 | consensus faded: consensus flipped to long |
| 09-24 11:00 | HYPE | long | 91.1876 | 92.5477 | +10.37 | consensus faded: only 2 holders, 50% agree |
| 09-25 21:00 | HYPE | long | 91.5518 | 92.3068 | +5.09 | consensus faded: only 1 holders, 100% agree |
| 09-28 04:00 | HYPE | long | 89.5417 | 86.5137 | -29.19 | stop-loss |
| 10-06 00:00 | NEAR | short | 5.29835 | 5.17379 | +17.10 | consensus faded: consensus flipped to long |
| 10-08 04:00 | BTC | short | 82690.6 | 81901.9 | +6.29 | consensus faded: consensus flipped to long |
| 10-08 16:00 | ZEC | long | 1116.16 | 1216.59 | +71.73 | consensus faded: only 1 holders, 100% agree |
| 10-17 22:00 | xyz:SOXL | short | 89.8091 | 92.8491 | -31.98 | stop-loss |
| 10-25 22:00 | xyz:NCLD | long | 14.8344 | 14.9675 | +6.31 | consensus faded: no top trader holds it now |
| 10-29 00:00 | HYPE | long | 80.6053 | 83.7591 | +28.51 | consensus faded: only 2 holders, 50% agree |
| 11-02 18:00 | NEAR | long | 3.93026 | 3.79736 | -31.73 | stop-loss |
| 11-04 00:00 | BTC | long | 77472.7 | 80219.9 | +28.34 | consensus faded: consensus flipped to short |
| 11-04 20:00 | HYPE | long | 83.4307 | 80.6093 | -31.55 | stop-loss |
| 11-05 18:00 | xyz:SNDK | long | 834.427 | 806.209 | -30.32 | stop-loss |
| 11-08 15:00 | HYPE | long | 77.4417 | 74.8229 | -29.19 | stop-loss |
| 11-09 14:00 | LIT | short | 3.12144 | 3.2271 | -28.16 | stop-loss |
| 11-12 00:00 | io:ANTH | long | 1809.7 | 1748.51 | -27.12 | stop-loss |
| 11-13 02:00 | xyz:AMD | short | 584.797 | 503.482 | +104.55 | consensus faded: only 1 holders, 100% agree |
| 11-18 20:00 | xyz:NVDA | long | 150.875 | 151.854 | +3.80 | consensus faded: only 4 holders, 50% agree |
| 11-20 00:00 | xyz:MU | long | 684.022 | 660.891 | -30.12 | stop-loss |
| 11-21 04:00 | xyz:NVDA | short | 128.726 | 133.083 | -28.74 | stop-loss |
| 11-30 02:00 | BTC | short | 59876 | 53024.5 | +88.57 | consensus faded: consensus flipped to long |
| 12-04 23:00 | BTC | long | 46043 | 44486 | -31.06 | stop-loss |
| 12-06 16:00 | HYPE | short | 61.6472 | 62.2371 | -9.52 | consensus faded: consensus flipped to long |
| 12-09 00:00 | ZEC | short | 769.355 | 795.398 | -29.58 | stop-loss |
| 12-11 00:00 | BTC | short | 46872.6 | 47363.7 | -9.90 | consensus faded: consensus flipped to long |
| 12-14 13:00 | STRK | short | 0.0386007 | 0.0399073 | -28.62 | stop-loss |
| 12-15 00:00 | BTC | short | 45694.1 | 45319.6 | +4.83 | consensus faded: consensus flipped to long |
| 12-16 00:00 | HYPE | short | 61.971 | 64.0687 | -27.33 | stop-loss |
| 12-16 12:00 | LIT | short | 2.17361 | 2.24719 | -26.49 | stop-loss |
| 12-18 00:00 | ETH | short | 1436.38 | 1450.22 | -8.22 | consensus faded: consensus flipped to long |
| 12-18 15:00 | BTC | short | 44741.6 | 46256.1 | -25.12 | stop-loss |
| 12-19 03:00 | xyz:XYZ100 | short | 27866.1 | 27881.9 | -1.61 | consensus faded: consensus flipped to long |
| 12-19 16:00 | ETH | short | 1562.32 | 1484.84 | +32.73 | consensus faded: consensus flipped to long |
| 12-22 01:00 | BTC | short | 44977.5 | 46500 | -25.29 | stop-loss |
| 12-23 10:00 | HYPE | short | 66.3318 | 68.5771 | -24.52 | stop-loss |
| 12-24 00:00 | ETH | long | 1526.26 | 1587.61 | +25.00 | consensus faded: only 2 holders, 50% agree |
| 12-26 02:00 | xyz:GOLD | long | 3642.42 |  |  | still open |
| 12-26 19:00 | HYPE | short | 70.1379 |  |  | still open |

## Caveats
- Before the last 30 days, traders are ranked on PnL curves sampled about every 10 days (that's all Hyperliquid keeps), so older rankings are coarser.
- A wallet whose 10,000-fill history doesn't reach back far enough is left out until its history starts.
- The trader pool was picked from today's leaderboard, which partly rewards last month's results. That flatters every trader's "next week" a bit (survivorship); the comparison between passers and others is fairer than the absolute numbers.
- The trader pool comes from today's leaderboard; traders who blew up and left it aren't in the past pools. That survivorship flatters older periods.
- Stops are checked on hourly candles (1-minute history doesn't go back far enough), and trades react on the hour, a bit slower than the live 15-minute checker.
- Rebuilt positions matched the live snapshot for 7602/7814 wallet-market pairs (high-frequency wallets excluded; they never pass the filters).
