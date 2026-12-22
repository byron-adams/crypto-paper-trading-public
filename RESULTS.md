# Paper-only test of simple BTC/ETH/SOL spot strategies
Backtest results summary. No orders, previews, transfers or setting changes were made. Only public Coinbase Exchange price data was used, and no account data was read.

## Setup
- **Data:** daily candles for BTC-USD, ETH-USD and SOL-USD from Jun 1, 2024 to Dec 14, 2026, from the public Coinbase Exchange API (`fetch_data.py`). Coinbase has no 4-hour candles, so 4-hour candles were built from 1-hour candles and saved in `data/`. The strategies tested use daily closes only.
- **Costs:** 0.90% taker fee (Coinbase Intro tier) plus 0.05% spread/slippage per side. A maker-fee (0.50%) version is also shown. Returns are marked to market at the end, with no final sell.
- **Execution:** a signal is read at the daily close and filled at the next day's open. Long-only spot, no leverage, no memecoins. Each test starts with a notional $10,000.
- **Periods:**
  - Main test, the last 12 months: in-sample (IS) Dec 15, 2025 to Aug 14, 2026, and out-of-sample (OOS) Aug 15 to Dec 14, 2026.
  - Robustness check, the 12 months before: IS Dec 15, 2024 to Aug 14, 2025, and OOS Aug 15 to Dec 14, 2025.
  - OOS returns continue each strategy from its position at the end of IS.
- **Market backdrop:** BTC fell from about $88.2k (Dec 14, 2025) to about $45.7k (Dec 14, 2026). It was below its 200-day average for almost all of the main IS window, and it fell about 27% during the OOS window.
- **Selection:** textbook defaults were fixed in advance. Separately, the best IS parameter in each strategy family was picked from a small grid (`results_main_12m.csv`, `results_prev_12m.csv`). When IS results tied, the smaller IS drawdown won, then fewer trades.

## Main test: last 12 months (textbook defaults, taker fees)
| Strategy | IS return | OOS return | 12-mo return | Max drawdown (12 mo) | Trades (12 mo) | Fees (12 mo, $) | Tax events (sells) |
|---|---|---|---|---|---|---|---|
| Buy & hold BTC (benchmark) | -29.3% | -27.4% | -48.7% | -55.6% | 1 | 89 | 0 |
| Weekly DCA BTC (benchmark) | -9.0%* | -30.4% | -36.7% | -47.4% | 53 | 89 | 0 |
| BTC 200-day trend filter | 0.0% (in cash) | +1.0% | +1.0% | -18.4% | 2 | 181 | 1 |
| BTC 20/50 MA crossover | -28.2% | +27.8% | -8.3% | -32.2% | 10 | 745 | 5 |
| Weekly DCA + dip boost (10% off 30d high, 2x) | -10.9%* | -29.0% | -36.8% | -50.3% | 41 | 89 | 0 |
| Monthly rebalance, trend MA200, BTC/ETH/SOL/cash | 0.0% (in cash) | -30.1% | -30.1% | -38.8% | 11 | 160 | 5 |
| Monthly rebalance, equal BTC/ETH/SOL | -36.8% | -26.4% | -53.4% | -58.8% | 31 | 117 | 13 |

\* DCA's IS figure looks better mostly because most of the money was still uninvested cash while prices fell. By the end of the 12 months all of it is invested.

**In-sample picks (main test):**
- Trend: BTC 200-day, the same as the default. OOS +1.0%.
- Crossover: BTC 50/200, picked because it sat in cash. OOS **-43.2%**, worse than buy-and-hold.
- Dip boost: 20% off, 2x. OOS -31.5%.
- Monthly: trend MA200. OOS -30.1%.

## Robustness check: the prior 12 months (Dec 2024 to Dec 2025)
| Strategy | IS return | OOS return | 12-mo return | Max drawdown (12 mo) | Trades | Fees ($) | Tax events |
|---|---|---|---|---|---|---|---|
| Buy & hold BTC | +15.7% | -25.5% | -13.9% | -32.1% | 1 | 89 | 0 |
| Weekly DCA BTC | +13.1% | -23.4% | -13.4% | -29.5% | 52 | 89 | 0 |
| BTC 200-day trend filter | -21.5% | -20.3% | **-37.5%** | -37.9% | 18 | 1,127 | 9 |
| BTC 20/50 MA crossover | +2.9% | -9.2% | -6.6% | -19.4% | 10 | 840 | 5 |
| Weekly DCA + dip boost | +18.6% | -25.2% | -11.3% | -32.1% | 43 | 89 | 0 |
| Monthly rebalance, trend MA200 | -8.3% | -30.0% | -35.8% | -47.4% | 26 | 312 | 16 |
| Monthly rebalance, equal | +8.6% | -30.1% | -24.0% | -49.1% | 34 | 152 | 15 |

**In-sample picks (prior year):** ETH 100-day trend (+59.3% IS, then -24.8% OOS), ETH 10/30 crossover (+71.0% IS, then -29.2% OOS), dip boost 10%/3x (+24.2% IS, then -25.5% OOS), and monthly momentum MA100 (+36.0% IS, then -16.3% OOS). Buy-and-hold BTC lost 25.5% in that OOS window. The IS winners did about the same as buy-and-hold or worse.

**Maker fees (0.50%) instead of taker:** results improve by only about 0.2 to 4 points. For example, in the main 12 months the 20/50 crossover goes from -8.3% to -4.5%, and the 200-day filter from +1.0% to +1.9%. Fees are not what decides the outcome.

## Honest verdict
- **In the last 12 months, a bear market, the BTC 200-day trend filter and the 20/50 crossover beat buy-and-hold after fees, both in and out of sample.** They did it mostly by sitting in cash while BTC fell. They preserved capital; they did not earn anything meaningful (+1.0% and -8.3%).
- **The result does not hold across periods.** In the prior 12 months the 200-day filter lost 37.5% against 13.9% for buy-and-hold, because of repeated false signals around the average (whipsaws), with 9 sells and about $1,127 in fees. Picking parameters on IS data did not reliably help OOS.
- **No strategy reliably "earns its keep" versus simply buying and holding.** At best, the trend rules reduced losses and drawdowns in a falling market, and they can lag or lose in choppy markets.
- **Weekly DCA** lost less than lump-sum buying in the falling year, but that is mostly because the money went in gradually. It is a reasonable, low-effort way to build a position, not an edge.
- **Christian guardrail:** these are slow, rules-based, long-only investing approaches, not gambling. The memecoin bot idea from the X posts remains "avoid".
- **Suggestion:** keep this paper-only. Run the forward ledger for at least 3 to 6 months before drawing any conclusion. Nothing here is a recommendation to trade real money, and any real trade would need the operator explicit yes.

## Forward paper ledger
- **Command:** `cd . && python3 paper_ledger.py`. It needs no AI and places no orders.
- **Sleeves:** four paper sleeves of $10,000 each: buy-and-hold BTC, weekly DCA BTC, BTC 200-day trend filter, and BTC 20/50 crossover.
- **Files:** `ledger/ledger.csv` records every paper action. `ledger/equity.csv` records daily values, fees and sells. `ledger/state.json` holds the sleeve state.
- **How it runs:** it uses completed UTC daily closes. It catches up day by day if runs are missed, never records a day twice, and exits with an error if price data can't be read, rather than reporting "no change".
- **Tests:** replayed Aug to Nov 2026. Entries and exits matched the backtest signal dates: the 200-day filter entered Aug 19 and exited Nov 12, and the crossover exited Oct 28. Monday DCA buys and a repeat run on the same day behaved correctly. With the price source unreachable, it printed an error and recorded nothing.
- **Started** from the Dec 14, 2026 close. The 200-day filter is OUT (BTC 45.7k vs 200-day MA 69.6k), and the 20/50 crossover is OUT (MA20 52.3k vs MA50 63.6k). Buy-and-hold is set to buy at the next daily open.
- **Schedule it would need (not created):** once a day after the UTC daily close, for example **4:30 PM PT** (00:30 UTC). It should run silently and report only on a signal change or in a weekly summary. No routine was created.
