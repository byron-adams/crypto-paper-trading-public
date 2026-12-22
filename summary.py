#!/usr/bin/env python3
"""Build the summary tables: textbook defaults + in-sample picks, IS / OOS, maker sensitivity. Paper only."""
import pandas as pd, numpy as np
import run_backtest as rb
from backtest import *

close, openp = rb.close, rb.openp

DEFAULTS = {
    "Buy & hold BTC": dict(kind="w", sig=sig_buy_hold(close, "BTC-USD"), fee=TAKER),
    "Weekly DCA BTC": dict(kind="dca", asset="BTC-USD", dip=None, fee=TAKER),
    "Trend BTC 200d MA": dict(kind="w", sig=sig_trend(close, "BTC-USD", 200, 0.0), fee=TAKER),
    "MA cross BTC 20/50": dict(kind="w", sig=sig_cross(close, "BTC-USD", 20, 50), fee=TAKER),
    "Weekly DCA BTC + dip boost (10% off 30d high, 2x)": dict(kind="dca", asset="BTC-USD", dip=0.10, boost=2.0, fee=TAKER),
    "Monthly rebalance trend MA200 (BTC/ETH/SOL/cash)": dict(kind="w", sig=sig_monthly(close, "trend", 200), fee=TAKER),
    "Monthly rebalance equal BTC/ETH/SOL": dict(kind="w", sig=sig_monthly(close, "equal"), fee=TAKER),
}

def run_period_set(cands, is_key, oos_key, fs, fe):
    return rb.evaluate(cands, is_key, oos_key, fs, fe)

def pick(df, fam):
    g = df[(df.family == fam)].copy()
    # tie-break: higher IS return, then smaller IS drawdown magnitude, then fewer trades
    g = g.sort_values(["is_ret", "is_dd", "is_trades"], ascending=[False, False, True])
    return g.iloc[0]

def main():
    out = {}
    for label, (isk, ook, fs, fe) in {
        "main": ("IS_12m", "OOS_12m", "2025-12-15", "2026-12-14"),
        "prev": ("IS_prev", "OOS_prev", "2024-12-15", "2025-12-14")}.items():
        dflt = run_period_set(DEFAULTS, isk, ook, fs, fe)
        grid = pd.read_csv(f"results_{'main_12m' if label=='main' else 'prev_12m'}.csv")
        picks = {fam: pick(grid, fam) for fam in ["trend", "cross", "dip", "monthly"]}
        # maker sensitivity for defaults (limit orders)
        mk = {k: dict(v, fee=MAKER) for k, v in DEFAULTS.items()}
        dflt_mk = run_period_set(mk, isk, ook, fs, fe)
        out[label] = (dflt, picks, dflt_mk)
        dflt.to_csv(f"summary_defaults_{label}.csv", index=False)
        dflt_mk.to_csv(f"summary_defaults_maker_{label}.csv", index=False)
        pd.DataFrame(picks).T.to_csv(f"summary_ispicks_{label}.csv")
    pd.set_option("display.width", 250); pd.set_option("display.max_colwidth", 60)
    cols = ["strategy", "is_ret", "is_dd", "is_trades", "cont_ret", "cont_dd", "cont_trades", "full_ret", "full_dd", "full_trades", "full_fees", "full_sells"]
    for label in out:
        dflt, picks, dflt_mk = out[label]
        print(f"\n######## {label}: textbook defaults (taker)")
        print(dflt[cols].round(3).to_string(index=False))
        print(f"\n######## {label}: textbook defaults (maker 0.50%)")
        print(dflt_mk[["strategy", "is_ret", "cont_ret", "full_ret", "full_fees"]].round(3).to_string(index=False))
        print(f"\n######## {label}: in-sample picks per family")
        print(pd.DataFrame(picks).T[cols].round(3).to_string(index=False))

if __name__ == "__main__":
    main()
