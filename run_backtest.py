#!/usr/bin/env python3
"""Run the paper backtest: parameter pick on in-sample, check out-of-sample. Paper only."""
import json, itertools
import numpy as np, pandas as pd
from backtest import *

close, openp = daily()
idx = close.index

def loc(d): return idx.get_loc(pd.Timestamp(d, tz="UTC"))

def sim_weights(sig, mode, start, end, fee, book=None):
    s_i, e_i = loc(start), loc(end)
    fresh = book is None
    book = book if book is not None else Book()
    f0, t0, s0 = book.fees, book.trades, book.sells
    start_eq = START_CASH if fresh else book.equity(close.iloc[s_i - 1].to_dict())
    me = month_ends(idx)
    pending = None
    if fresh:
        book.rebalance(sig.iloc[s_i - 1], openp.iloc[s_i].to_dict(), fee)
    elif mode != "once":
        # position decided at the close before the window; apply at first open if it differs
        pass
    last_tgt = sig.iloc[s_i - 1]
    curve = []
    for i in range(s_i, e_i + 1):
        if pending is not None:
            book.rebalance(pending, openp.iloc[i].to_dict(), fee); pending = None
        curve.append(book.equity(close.iloc[i].to_dict()))
        if i < e_i and mode != "once":
            tgt = sig.iloc[i]
            if mode == "monthly":
                if idx[i] in me: pending = tgt
            elif tgt != last_tgt:
                pending = tgt
            last_tgt = tgt
    curve = [start_eq] + curve
    return dict(ret=curve[-1] / start_eq - 1, maxdd=max_dd(curve), trades=book.trades - t0,
                fees=book.fees - f0, sells=book.sells - s0, book=book, curve=curve)

def sim_dca(start, end, weekly, asset="BTC-USD", dip=None, boost=2.0, lookback=30, fee=TAKER,
            state=None, final=False):
    s_i, e_i = loc(start), loc(end)
    if state is None:
        book, units_bh = Book(), None
        start_eq = START_CASH
    else:
        book = state["book"]
        start_eq = book.equity(close.iloc[s_i - 1].to_dict())
    hi = close[asset].rolling(lookback).max()
    f0, t0 = book.fees, book.trades
    curve = [start_eq]
    for i in range(s_i, e_i + 1):
        t = idx[i]
        if t.weekday() == 0 and book.cash > 0.5:
            amt = weekly
            if dip is not None and close[asset].iloc[i - 1] <= hi.iloc[i - 1] * (1 - dip):
                amt = weekly * boost
            book.buy_amount(asset, amt, {asset: openp[asset].iloc[i]}, fee)
        if final and i == e_i and book.cash > 0.5:
            book.buy_amount(asset, book.cash, {asset: close[asset].iloc[i]}, fee)
        curve.append(book.equity(close.iloc[i].to_dict()))
    return dict(ret=curve[-1] / start_eq - 1, maxdd=max_dd(curve), trades=book.trades - t0,
                fees=book.fees - f0, sells=0, book=book, curve=curve)

# ------------------------------------------------------------ candidates
def candidates():
    c = {}
    for asset in ASSETS:
        c[f"Buy & hold {asset[:3]}"] = dict(kind="w", sig=sig_buy_hold(close, asset), fee=TAKER, base=True)
    c["Buy & hold equal BTC/ETH/SOL"] = dict(kind="w", sig=sig_buy_hold_equal(close), fee=TAKER, base=True)
    for asset in ["BTC-USD"]:
        c[f"Weekly DCA {asset[:3]}"] = dict(kind="dca", asset=asset, dip=None, fee=TAKER, base=True)
    # trend filter grid
    for asset in ASSETS:
        for n in [50, 100, 150, 200]:
            for band in [0.0, 0.03]:
                c[f"Trend {asset[:3]} close>MA{n} (band {int(band*100)}%)"] = dict(
                    kind="w", sig=sig_trend(close, asset, n, band), fee=TAKER, family="trend", asset=asset)
    # crossover grid
    for asset in ASSETS:
        for fast, slow in [(10, 30), (20, 50), (20, 100), (50, 200)]:
            c[f"MA cross {asset[:3]} {fast}/{slow}"] = dict(
                kind="w", sig=sig_cross(close, asset, fast, slow), fee=TAKER, family="cross", asset=asset)
    # DCA dip boost grid (BTC)
    for dip in [0.10, 0.15, 0.20]:
        for boost in [2.0, 3.0]:
            c[f"Weekly DCA BTC + dip boost ({int(dip*100)}% off {30}d high, {int(boost)}x)"] = dict(
                kind="dca", asset="BTC-USD", dip=dip, boost=boost, fee=TAKER, family="dip")
    # monthly rebalance
    c["Monthly rebalance equal BTC/ETH/SOL"] = dict(kind="w", sig=sig_monthly(close, "equal"), fee=TAKER, family="monthly")
    for n in [100, 200]:
        c[f"Monthly rebalance trend (MA{n}) BTC/ETH/SOL/cash"] = dict(kind="w", sig=sig_monthly(close, "trend", n), fee=TAKER, family="monthly")
        c[f"Monthly momentum: best 90d coin if above MA{n}, else cash"] = dict(kind="w", sig=sig_monthly(close, "momentum", n), fee=TAKER, family="monthly")
    return c

def evaluate(cands, is_key, oos_key, full_start, full_end):
    IS, OOS = PERIODS[is_key], PERIODS[oos_key]
    nmon = mondays_between(close, full_start, full_end)
    rows = []
    for name, c in cands.items():
        if c["kind"] == "w":
            sig, mode = c["sig"]
            r_is = sim_weights(sig, mode, *IS, c["fee"])
            # OOS standalone (fresh start, signals from prior history)
            r_oos = sim_weights(sig, mode, *OOS, c["fee"])
            # OOS continued from IS end state
            r_cont = sim_weights(sig, mode, *OOS, c["fee"], book=r_is["book"])
            r_full = sim_weights(sig, mode, full_start, full_end, c["fee"])
        else:
            weekly = START_CASH / nmon
            r_is = sim_dca(*IS, weekly, c["asset"], c["dip"], c.get("boost", 2.0), fee=c["fee"])
            r_oos = sim_dca(*OOS, weekly, c["asset"], c["dip"], c.get("boost", 2.0), fee=c["fee"], final=True)
            # continued: carry cash + coins; IS run without final deploy
            r_is_nf = sim_dca(*IS, weekly, c["asset"], c["dip"], c.get("boost", 2.0), fee=c["fee"])
            r_cont = sim_dca(*OOS, weekly, c["asset"], c["dip"], c.get("boost", 2.0), fee=c["fee"],
                             state={"book": r_is_nf["book"]}, final=True)
            r_full = sim_dca(full_start, full_end, weekly, c["asset"], c["dip"], c.get("boost", 2.0), fee=c["fee"], final=True)
        rows.append(dict(strategy=name, family=c.get("family", "baseline"), base=c.get("base", False),
            is_ret=r_is["ret"], is_dd=r_is["maxdd"], is_trades=r_is["trades"], is_fees=r_is["fees"], is_sells=r_is["sells"],
            oos_ret=r_oos["ret"], oos_dd=r_oos["maxdd"], oos_trades=r_oos["trades"], oos_fees=r_oos["fees"], oos_sells=r_oos["sells"],
            cont_ret=r_cont["ret"], cont_dd=r_cont["maxdd"], cont_trades=r_cont["trades"], cont_fees=r_cont["fees"], cont_sells=r_cont["sells"],
            full_ret=r_full["ret"], full_dd=r_full["maxdd"], full_trades=r_full["trades"], full_fees=r_full["fees"], full_sells=r_full["sells"]))
    return pd.DataFrame(rows)

if __name__ == "__main__":
    cands = candidates()
    main = evaluate(cands, "IS_12m", "OOS_12m", "2025-12-15", "2026-12-14")
    prev = evaluate(cands, "IS_prev", "OOS_prev", "2024-12-15", "2025-12-14")
    main.to_csv("results_main_12m.csv", index=False)
    prev.to_csv("results_prev_12m.csv", index=False)
    pd.set_option("display.width", 250); pd.set_option("display.max_rows", 200); pd.set_option("display.max_colwidth", 60)
    cols = ["strategy", "is_ret", "oos_ret", "cont_ret", "full_ret", "is_dd", "oos_dd", "full_dd", "full_trades", "full_fees", "full_sells"]
    print("MAIN", PERIODS)
    print(main[cols].round(3).to_string())
    print("\nPREV")
    print(prev[cols].round(3).to_string())
