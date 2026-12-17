---
tags: [decisions]
---
# Decision Log

| Date | Decision | Why |
|---|---|---|
| 2026-12-16 | Paper trading first; max 2–3x leverage | [[Risk Rules]] |
| 2026-12-17 | Score all traders first, filter by market later | Bigger sample; market filter is easy via HIP-3 prefixes |
| 2026-12-17 | Use Co-Invest connector (read-only) + Hyperliquid info API; no scraping | Liquid ToS bans scraping ([[Data Access]]) |
| 2026-12-17 | Universe = whole Hyperliquid leaderboard trimmed to active accounts, Liquid wallets tagged | [[Trader Scoring]] |
| 2026-12-17 | Code in private repo `liquid-copytrade`; daily pull on GitHub Actions | Cloud workspace can't reach Hyperliquid API |
| 2026-12-17 | Set up this Obsidian vault | Keep notes linked; copy into repo later |
