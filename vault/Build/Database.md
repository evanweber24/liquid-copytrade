---
tags: [build, data]
---
# Database

SQLite (`hl.sqlite`), downloaded from the repo's **Releases → data**. Built by [[Data Pipeline]].

| Table | One row per |
|---|---|
| `runs` | daily run (counts, errors) |
| `wallets` | tracked wallet: `is_liquid`, `liquid_name`, `high_frequency`, fill cursor |
| `leaderboard_snapshots` | date × wallet × period (day/week/month/allTime): account value, pnl, roi, vlm |
| `account_snapshots` | run × wallet × DEX: account value, notional, margin used |
| `position_snapshots` | run × wallet × DEX × coin: `szi` (+long/−short), entry, leverage, liq price, uPnL |
| `fills` | trade: time, coin, side, px, sz, dir, closed_pnl, fee |
| `portfolio_history` | wallet × period × (account_value or pnl) × timestamp |

Still to add: `scores` (from [[Trader Scoring]]) and funding (`userFunding`).
