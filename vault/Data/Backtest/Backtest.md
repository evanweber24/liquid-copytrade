---
tags: [backtest]
updated: 2026-12-17 02:50
---
# Backtest

Generated 2026-12-17 02:50 UTC from 2026-11-19 to 2026-12-17. Prices: Hyperliquid hourly candles and hourly funding.
Nothing here uses hindsight: each day traders are scored only on data up to that day, and each hour their positions are rebuilt from their own fills up to that hour.

## 1. Skill test: do top-ranked traders keep winning?
Rank everyone with data up to a cutoff, then measure each trader's time-weighted return over the next 7 days. A rank correlation near 0 means past rank says nothing about the next week.

| cutoff | wallets | passers | rank corr | top 10 next | passers next | others next | % positive (passers vs others) |
|---|---|---|---|---|---|---|---|
| 7 days ago | 458 | 9 | +0.33 | +2.8% | +2.8% | +1.0% | 78% vs 60% |
| 14 days ago | 427 | 6 | +0.33 | +4.0% | +4.0% | +2.5% | 83% vs 57% |
| 21 days ago | 418 | 14 | -0.15 | +2.2% | +2.2% | +3.6% | 57% vs 75% |
| 28 days ago | 396 | 6 | +0.35 | +6.9% | +6.9% | +0.0% | 83% vs 50% |
| all days ago | 1699 | 35 | +0.23 | +2.9% | +3.1% | +1.8% | 71% vs 61% |

## 2. Walk-forward backtest of the paper strategy

![[backtest-equity.png]]

| variant | return | max drawdown | trades | win rate | stopped out | fees | funding |
|---|---|---|---|---|---|---|---|
| baseline (4+ holders, 75%, stop 5% of margin) | +5.2% | 11.5% | 6 | 20% | 4 | $5.28 | $+0.60 |
| looser entry (3+ holders, 70%) | -6.0% | 18.5% | 13 | 27% | 7 | $11.25 | $+1.74 |
| stricter entry (5+ holders, 80%) | -5.6% | 5.8% | 3 | 0% | 3 | $2.82 | $+0.05 |
| wider stop (10% of margin) | +9.4% | 13.5% | 5 | 50% | 2 | $4.56 | $+1.17 |
| no stop | +4.4% | 15.0% | 6 | 40% | 0 | $5.50 | $+0.94 |

| benchmark (same period) | return |
|---|---|
| hold BTC long, 1x | -28.3% |
| hold BTC short, 1x | +28.3% |

### Baseline trades
| opened (UTC) | market | side | entry | exit | PnL | reason |
|---|---|---|---|---|---|---|
| 11-26 00:00 | BTC | short | 60405.8 | 61443.3 | -9.55 | stop-loss |
| 11-29 01:00 | BTC | short | 59178.4 | 60194.8 | -9.37 | stop-loss |
| 12-04 00:00 | BTC | short | 52824.6 | 47209.6 | +50.72 | consensus faded: consensus flipped to long |
| 12-05 00:00 | HYPE | long | 61.6128 | 60.5556 | -10.45 | stop-loss |
| 12-08 22:00 | BTC | short | 47407.3 | 48221.5 | -9.91 | stop-loss |
| 12-15 00:00 | BTC | short | 45694.1 |  |  | still open |

## Caveats
- Only ~30 days of fills are stored, so this is one month of one market regime. Treat it as a first read, not proof.
- The trader pool was picked from today's leaderboard, which partly rewards last month's results. That flatters every trader's "next week" a bit (survivorship); the comparison between passers and others is fairer than the absolute numbers.
- Stops are checked on hourly candles (1-minute history doesn't go back far enough), and trades react on the hour, a bit slower than the live 15-minute checker.
- Rebuilt positions matched the live snapshot for 1860/1922 wallet-market pairs (high-frequency wallets excluded; they never pass the filters).
