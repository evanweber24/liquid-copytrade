---
tags: [plan, future]
status: idea
---
# Prediction Markets (future project)

Reuse this project's framework (collect → score traders → consensus → paper test) on prediction markets once the perps version has finished its paper test. See [[Build Plan]].

## What carries over
- Daily data pull and SQLite storage ([[Data Pipeline]], [[Database]])
- Trader scoring with hard filters plus a composite score ([[Trader Scoring]])
- Consensus signal across top traders ([[Consensus Signal]])
- Paper test before any money ([[Paper Trading]])
- The Obsidian data notes (Data Index, daily, traders, markets)

## What changes
- **Score on calibration, not PnL curves.** Bets resolve to right or wrong, so check whether a trader's 70% bets come true about 70% of the time (Brier score / calibration buckets). That's a cleaner skill test than perps.
- **Fewer, longer bets.** Maybe ~30 a year instead of thousands of trades, so the minimum track record needs to be longer.
- **Fees bite harder.** Liquid charges 0.90% on buys *and* sells (0.81% with a referral), about 10x perps ([[Fees]]). Small edges don't survive.
- **Insider risk.** On some markets the best "traders" know the outcome early. Exclude markets where that's plausible; don't copy it.
- **Liquidity.** Many markets are thin, so copying moves the price.

## Data sources to check
- [ ] Liquid's prediction markets run on Hyperliquid **HIP-4**. Does the info API show *other users'* prediction positions and fills?
- [ ] **Polymarket**: bigger venue, public wallet data on Polygon. Check its data API and US eligibility.
- [ ] **Kalshi**: regulated, but doesn't publish who's betting, so it's only usable for prices, not copy signals.

## Before starting
- Perps version has passed (or clearly failed) its 2–3 month paper test
- Decide on the venue after the data-source checks above
