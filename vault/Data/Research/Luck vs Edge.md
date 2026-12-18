---
tags: [research, skill-test]
---
# Luck vs Edge

48,254 wallets, 154 weekly cutoffs from 2023-12-12 to 2026-11-17 (median pool 9086 traders with $10k+). At each cutoff: pick traders from the past 90 days only, then measure their next 30 days. Compared with 2,000 random sets of 25 from the same pool.

| picks | traders | avg next 30d | typical (median) | vs random | t-stat | months beating random | vs careful random | t-stat | traders up |
|---|---|---|---|---|---|---|---|---|---|
| Our filters, top 25 by Sharpe | 25 | +11.1% | +6.4% | +7.0% | 3.2 | 76% | +6.4% | 4.7 | 73% |
| Everyone passing our filters | 1561 | +5.6% | +2.4% | +1.5% | 0.9 | 71% | +0.6% | 1.7 | 57% |
| Top 25 by Sharpe (no filters) | 25 | +8.8% | +1.6% | +4.7% | 1.9 | 64% | +3.9% | 2.6 | 82% |
| Top 25 by 90d return | 25 | -0.0% | -1.1% | -4.1% | -1.4 | 45% | -5.7% | -2.2 | 49% |
| Worst 25 by 90d return | 25 | -39.9% | -67.1% | -44.0% | -15.2 | 1% | -46.4% | -17.7 | 25% |
| Random 25 | 25 | +4.1% | +4.3% | | | | | | |
| Random 25 careful (drawdown <=15%) | 25 | +4.5% | | | | | | | |

Rank correlation, past 90d vs next 30d: return +0.047 (t 1.7), Sharpe +0.042 (t 2.0).

How to read: t-stat above about 2 would be significant for one rule tested once. We've tried many rules on this project, so treat 3.3 as the bar for real evidence.

![[skill-over-time.png]]

Limits: curve points are 1-2 weeks apart; leverage and activity filters can't be applied from curves (raw drawdown <=15% stands in for the copy-drawdown rule); traders who stop reporting in the next 30 days are left out of that cutoff (share shown in the CSV).
## Stress tests

Same test, one setting changed at a time. "vs careful" = our top picks minus random traders with the same drawdown cap.

| variant | vs random | t | vs careful | t | months beating careful | vs careful, up markets | vs careful, down markets |
|---|---|---|---|---|---|---|---|
| base 90d->30d | +7.0% | 3.3 | +6.4% | 4.7 | 82% | +3.5% | +10.8% |
| lookback 60d | +6.9% | 3.8 | +4.8% | 3.7 | 74% | +1.4% | +10.3% |
| lookback 180d | +4.3% | 1.8 | +5.2% | 3.6 | 80% | +2.6% | +8.5% |
| horizon 7d | +2.5% | 3.4 | +1.9% | 4.0 | 72% | +0.2% | +3.9% |
| horizon 90d | +13.5% | 4.3 | +13.1% | 7.1 | 84% | +11.3% | +17.0% |
| accounts $100k+ | +2.4% | 1.1 | +3.8% | 2.9 | 71% | +1.8% | +7.1% |
| accounts $1M+ | -2.0% | -0.7 | +0.9% | 0.6 | 55% | -1.6% | +4.5% |
| top 10 | +7.6% | 3.0 | +7.0% | 4.2 | 72% | +2.4% | +14.4% |
| top 50 | +6.5% | 2.9 | +6.0% | 4.6 | 86% | +3.9% | +9.1% |
| stricter: ret 20%, dd 10% | +8.4% | 4.0 | +8.0% | 6.9 | 86% | +6.6% | +10.0% |
| looser: ret 5%, dd 25% | +6.0% | 2.7 | +5.2% | 3.3 | 74% | +0.6% | +12.2% |

## Verdict (2026-12-18)
- Picking traders with our filters, then the top 25 by Sharpe, beat random traders with the same drawdown by about 6% a month, in 82% of months, t 4.7. That clears the 3.3 bar set for having tried many rules.
- It holds across lookbacks (60/90/180 days), horizons (7/30/90 days), top 10/25/50, and in both up and down markets (bigger in down markets).
- It fades with account size: about +4% for $100k+ accounts and about 0 for $1M+.
- Chasing last quarter's top returns does worse than random. Last quarter's worst traders keep losing (t -15).
- Caveats: these are the traders' own returns at their own leverage, not ours after copying; the universe is today's leaderboard, so some survivorship remains (random traders still show about +4% a month); curve points are 1-2 weeks apart.

Code: `src/lcr/skill.py`, `scripts/skill_stress.py`. Data: release asset universe.sqlite.gz.

## Versus the market (BTC, Nasdaq 100)

Same 154 test months, next-30-day returns lined up with BTC and the Nasdaq 100 over the same 30 days.

| | avg next 30d | beat BTC | beat Nasdaq 100 |
|---|---|---|---|
| Our top 25 | +11.1% (median +9.0%) | 70% of months | 81% of months |
| Careful random 25 | +4.5% | | |
| BTC | +1.6% | | |
| Nasdaq 100 | +1.5% | | |

Regression on BTC and Nasdaq 100 returns (alpha = what's left after market moves; Newey-West t):
- Our top 25: alpha +11.1% / 30d (t 6.3), beta to BTC 0.23, to Nasdaq -0.28, R² 0.06. Their results barely move with the market.
- Our top 25 minus careful random: alpha +7.2% / 30d (t 6.1).
- Careful random alone: alpha +3.9% (t 1.7). Random traders "making" ~4% a month is a sign of leftover survivorship bias, so trust the relative numbers more than the absolute ones.
- When BTC rose, our picks made +13.8% (BTC +12.3%); when BTC fell, they still made +8.0% (BTC -10.5%).

These are the traders' own returns at their own leverage (~4x account-wide), not ours after copying.
