---
tags: [research, liquid]
---
# Leaderboard and Profiles

- Ranks by **PnL, Volume or Trade Streak** over 24H, 7D, 30D or All Time. **Liquid users only**, not all of Hyperliquid. The 30-day #10 had about $11k PnL.
- Profiles: account value over time, PnL, volume, win rate, best trade, open and closed positions.
- Via the Co-Invest connector (`leaderboard_data`, `leaderboard_rank`), each row includes **wallet address**, display name, PnL, volume, streak, long/short %, biggest position, and a `positions_hidden` flag. Capped at **50 traders per board**.
- My own trades and stats would be public too.
- **Feed:** live trades (Global / Following / Asset). **Copy Trade** prefills the order form; **Copy Close** (iOS) closes your copy when they exit.

Wallet addresses mean [[Data Access]] can use the Hyperliquid API per wallet, no scraping.
