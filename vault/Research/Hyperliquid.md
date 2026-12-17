---
tags: [research, hyperliquid]
---
# Hyperliquid

The on-chain perps exchange underneath [[What Liquid Is|Liquid]].

- Public info API, free, no key: `POST https://api.hyperliquid.xyz/info`. Details in [[Data Access]].
- Whole-exchange leaderboard file (~48k rows) lets me score **all** of Hyperliquid, not just Liquid users.
- Stocks, indices and commodities are **HIP-3 builder-deployed markets** with a dex prefix (e.g. `xyz:SP500`), so filtering by market is easy from fills.
- Front ends like Liquid use **builder codes**; builder fills are published daily per builder.
- Caveat: third-party guides say Hyperliquid's own site blocks US users, while Liquid accepts them. A regulatory risk to watch ([[Eligibility and KYC]]).
