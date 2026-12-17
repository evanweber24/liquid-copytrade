---
tags: [research, fees]
---
# Fees

| Market | Fee |
|---|---|
| Perps (Hyperliquid) | 0.095% taker / 0.065% maker at tier 0, includes Liquid's 5 bps |
| Perps on Lighter | 0.08% taker + up to 0.01% Lighter fee; **1% liquidation fee** |
| Spot | 0.070% taker / 0.040% maker |
| Prediction markets | 0.90% per buy and sell |
| Options | ~1.8% of premium on a market buy |

- Charged on **full position value**, on open and on close. At 3x on $500 ($1,500 notional), a round trip is about **$2.85**, roughly **0.57% of margin** per trade before funding.
- HIP-3 stock/commodity perps have their own fee schedule, plus the same 5 bps.
- Referral code cuts 5 bps to 4.5 bps. Funding is paid between traders, not to Liquid.
- Withdrawals: $1 (Arbitrum).

**Implication:** ~0.19% of notional per round trip makes fast-trading wallets bad to copy. Favor slower, longer-hold traders in [[Trader Scoring]]. Model fees in [[Paper Trading]].
