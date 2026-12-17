# liquid-copytrade

A research project: score on-chain traders on [Liquid](https://liquid.trade) / Hyperliquid on **consistency** (not just PnL), then paper-test a copy strategy with my own risk limits (max 2–3x leverage, stops, daily loss limit).

This is research, not a trading bot. Nothing here places trades.

Project notes live in [`vault/`](vault/) (an Obsidian vault; open the folder in Obsidian).

## How the data works

Liquid is a front end for the Hyperliquid protocol (per Liquid's Terms of Service). Every trader is a public wallet, so all data comes from Hyperliquid's free, keyless API. Liquid's terms forbid scraping the Liquid app, so we don't.

| Source | What we get |
|---|---|
| `stats-data.hyperliquid.xyz/Mainnet/leaderboard` | ~50k wallets with account value and PnL / ROI / volume for day, week, month and all time |
| `info` → `clearinghouseState` | open positions, size, entry, leverage, liquidation price (per DEX: `""` = crypto, `xyz` = stocks/indices/commodities) |
| `info` → `userFillsByTime` | every trade: coin, side, price, size, closed PnL, fee (only the latest 10,000 per wallet are ever available) |
| `info` → `portfolio` | account value and PnL curves (for drawdown and Sharpe-style scoring) |
| `data/liquid_wallets.csv` | wallets seen on Liquid's own leaderboard, tagged `is_liquid` |

## Step 1: the daily pull (`src/lcr/collect.py`)

1. Download the full leaderboard and keep the **eligible pool**: account value ≥ $10k and 30-day volume ≥ $100k. Save a snapshot of everyone in the pool.
2. Pick wallets to **track**: top 150 by all-time PnL ∪ top 150 by 30-day PnL ∪ top 150 by 30-day ROI ∪ Liquid wallets. Once tracked, a wallet stays tracked for 30 days even if it drops out (so we see what happens *after* a hot streak, which is the survivorship-bias check). Capped at 600.
3. For each tracked wallet: positions on each DEX, the PnL curve, and new fills since the last run. A new wallet gets 30 days of fills. If it has more than 2,000 fills in 30 days, it's flagged `high_frequency` (likely a bot or market maker, which is uncopyable after fees) and we stop pulling its fills.

Runs daily at 13:00 UTC on GitHub Actions (`.github/workflows/daily-pull.yml`). The SQLite database is stored as `hl.sqlite.gz` on the repo's **`data` release**, not in git. A dated copy is saved every Sunday.

### Get the data

From GitHub: **Releases → data → hl.sqlite.gz**, then unzip it. Or:

```bash
gh release download data -p hl.sqlite.gz && gunzip hl.sqlite.gz
```

Open it with [DB Browser for SQLite](https://sqlitebrowser.org/) or pandas:

```python
import sqlite3, pandas as pd
con = sqlite3.connect("hl.sqlite")
pd.read_sql("SELECT * FROM position_snapshots WHERE run_id = (SELECT MAX(run_id) FROM runs)", con)
```

### Tables

| Table | One row per |
|---|---|
| `runs` | daily run (counts, errors) |
| `wallets` | tracked wallet (+ `is_liquid`, `high_frequency`, fill cursor) |
| `leaderboard_snapshots` | date × wallet × period (day/week/month/allTime) |
| `account_snapshots` | run × wallet × DEX |
| `position_snapshots` | run × wallet × DEX × coin (`szi` > 0 long, < 0 short) |
| `fills` | trade (`address`, `tid` unique) |
| `portfolio_history` | wallet × period × (account_value or pnl) × timestamp |

## Analyze on your laptop (Windows)

The cloud job only **collects** data. Scoring and signals run locally in a Jupyter notebook.

One-time setup (PowerShell):

```powershell
winget install -e --id Python.Python.3.12
winget install -e --id GitHub.cli
winget install -e --id Git.Git
gh auth login                       # pick GitHub.com, HTTPS, log in with browser
cd $HOME\Downloads\Liquid
gh repo clone evanweber24/liquid-copytrade code
cd code
py -3.12 -m venv .venv
.venv\Scripts\pip install -e ".[analysis,dev]"
```

Every time:

```powershell
cd $HOME\Downloads\Liquid\code
git pull
.venv\Scripts\jupyter lab notebooks\01_trader_scoring.ipynb
```

Then **Run → Run All**. The first cell downloads the latest database (via `gh`) into `data/`.

Scoring lives in `src/lcr/scoring.py`. The thresholds are in `ScoreRules`, and you can override them in the notebook.

## Tests and a local data pull

```bash
pip install -e ".[dev,analysis]"
pytest -q
python -m lcr.collect --db data/hl.sqlite --limit-wallets 10   # quick smoke test
```

## Roadmap

1. **Data**
2. **Scoring** ← `notebooks/01_trader_scoring.ipynb`: profitable over 7d/30d/90d/all-time, 90-day Sharpe-like ratio, drawdown, current leverage, trade count, track record, bots excluded; plus a consensus view of what the top 25 hold (the Anthropic perp is excluded by rule)
3. **Signal** ← `lcr.scoring.consensus`: markets where 3+ of the top 25 (only those at ≤7x account leverage) hold a position and 70%+ agree
4. **Paper test** ← `lcr.paper`, run daily after the pull: enter only when 4+ holders and 75%+ agree; 3x on a $500 account split over at most 3 positions that don't move together (30-day correlation < 0.7); stop-loss at 5% of margin checked on hourly candles; exit when the consensus fades; fees, slippage and hourly funding included. The paper account lives in its own small file (`paper.sqlite.gz` on the `data` release). Besides the daily run, the `paper-watch` workflow re-reads the top 25's open positions every 15 minutes and trades on that fresh consensus (it re-enters a market no sooner than 24 hours after closing it, so a flickering consensus can't churn). Results in `vault/Data/Paper Trading.md` and notebook section 7. The notebook is generated by `scripts/make_notebook.py`.
5. **Real money (maybe)**: only if paper works; fixed $300–500, 2–3x max, no refills
