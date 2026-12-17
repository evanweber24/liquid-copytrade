---
tags: [build, data]
---
# Data Pipeline

Daily GitHub Actions job (`daily-pull`, 13:00 UTC) in the private repo `evanweber24/liquid-copytrade`. Code: `src/lcr/collect.py`.

1. Download the whole Hyperliquid leaderboard (~50k wallets). Keep the **eligible pool**: account value ≥ $10k and 30-day volume ≥ $100k. Snapshot everyone in the pool.
2. **Track** the top 150 by all-time PnL, the top 150 by 30-day PnL, the top 150 by 30-day ROI, and all Liquid wallets (`data/liquid_wallets.csv`). A wallet stays tracked for 30 days after it drops out, which is the survivorship check. Cap: 600 wallets.
3. For each tracked wallet, pull `clearinghouseState` (crypto DEX and the `xyz` stocks DEX), `portfolio` (PnL curves), and new `userFillsByTime` fills since the last run.
4. A wallet with more than 2,000 fills in 30 days is flagged `high_frequency`, and its fills stop being pulled (it's probably a bot, and uncopyable after fees).
5. Write to SQLite ([[Database]]), stored as `hl.sqlite.gz` on the repo's `data` release.

Next: [[Trader Scoring]] and [[Consensus Signal]] read from it, then [[Dashboard]].

Fills are collected daily from day one because the API only keeps the 10,000 most recent per wallet.
