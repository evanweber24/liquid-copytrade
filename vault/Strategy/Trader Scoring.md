---
tags: [strategy, scoring]
---
# Trader Scoring

Score on **consistency, not P&L**.

- Profitable across 7d, 30d and all-time windows
- Low max drawdown (from `portfolio` history, [[Data Access]])
- Reasonable leverage: skip anyone running 40–50x
- Many trades and a long track record
- Sharpe-like return/volatility
- Favor slower, longer-hold traders, since fees punish fast ones ([[Fees]])

**Universe:** score all of Hyperliquid first (trimmed to active accounts), tag Liquid wallets as a labeled subset, filter by market later. See [[Decision Log]].

Output: a ranked "who to follow" list feeding [[Consensus Signal]].
