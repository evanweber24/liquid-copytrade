---
tags: [plan, build]
---
# Build Plan

| Step | What | Output | Note |
|---|---|---|---|
| 1. Data | Daily pull of top wallets, positions, fills and PnL history | Database of traders + trades | [[Data Pipeline]] |
| 2. Scoring | Rank wallets on consistency, drawdown, leverage, Sharpe-like metrics | Ranked "who to follow" list | [[Trader Scoring]] |
| 3. Signal | Consensus rules + risk filters | Trade signals | [[Consensus Signal]], [[Risk Rules]] |
| 4. Paper test | Simulate copying with realistic delay, fees and funding for 2–3 months | P&L vs buy-and-hold | [[Paper Trading]] |
| 5. Real (maybe) | Only if paper works: fixed $300–500 "tuition", 2–3x max, no refills | — | [[Risk Rules]] |

**Stack:** Python, pandas, SQLite, scheduled daily job (GitHub Actions), simple [[Dashboard]].

Back to [[Home]]
