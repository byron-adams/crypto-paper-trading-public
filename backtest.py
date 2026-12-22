#!/usr/bin/env python3
"""Paper-only backtester for simple long-only spot crypto strategies.

No orders are placed anywhere. Uses daily candles saved by fetch_data.py.
Signal is computed on a daily close; the trade fills at the NEXT day's open.
Costs: taker fee 0.90% (market orders) or maker 0.50% (limit orders), plus a
spread/slippage allowance of 0.05% per side (5 bps).
Usage: python3 backtest.py   -> writes results_daily.csv, results_6h.csv, equity curves
"""
import os, itertools, json
import numpy as np, pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = ["BTC-USD", "ETH-USD", "SOL-USD"]
TAKER, MAKER, SLIP = 0.009, 0.005, 0.0005
START_CASH = 10000.0

# Periods (daily closes, UTC dates)
PERIODS = {
    # main test: last 12 months, first 8 = in-sample, last 4 = out-of-sample
    "IS_12m":  ("2025-12-15", "2026-08-14"),
    "OOS_12m": ("2026-08-15", "2026-12-14"),
    # robustness: the 12 months before, split 8/4 the same way
    "IS_prev":  ("2024-12-15", "2025-08-14"),
    "OOS_prev": ("2025-08-15", "2025-12-14"),
}

def load(tf="1d"):
    out = {}
    for a in ASSETS:
        d = pd.read_csv(os.path.join(HERE, "data", f"{a}_{tf}.csv"), parse_dates=["time_utc"]).set_index("time_utc")
        out[a] = d
    return out

def daily():
    d = load("1d")
    close = pd.DataFrame({a: d[a].close for a in ASSETS})
    openp = pd.DataFrame({a: d[a].open for a in ASSETS})
    # drop today's partial candle
    close = close[close.index < pd.Timestamp("2026-12-15", tz="UTC")]
    openp = openp.loc[close.index]
    return close, openp

# ---------------------------------------------------------------- simulator
class Book:
    """Multi-asset spot book. Weights are fractions of current equity."""
    def __init__(self, cash=START_CASH):
        self.cash = cash
        self.units = {a: 0.0 for a in ASSETS}
        self.fees = 0.0; self.trades = 0; self.sells = 0

    def equity(self, px):
        return self.cash + sum(self.units[a] * px[a] for a in ASSETS)

    def rebalance(self, target, px, fee):
        """target: dict asset->weight. Sells first, then buys."""
        eq = self.equity(px)
        orders = []
        for a in ASSETS:
            cur = self.units[a] * px[a]
            tgt = target.get(a, 0.0) * eq
            orders.append((tgt - cur, a))
        for diff, a in sorted(orders):  # sells (negative) first
            if abs(diff) < 0.005 * eq or abs(diff) < 1.0:
                continue  # ignore tiny drifts
            if diff < 0:
                proceeds_gross = -diff
                units = min(self.units[a], proceeds_gross / px[a])
                gross = units * px[a] * (1 - SLIP)
                f = gross * fee
                self.units[a] -= units; self.cash += gross - f
                self.sells += 1
            else:
                spend = min(diff, self.cash)
                if spend <= 0: continue
                f = spend * fee / (1 + fee)
                self.units[a] += (spend - f) / (px[a] * (1 + SLIP))
                self.cash -= spend
            self.fees += f; self.trades += 1

    def buy_amount(self, a, usd, px, fee):
        spend = min(usd, self.cash)
        if spend < 1.0: return
        f = spend * fee / (1 + fee)
        self.units[a] += (spend - f) / (px[a] * (1 + SLIP))
        self.cash -= spend; self.fees += f; self.trades += 1

def max_dd(eq):
    eq = np.asarray(eq); peak = np.maximum.accumulate(eq)
    return float((eq / peak - 1).min())

# ---------------------------------------------------------------- strategies
# Each strategy returns, for each decision day, target weights (dict) -> executed next open.
# Contribution strategies (DCA) are simulated separately.

def sig_buy_hold(close, asset="BTC-USD"):
    return pd.Series([{asset: 1.0}] * len(close), index=close.index), "once"

def sig_buy_hold_equal(close):
    return pd.Series([{a: 1/3 for a in ASSETS}] * len(close), index=close.index), "once"

def sig_trend(close, asset="BTC-USD", n=200, band=0.0):
    ma = close[asset].rolling(n).mean()
    pos, out = 0, []
    for c, m in zip(close[asset], ma):
        if np.isnan(m): out.append({}); continue
        if pos == 0 and c > m * (1 + band): pos = 1
        elif pos == 1 and c < m * (1 - band): pos = 0
        out.append({asset: float(pos)})
    return pd.Series(out, index=close.index), "change"

def sig_cross(close, asset="BTC-USD", fast=20, slow=50):
    f = close[asset].rolling(fast).mean(); s = close[asset].rolling(slow).mean()
    out = []
    for x, y in zip(f, s):
        out.append({} if np.isnan(y) else {asset: 1.0 if x > y else 0.0})
    return pd.Series(out, index=close.index), "change"

def month_ends(index):
    s = pd.Series(index, index=index)
    return set(s.groupby([index.year, index.month]).max())

def sig_monthly(close, mode="equal", n=200):
    """Monthly rebalance between BTC/ETH/SOL and cash.
    equal: 1/3 each. trend: 1/3 to each coin above its n-day MA, rest cash.
    momentum: all-in the coin with best 90-day return if that return > 0 and it is above its n-day MA, else cash."""
    me = month_ends(close.index)
    mas = {a: close[a].rolling(n).mean() for a in ASSETS}
    mom = {a: close[a].pct_change(90) for a in ASSETS}
    out, last = [], None
    for t in close.index:
        if t in me or last is None:
            if mode == "equal":
                w = {a: 1/3 for a in ASSETS}
            elif mode == "trend":
                w = {a: (1/3 if close.at[t, a] > mas[a].at[t] else 0.0) for a in ASSETS}
            elif mode == "momentum":
                best = max(ASSETS, key=lambda a: mom[a].at[t] if not np.isnan(mom[a].at[t]) else -9)
                ok = (not np.isnan(mom[best].at[t])) and mom[best].at[t] > 0 and close.at[t, best] > mas[best].at[t]
                w = {best: 1.0} if ok else {}
            last = w
        out.append(dict(last) if last is not None else {})
    s = pd.Series(out, index=close.index)
    return s, ("monthly" if mode != "equal" else "monthly")

def run_weights(close, openp, sig, mode, start, end, fee, init=None, liquidate=False):
    """Simulate from `start` to `end` (inclusive daily closes). init: book carried in (for OOS continuation)."""
    idx = close.index
    s_i = idx.get_loc(pd.Timestamp(start, tz="UTC")); e_i = idx.get_loc(pd.Timestamp(end, tz="UTC"))
    book = init if init is not None else Book()
    me = month_ends(idx)
    eq_curve, pending = [], None
    base_fees, base_trades, base_sells = book.fees, book.trades, book.sells
    # initial entry at the open of the first day, based on the signal at the prior close
    if init is None:
        tgt = sig.iloc[s_i - 1]
        book.rebalance(tgt, openp.iloc[s_i].to_dict(), fee)
        last_tgt = tgt
    else:
        last_tgt = sig.iloc[s_i - 1]
    for i in range(s_i, e_i + 1):
        if pending is not None:
            book.rebalance(pending, openp.iloc[i].to_dict(), fee); pending = None
        eq_curve.append(book.equity(close.iloc[i].to_dict()))
        t = idx[i]
        if i < e_i:
            tgt = sig.iloc[i]
            if mode == "once":
                pass
            elif mode == "monthly":
                if t in me: pending = tgt
            else:
                if tgt != last_tgt: pending = tgt
            last_tgt = tgt
    return {"ret": eq_curve[-1] / (START_CASH if init is None else eq_curve_start(init, openp, close, s_i)) - 1,
            "maxdd": max_dd(eq_curve), "trades": book.trades - base_trades, "fees": book.fees - base_fees,
            "sells": book.sells - base_sells, "book": book, "curve": eq_curve, "end_equity": eq_curve[-1]}

def eq_curve_start(book, openp, close, s_i):
    return book.equity(openp.iloc[s_i].to_dict())

def run_dca(close, openp, start, end, asset="BTC-USD", dip=None, boost=2.0, lookback=30, fee=TAKER,
            state=None, total_days=None):
    """Weekly DCA on Mondays (fill at Monday open). dip: if set, buy `boost`x the weekly amount when
    the prior close is at least `dip` below its `lookback`-day high, funded from the same budget.
    Weekly amount = budget / number of Mondays in the full 12-month window (so boosted buys fit)."""
    idx = close.index
    s_i = idx.get_loc(pd.Timestamp(start, tz="UTC")); e_i = idx.get_loc(pd.Timestamp(end, tz="UTC"))
    if state is None:
        book = Book(); contributed = START_CASH; book.cash = START_CASH
        hi = close[asset].rolling(lookback).max()
    else:
        book, contributed = state["book"], state["contributed"]
    hi = close[asset].rolling(lookback).max()
    weekly = state["weekly"] if state else START_CASH / total_days
    eq_curve, invested_curve = [], []
    f0, t0, s0 = book.fees, book.trades, book.sells
    for i in range(s_i, e_i + 1):
        t = idx[i]
        if t.weekday() == 0 and book.cash > 0:
            amt = weekly
            if dip is not None:
                prev = i - 1
                if close[asset].iloc[prev] <= hi.iloc[prev] * (1 - dip): amt = weekly * boost
            # last Monday(s): spend what's left if budget would otherwise be stranded
            book.buy_amount(asset, amt, openp[asset].iloc[i], fee)
        eq_curve.append(book.equity(close.iloc[i].to_dict()))
    # at the very end of a full window, invest leftover cash (budget fully deployed) -- handled by caller window
    return {"curve": eq_curve, "book": book, "contributed": contributed, "fees": book.fees - f0,
            "trades": book.trades - t0, "sells": book.sells - s0, "weekly": weekly,
            "end_equity": eq_curve[-1]}

def mondays_between(close, a, b):
    idx = close.index
    m = idx[(idx >= pd.Timestamp(a, tz="UTC")) & (idx <= pd.Timestamp(b, tz="UTC"))]
    return int((m.weekday == 0).sum())
