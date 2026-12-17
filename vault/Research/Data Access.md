---
tags: [research, data]
---
# Data Access

## Liquid side (find wallets)
- No documented REST API. ToS bans scraping and "automated means", so **don't scrape app.liquid.trade**.
- Legit route: Co-Invest MCP `leaderboard_data` / `leaderboard_rank` (top 50 per board/window). All combos give a seed list of a few hundred Liquid wallets.

## Hyperliquid side (free, no key)
`POST https://api.hyperliquid.xyz/info`
- `clearinghouseState`: positions, leverage, margin, account value.
- `userFillsByTime`: fills with `closedPnl`, `fee`, `dir`, `startPosition`, `builderFee`. 2,000 per call; **only the 10,000 most recent fills** are retrievable. Page by `startTime`.
- `portfolio`: account value and PnL history by window (drawdown, Sharpe-like).
- `userFunding`: funding paid or received.
- Whole leaderboard: `GET https://stats-data.hyperliquid.xyz/Mainnet/leaderboard` (undocumented, ~40 MB, ~48k rows).
- Builder fills: `stats-data.hyperliquid.xyz/Mainnet/builder_fills/{builder}/{YYYYMMDD}.csv.lz4`. Needs Liquid's builder address ([[Open Questions]]).

## Hosting
The cloud workspace blocks api.hyperliquid.xyz, so the daily pull runs on GitHub Actions or the laptop. See [[Data Pipeline]].
