---
tags: [strategy, signal]
---
# Consensus Signal

- Act only when **several high-scoring traders** ([[Trader Scoring]]) take the same position.
- Or use top-trader net long/short bias as a sentiment indicator.
- Filter to my markets (stocks, indices, macro; HIP-3 dex prefixes like `xyz:SP500`).
- Every signal passes through [[Risk Rules]] before it becomes a paper trade.
