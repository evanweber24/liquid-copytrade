# 10 AM open and rejection blocks: backtest report

Backtest only. No orders were placed. The rules were written down and committed
before anything was run (`lab/tenam/SPEC.md`, commit f89aa31). Code is in
`lab/tenam/` and the raw numbers are in `results/tenam/`.

## Short answer

**Neither setup has an edge when it is run as fixed rules.** In 2017-2024 both lose a
little after costs, and both do about as well as random trades with the same timing,
stops and targets. 2025-26 looks better for the 10 AM setup (+8.8 pts a trade), but
that is only 40 trades with t = 1.0, which is within luck. In 2013-16 it was clearly
negative. On a Topstep 50K, both lose money per attempt. The core noise-band rule makes
about +$350-400 per attempt over the same years.

**10:00 is not a special hour.** After the first sizeable move from the 10:00 open, the
4-hour candle closes on the *opposite* side of the open 43.5% of the time. From 11:00
(not a 4-hour open) the figure is 43.2%, and from 13:00 it is 44.3%. The
"manipulation, then reversal" pattern is no stronger at 10 AM than at any other hour.

## How the discretionary parts became rules

| His words | Rule used |
|---|---|
| 10 AM open, "manipulate up = bearish" | O = 10:00 open. Bearish if price reaches O + M before it goes 2 pts below O, by 10:30. M = 0.15 × the 14-day average 10-11 AM range (about 25 pts lately). Bullish is the mirror image |
| "no bottom wick", "2 pts = no wick" | 2-pt tolerance (scaled to price) |
| "two candle closes below 10 AM" | Two 1-min closes below O by 10:45 (variant: also a 5-min close) |
| "limit at 10 AM" | Limit at O, filled only if price trades through it by 1 tick. Cancelled if the target prints first, or at 11:00 |
| "draw on liquidity" | Nearest untaken level among the 9:30-10:00 low, the overnight low, the prior-day low and equal lows (two 5-min swings within 2 pts) |
| "1:5, at least a 20-pt stop" | Stop = target distance / 5, but at least 0.2 × the 10-11 range average (≈ 33 pts in 2026). Skip the trade if reward:risk falls below 2 |
| Rejection block | 1-min candle that sweeps an untaken 3-bar swing high by 1 tick and closes back below it, bearish close, wick ≥ 50% of the range and ≥ the body |
| "PDA" confluence | The wick also tags a 5/15-min unfilled FVG, a 5/15-min order block, the midnight / 9:30 / 10:00 open, or the prior-day high |
| "closest short-term low" | Nearest 1-min 3-bar swing low at least 1R away (otherwise 2R) |
| Your rules | 30-min max hold, max 2 losses a day, one position at a time |

## Headline numbers (1 NQ, after commission + 2 ticks slippage, stops 1 tick worse)

| | Trades/wk | Win % | Net pts/trade | $/trade NQ (MNQ) | t | Without best 5% | vs random (pct) | Topstep EV/attempt (pass %) |
|---|---|---|---|---|---|---|---|---|
| **10 AM (A0) 2017-24** | 0.5 | 35 | -1.2 | -$25 (-$3) | -0.5 | -7.5 | 49th | -$239 (10%) |
| 10 AM (A0) 2025-26 | 0.4 | 45 | +8.8 | +$176 (+$17) | 1.0 | +3.8 | 88th | -$209 (34%) |
| 10 AM 2013-16 (CFD) | 0.8 | 30 | -4.6 | -$91 | -1.7 | -9.3 | | |
| **Rejection block (B0) 2017-24** | 3.9 | 35 | -0.7 | -$15 (-$2) | -1.2 | -4.2 | 72nd | -$68 (20%) |
| Rejection block (B0) 2025-26 | 4.1 | 33 | +0.5 | +$11 (+$0.3) | 0.3 | -4.7 | 82nd | +$67 (24%) |
| Rejection block 2013-16 (CFD) | 2.8 | 40 | +0.6 | +$12 | 0.6 | -2.3 | | |
| Core noise-band rule 2017-24 | 7.5 | 58 | +2.2 | +$44 | 3.3 | | | +$434 (45%) |
| Core noise-band rule 2025-26 | 6.9 | 58 | +3.5 | +$70 | 1.6 | | | +$336 (32%) |
| ES 10 AM 2017-24 / 25-26 | 0.5 / 0.4 | 37 / 42 | -0.1 / +1.2 (ES pts) | | -0.1 / 0.8 | | 96th / 94th | -$293 / -$298 |
| ES rejection block 2017-24 / 25-26 | 2.2 / 3.1 | 34 / 35 | -1.0 / -0.8 (ES pts) | | -4.8 / -2.0 | | 20th / 43rd | -$200 / -$155 |

2017-24 points are scaled to NQ = 21,000. "vs random" is where the real average sits
among 500 random copies with the same entry time, direction, stop and target. The bar to
clear was the 95th. Topstep EV is per attempt, after fees.

The 10 AM setup by year (net pts/trade): 2017 -0.6, 2018 -11.5, 2019 -1.0, 2020 -6.1,
2021 -11.6, **2022 +24.1**, 2023 -0.7, 2024 +2.4, **2025 +12.8**, 2026 +1.5. One good
year in three is what noise looks like. It also only fires about once every two weeks,
because a clean move up with almost no dip below the open is rare (26% of days). That is
too few trades to pass and get paid inside a prop eval, so the prop EV is negative even
in 2025-26.

The pre-registered verdict needed all of these in 2017-24: net > 0, t ≥ 2, ≥ 95th
percentile vs random, still positive without the best 5% of trades, and a positive
2025-26. **A0 fails 4 of 5 and B0 fails 4 of 5.** Each passes only the positive
2025-26 check, which was weak by design.

## Variants and his "don't trade" filters (2017-24 net pts/trade; 2025-26 in brackets)

* **Filters pointed the way he said, but too weakly to trust.** Skipping days where
  overnight expanded >1.25× its average: -1.2 → +0.3 (+13.1). All four filters together:
  +0.7 (+16.5), on only 131 + 30 trades. The days the filters *would* skip did worse:
  -4.5 (-14.2) on 80 + 10 trades. The NQ/ES correlation filter did almost nothing. Skipping
  CPI/NFP days and FOMC days helped a little. None of these differences is statistically
  reliable (t ≈ 1), and filtered A0 still loses money on a prop account.
* **Holding to 12:00 beat the 30-min cap:** +2.1 (+11.9) vs -1.2 (+8.8). That fits his
  trades running longer, but t = 0.6.
* **Best 10 AM variant in 2017-24** (stop above the manipulation high + 2): -0.2 pts,
  64th percentile vs random. No stop/target combination got t above 0.5. Break-even at 1R
  and the rejection-block re-entry both made things worse.
* **Rejection block:** needing the PDA confluence helped a little over a sweep alone
  (-0.7 vs -1.0). The 5R target was the best (-0.3; +2.3 in 2025-26, 94th percentile).
  The 50%-of-wick limit entry and all-day trading were worse. ES was clearly negative.
* **ES 10 AM was the one near-miss.** It ranked at the 96th / 94th percentile vs random,
  so its timing was a bit better than chance, but the gain is smaller than costs
  (-0.1 / +1.2 ES pts a trade), and the same rule on NQ was 49th.
* **Overlap with the core rule:** daily P&L correlation ≈ 0. So it would diversify if it
  made money, but it doesn't.
* **Deflated Sharpe (N = 991 lab trials):** 0.01 (A0 2017-24), 0.54 (A0 2025-26), 0.00
  (B0 2017-24). None is close to the 0.95 bar.

## Rules I had to approximate

* **PPI dates are not in the news filter.** BLS blocks automated downloads, so the "red
  folder" filter uses only CPI and NFP dates (both exact).
* The stop floor "0.2 × 14-day ATR-based minimum, e.g. 15 pts" was read as 0.2 × the
  average 10-11 AM range. That is 20-35 pts in 2024-26 and about 5 pts in 2017.
* "Strongest draw on liquidity" is a judgment call. Here it is the nearest untaken level
  from a fixed list. SMT divergence was not modelled (break-even at 1R stands in for it).
* For the rejection block with filters, the 9:30-10:00 correlation is only known at
  10:00, so that one filter applied only to signals after 10:00.
* 2013-16 uses the Dukascopy CFD (quotes, not futures), as in earlier rounds.

## Bottom line

As mechanical rules, the 10 AM model and rejection blocks are coin-flips that lose the
spread. 2025 was a good year for the 10 AM setup, which may be why it feels "weirdly
consistent" right now, but 2017-24 and 2013-16 don't back that up. It's possible his
by-eye selection adds what these rules miss. A backtest can't test that. A forward paper
log of the exact trades he marks could. For now the core noise-band rule is still the
only thing in the lab that beats random.

36 trials logged (`tenam_*` in `results/nqimp/trials_nqimp.csv`). Lab total is now **991**.

## Addendum M: previous-session "mood" and a version that trades more often

Added after Evan's feedback and pre-registered (SPEC addendum M, commits d8474e6 and
654a792). **Trend day** = overnight broke the prior-day high or low and was still past
it at 9:29 (33% of days). **Absorption** = 3 or more separate touches of the session
high or low between 8:30 and 10:00 without a break (only 1.4% of days, too rare to test).
**L0** = a looser 10 AM rule tuned on 2017-24 trade frequency only (no P&L looked at),
built to get closer to the YouTuber's 3-4 days a week. Its changes: whichever side reaches
M first sets the bias, M = 0.10 × A, the manipulation can come up to 11:00, and the
stop/target are the minimum stop and 3R. "vs rand" = percentile against 500 matched
random trades (95th needed). The core rule makes +$434 / +$336 per attempt in the same
periods.

| Cell | Days/wk 17-24 / 25-26 | Trades 17-24 / 25-26 | Net pts/trade 17-24 / 25-26 | t 17-24 | vs rand 17-24 / 25-26 | Topstep EV 17-24 / 25-26 |
|---|---|---|---|---|---|---|
| A0 (primary) | 0.53 / 0.41 | 211 / 40 | -1.2 / +8.8 | -0.5 | 44 / 89 | -$238 / -$216 |
| A0 trend day only | 0.15 / 0.17 | 60 / 17 | -4.1 / +12.4 | -1.0 | 21 / 88 | -$287 / -$279 |
| A0 non-trend only | 0.38 / 0.24 | 151 / 23 | -0.1 / +6.1 | 0.0 | 60 / 75 | -$265 / -$290 |
| A0 non-trend + all filters | 0.26 / 0.19 | 103 / 19 | +1.0 / +12.2 | 0.2 | 76 / 88 | -$283 / -$298 |
| A0 three closes | 0.50 / 0.36 | 200 / 35 | +0.1 / +6.0 | 0.0 | 65 / 76 | -$246 / -$255 |
| **L0 (loose, ~3 days/wk)** | **2.90 / 2.96** | 1158 / 289 | **-2.8 / -2.0** | **-2.6** | **3 / 40** | -$71 / -$34 |
| L0 trend day only | 0.94 / 1.07 | 374 / 105 | -2.7 / -6.7 | -1.3 | 17 / 11 | -$181 / -$97 |
| L0 non-trend only | 1.96 / 1.88 | 784 / 184 | -2.9 / +0.7 | -2.2 | 3 / 68 | -$88 / +$8 |
| L0 non-trend + all filters | 1.39 / 1.45 | 553 / 142 | -2.0 / -0.7 | -1.2 | 22 / 58 | -$113 / -$73 |

Absorption cells had 0-14 trades and are not shown (all in `mood.csv`).

**What this says:** non-trend days were slightly better than trend days for the 10 AM
setup, which matches the "don't trade after the previous session expanded" advice. But
nothing reached significance. When the rule is loosened to trade about 3 days a week, it
does *worse* than random (3rd percentile, t = -2.6 in 2017-24). The extra trades are
low-quality, and the mood tags don't rescue them. So the YouTuber's 3-4 trades a week
aren't explained by any version of the rule here. If his trades are better, the
difference comes from judgment this backtest can't copy. 18 more trials; lab total is
**1009**.

## Addendum E: the 10 AM model as Evan wrote it

Pre-registered (SPEC addendum E, commit 6f25abd). The direction comes from the draw on
liquidity (the nearest untaken level), and it is only traded when the trend agrees (price
vs the prior-day midpoint). The manipulation has to go against that direction and tag a PD
array (FVG, order block, key open, session low/high or a swing). One close back across the
10 AM open confirms. The limit goes at the open, or at a 1-min FVG in the distribution leg.
The stop sits beyond the manipulation extreme and the target is the DOL. The news filter
skips only FOMC days, not CPI/PPI/NFP.

Share of days that pass each step (2016-26): DOL and trend agree 62%, manipulation
against them 44%, confirmation close 30%, PD array tagged 27%, **reward:risk of at least 2
only 0.8%**, filled 0.5%.

| Cell | Days/wk 17-24 / 25-26 | Trades | Net pts/trade 17-24 / 25-26 | t 17-24 | vs rand | Topstep EV 17-24 |
|---|---|---|---|---|---|---|
| E0 (as written) | 0.03 / 0.02 | 11 / 2 | -8.6 / -44.4 | -0.7 | 23 | -$294 |
| E without the DOL/trend step | 0.95 / 0.98 | 378 / 96 | -2.7 / +0.8 | -1.1 | 20 / 67 | -$136 |
| E without the PD-array step | 0.03 / 0.03 | 12 / 3 | -9.4 / -41.4 | -0.8 | 21 | -$294 |
| **E with a rejection-block entry at the open** | 0.29 / 0.24 | 115 / 23 | **+0.4 / -4.2** | 0.2 | 89 / 29 | -$294 |
| E-RB + filters | 0.21 / 0.19 | 84 / 19 | +0.5 / +0.3 | 0.2 | 83 / 61 | -$294 |
| E hold to 12:00 / E + filters | 0.03 / 0.02 | 11 / 7 | -5.0 / -14.2 | | | |

**What this says:** the written model almost never offers a trade. A stop placed beyond
the manipulation is wide, and the nearest draw on liquidity is close by design, so a 1:2
reward:risk is rarely available. On the strict reading it showed up on about 1 day in 125.
Using his rejection-block entry trigger at the 10 AM open fixes the stop size and gives
about one trade every 3-4 weeks. That version breaks even (+0.4 pts, 89th percentile vs
random) but isn't significant and fades in 2025-26. Making it trade 3-4 days a week means
dropping parts of the model, and those versions lose (see Addendum M). 7 more trials; lab
total is **1016**.

## Addendum C: confidence-scaled reward:risk, 10-11 AM, no day filters

Pre-registered (SPEC addendum C, commits 3ebc636 and the amendment after it). Same 10 AM
signal as A0. The stop is volatility-based: 0.12 × the average 10-11 AM range, about
12 pts at 2024 prices and about 25 now. The target is 3R, 4R or 5R depending on a
confidence score with one point each for: the manipulation tagged a PD array, a 5-min
close beyond the open, and trend agreement. Trades exit at the target, the stop or 11:00.
No day filters.

| Cell | Days/wk 17-24 / 25-26 | Trades | Win % | Avg R | Net pts/trade 17-24 / 25-26 | t 17-24 | vs rand 17-24 / 25-26 | Topstep EV 17-24 / 25-26 |
|---|---|---|---|---|---|---|---|---|
| **C0 (confidence 3-5R)** | 0.67 / 0.49 | 268 / 48 | 28 | +0.07 | **+2.0 / +3.8** | 1.1 | **97 / 82** | -$277 / -$266 |
| C0, score 1 | 0.26 | 105 | 32 | +0.18 | +3.3 / +6.6 | 1.2 | 97 | |
| C0, score 2 | 0.31 | 123 | 28 | +0.17 | +3.0 / -2.4 | 1.0 | 96 | |
| C0, score 3 (highest) | 0.10 | 38 | 16 | -0.47 | -4.5 / +10.0 | -1.0 | 20 | |
| Flat 3R | 0.63 / 0.46 | 251 / 45 | 31 | +0.09 | +1.8 / -0.4 | 1.0 | 97 / 64 | -$284 / -$269 |
| Flat 5R | 0.72 / 0.51 | 287 / 50 | 25 | +0.07 | +1.8 / +5.5 | 0.9 | 97 / 88 | -$271 / -$264 |
| Only score 2+, 5R | 0.41 / 0.35 | 165 / 34 | 24 | +0.07 | +1.9 / +4.3 | 0.7 | 90 / 77 | |
| Stop 0.08 × range | 0.59 | 235 / 42 | 23 | -0.10 | -0.7 / -0.2 | -0.6 | 68 / 62 | |
| Stop 0.16 × range | 0.71 | 283 / 49 | 29 | +0.01 | +0.8 / +8.6 | 0.4 | 85 / 93 | -$250 / -$230 |
| Loose (no-wick rule relaxed) | 2.30 / 2.47 | 916 / 242 | 25 | -0.07 | -0.7 / -3.6 | -0.7 | 64 / 15 | -$112 / -$63 |

**What this says:** this is the best version of the 10 AM setup so far. With a tight
volatility stop, a 3-5R target and an 11:00 exit, it beats 97% of matched random trades
in 2017-24 and stays positive in 2025-26. But the edge is small: +2 pts (about +0.07R) a
trade with t ≈ 1. That isn't significant, and it fails the pre-registered bar (t ≥ 2). The
confidence score does **not** sort the trades: the highest-confidence bucket was the
worst. It trades only about 0.5-0.7 days a week, which is too rare to pass a Topstep eval,
so the prop EV is negative. Loosening it to about 2.3 days a week erases the edge. 7 more
trials; lab total is **1023**.

## Addendum P: pairing with the core rule

Pre-registered (SPEC addendum P). The core rule and C0 run in one account, in time order,
one position at a time (first signal wins). The bias check skips a core entry at 10:30
when it goes the same way as that day's 10 AM manipulation.

| 1 NQ | Trades/wk 17-24 | Net pts/trade 17-24 / 25-26 | $/yr 17-24 / 25-26 | Max DD 17-24 | Topstep EV 17-24 / 25-26 (full test) | Pass % | vs random |
|---|---|---|---|---|---|---|---|
| Core alone | 7.5 | +2.20 / +3.48 | $13.5k / $11.3k | $34.1k | $415 / $354 | 43 / 32 | 99.9 / 94 |
| Core + 10 AM add-on | 8.2 | +2.18 / +3.60 | $14.9k / $9.7k | $33.5k | **$482 / $279** | 43 / 30 | 99.9 / 90 |
| Core + 10 AM bias check | 7.3 | +2.10 / +3.39 | $13.0k / $9.9k | $34.1k | $418 / $296 | 44 / 32 | 99.8 / 93 |

Daily P&L correlation between core and the add-on: -0.01 (2017-24), +0.03 (2025-26).

**What this says:** the add-on helped in 2017-24 (+$67 per attempt, +$1.5k a year) but
hurt in 2025-26 (-$75 per attempt), because it sometimes takes the slot of a better core
trade around 10:00-10:30. The bias check makes no real difference. Neither beats the core
alone clearly enough to change the paper setup. **Keep the core rule as it is.** 2 more
trials; lab total is **1025**.
