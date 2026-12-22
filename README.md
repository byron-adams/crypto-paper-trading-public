# crypto-paper-trading

Paper-only crypto strategy research: a backtester and a forward paper-trading ledger. **No orders are placed anywhere.** The scripts only read public Coinbase Exchange price data.

- **Scheduling:** Run `paper_ledger.py` daily (e.g. via cron) to append forward paper-trading results.

## Contents

| File | What it does |
|---|---|
| `fetch_data.py` | Downloads public daily/hourly candles for BTC, ETH and SOL into `data/` |
| `backtest.py`, `run_backtest.py` | Backtests simple long-only strategies with fees and spread |
| `summary.py` | Summarizes backtest results |
| `paper_ledger.py` | Forward ledger with four $10,000 paper sleeves: buy-and-hold BTC, weekly DCA, 200-day trend filter, 20/50-day crossover |
| `RESULTS.md` | Backtest write-up |

## Setup

Python 3. `backtest.py`/`summary.py` use `numpy` and `pandas`; `paper_ledger.py` and `fetch_data.py` use the standard library.

## Usage

    python3 fetch_data.py
    python3 run_backtest.py
    python3 paper_ledger.py

`paper_ledger.py` writes `ledger/ledger.csv`, `ledger/equity.csv` and `ledger/state.json` next to itself. It is safe to run more than once a day; it catches up day by day.

## Environment variables

None. No exchange API keys are used.

## Data left out on purpose

Downloaded candle data, result CSVs and the live ledger files are not committed.

## Security

Never commit credentials, tokens, keys, `.env` files, or personal data. Secrets are read from environment variables or the platform's secret store (names only are listed here). Run a secret scan (for example `gitleaks dir .`) before every push.

## License

Licensed under the [MIT License](LICENSE).
