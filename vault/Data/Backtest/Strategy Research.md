---
tags: [backtest, research]
updated: 2026-12-17
---
# Strategy Research (overnight, Dec 17)

**Setup.** 158 days (Jul 12 to Dec 17), hourly, real Hyperliquid prices and funding, fees and slippage on
every trade, $500 per run. Traders are scored each day using only data up to that day. Every idea was tuned on
**Jul 12 to Oct 31 (train)** and then judged on **Nov 1 to Dec 17 (test)**, which it never saw.
The two halves are opposite markets: **BTC +21% in train, −42% in test.**

## Approach 1: consensus trades (the current paper trader)
Enter when several top traders hold the same market on the same side. 69 variations.

| variation | train | test |
|---|---|---|
| current live rules (4+ holders, 75%, stop 10% of margin) | −11.8% | **+37.2%** |
| best in train (score-weighted, 3+ holders, 70%, volatility stop) | **+47.4%** | +3.9% |
| 3+ holders, 80%, volatility stop 1.5x | +39.4% | +21.5% |
| conviction-weighted, 3+ holders, 70%, volatility stop 3x | +37.5% | +39.0% |

- Only ~10 to 15 trades per period, so one trade swings everything. The train winners all lean on a single
  meme-coin trade (PUMP, about +$210); without it they were roughly flat.
- The ranking in train did **not** predict the ranking in test. That's the signature of noise, not an edge.
- The live rules mostly just went short: lost while BTC rose, won while it crashed.
- Tight stops, trailing stops, take-profits, time limits, top-10/top-50, and "fresh entries only" didn't help.

## Approach 2: mirror the top traders' portfolios (new)
Hold a blend of what the top 25 traders hold: each trader's exposure (position / their account), score-weighted,
skipping anyone above 7x, scaled to half, total capped at 3x. Rebalanced once a day; a market only trades when
it's more than 15% of equity off target. 158 variations.

| variation | train (BTC +21%) | test (BTC −42%) | max drawdown (train / test) |
|---|---|---|---|
| **top 25, ≤7x, half size, daily rebalance** | **+21.0%** | **+32.5%** | 17.8% / 6.0% |
| same, top 10 | +20.2% | +30.5% | 17.8% / 6.0% |
| same, full size, 30% band | +30.9% | +71.3% | 31.8% / 11.3% |
| same, hourly rebalance | +14.7% | +25.8% | 15.3% / 6.2% |
| same, but ≤5x traders | −1.3% | +17.6% | |
| same, but ≤10x / no cap | −2.8% | +33.3% | 29.1% / 5.8% |

- **The only approach that made money in both halves**, in opposite markets, at low exposure (about 0.3x to 0.6x
  gross on average).
- Over the whole period: +60% vs BTC −30%. The profit is spread out: BTC (+$143), SNDK (+$80), NEAR (+$52),
  ORCL (+$43), CASHCAT, HYPE, SOL. Biggest losers: ETHFI (−$21), ETH (−$10).
- Rebalancing hourly costs too much in fees; daily is the sweet spot.
- The 7x trader cap mattered in train; in test every cap made money. Treat that cap as a soft spot.

## What I changed
- The consensus paper trader keeps running as is, for comparison.
- Added **Account 2: Mirror** to the live paper trading (simulated only), with the top setting above.
  Both run side by side in [[Paper Trading]].

## Caveats
- Only ~7 traders a day (1 to 16) had full position history in the early months; later months are better covered.
- Survivorship: the trader pool comes from today's leaderboard.
- One 5-month sample. The mirror's two halves agreeing is encouraging, not proof. The live paper account is the real test.

## Control tests: skill or just hype?

Same mirror engine (0.5x their exposure, 3x cap, daily rebalance, fees and funding), different inputs.

| strategy | train (Jul 12 to Oct 31) | test (Nov 1 to Dec 17) | full |
|---|---|---|---|
| Mirror, our top 25 | +21.0% (dd 17.8%) | +32.5% (dd 6%) | +60.4% (Sharpe 2.94) |
| Random traders who failed our filters, median of 12 | -2.6% | +6.0% | +5.0% |
| Random traders from everyone, median of 12 | -2.9% | +9.4% | +6.7% |
| Trend 10-day, BTC+ETH 0.5x | -17.9% | +12.9% | -5.7% |
| Trend 20-day, BTC+ETH 0.5x | +9.2% (dd 7.9%) | +20.6% | +29.0% (Sharpe 2.99) |
| Trend 50-day, BTC+ETH 0.5x | -4.9% | +12.0% | +7.1% |
| Always short BTC+ETH 0.5x | -13.3% | +20.6% | +1.6% |

- 0 of 24 random draws beat the mirror in any period, so the trader selection adds real value.
- 20-day trend on BTC+ETH made about half the mirror's return with a similar Sharpe and lower drawdown. Part of the mirror's edge is likely momentum the top traders ride.
- Caveats: early random pool is the 195 screened wallets; the 20-day lookback was one pick of three.

Code: `scripts/controls.py`.

## Concentration check (40% rule)

Evan's rule: no single trade should be more than 40% of the profit. Tested two ways.

**Strategy check:** a result only counts if it still makes money with its best single trade removed, and with its best coin removed.

| strategy | full return | max dd | Sharpe | without best trade | without best coin |
|---|---|---|---|---|---|
| Mirror (live Account 2) | +60.4% | 17.8% | 2.94 | +25.0% (BTC short) | +35.0% (BTC) |
| Mirror, BTC/ETH left out | +38.1% | 10.7% | 2.11 | +27.1% (NEAR) | +22.2% (SNDK) |
| Mirror + 40% trader filter | +32.0% | 23.6% | 1.69 | +4.1% | +15.5% |
| Mirror + filter, no BTC/ETH | +21.8% | 9.4% | 1.39 | +13.4% | +8.6% |
| Trend 20d BTC+ETH | +29.0% | 7.9% | 2.99 | +16.4% | +13.8% |

By half (mirror, live rules): train +21.0% (ex best trade +10.7%), test +32.5% but only +3.6% without the BTC short. So over the full period the mirror passes the 40% rule (best trade is ~35% of profit), but its crash-period gain was mostly one trade.

**Trader filter** (drop traders whose biggest closed trade is >40% of their 90-day profit): it made the mirror worse in both halves (train +4.9% vs +21.0%, test +20.4% vs +32.5%) with a deeper drawdown. Likely reasons: the passer pool is already small (often 3 to 10 traders a day), and the filter only sees closed trades, so it removes traders who took profit while keeping ones sitting on big open gains. Left off by default (`ScoreRules.max_top_trade_share`), the share is still computed.

Without BTC and ETH, the mirror still made +38% with a lower drawdown, but almost all of it in Jul to Oct; in the Nov to Dec crash it made +2.6%.

Code: `scripts/concentration.py`.

Code: `scripts/research.py` (consensus), `scripts/mirror.py` (mirror), `scripts/research_cache.py`.

## Copy backtest on real fills (2026-12-18)

![[fee-curves.png]]


Traders picked walk-forward from the 48k-wallet universe (strict: 90d return >= 20%, drawdown <= 10%, top 25 by Sharpe, positions rebuilt from 2.6M fills of 575 wallets). Jun 2 to Dec 17 2026, hourly prices, funding, order-book costs.

What the traders themselves did (fills): 169 of 198 picked traders made money trading; about 73% of their net trading profit came from trades held longer than 6 hours, so most of it is copyable in principle.

Sizing fix: account values are sampled every 1-2 weeks and jump with deposits/withdrawals, which made copied sizes wrong. Each trader is now scaled by their own typical book size (30-day median), at 1x = their normal size.

| copy setup (1h delay) | full return | max dd | costs |
|---|---|---|---|
| no fees, no delay (upper bound) | +10.0% | 5% | $0 |
| Liquid-like fees 0.095%, hourly | +0.7% | 7% | $47 |
| Liquid-like fees, every 4h | +1.6% | 6% | $31 |
| Hyperliquid taker 0.045%, every 4h | +4.6% | 5% | $16 |
| Hyperliquid taker, every 4h, 2x | +8.9% | 9% | $43 |
| Maker 0.015%, hourly, 2x | +21.0% | 11% | $30 |
| 4h delay, Liquid-like fees | -4.9% | 9% | $45 |

Verdict: the picked traders' positions do carry an edge (about +10% in 5.5 months at ~0.5x gross before costs, Sharpe ~2), but copying them is mostly a fee problem: at ~0.1% per trade the edge is eaten. Lower fees (Hyperliquid directly, or limit orders) and fewer adjustments are what make it work. Results swing a lot between settings and halves, so this is suggestive, not proven. Delay matters: 4 hours late turns it negative.

Code: `scripts/copy_candidates.py`, `scripts/copy_backtest.py` (`exposures_book_norm`).

## Making the copy better? (2026-12-18, scripts/copy_improve.py)
Same strict picks and real fills as above, Hyperliquid fees, settings chosen on Jul 13 – Sep 30 and judged on Oct 1 – Dec 16. Full table: [[copy-improve-summary.csv]].

| setup | Jul–Sep | Oct–Dec | full | trades/day |
|---|---|---|---|---|
| Account 4 as live (market, every 4h, 1x) | +5.5% | +1.6% | +4.6% | 7 |
| Same, limit orders 0.05% better than open | +5.7% | +2.1% | +4.7% | 7 |
| Hourly, 2x size, limit at open | +15.2% | −2.0% | +13.3% | 21 |
| Only traders with long usual holds (2h+), 3+ agree | +3.5% | −1.2% | +3.4% | 2 |

- **Long-hold traders:** the picks' median hold is only ~1.6h; keeping only traders who usually hold 2h/6h/12h+ cut returns, before and after Sep.
- **Consensus (3 or 5 picks agree):** no reliable gain; fewer trades but less profit.
- **Limit orders, honest fills:** a limit only fills when price trades through it, so we get filled mostly when the price is moving against us. Fill rate 86–95%. Gain over market orders is small (~0–1 point). The earlier "+21%" assumed every limit filled at the open; that was too generous.
- **Walk-forward:** the best settings on Jul–Sep all did worse than Account 4's simple setup on Oct–Dec. Nothing here earns a new paper account.
- Verdict: keep Account 4 as is; the remaining question is whether the edge holds live at all (Oct–Dec was only +1.6%).
