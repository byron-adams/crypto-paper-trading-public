#!/usr/bin/env python3
"""Forward PAPER-trading ledger. Places no orders anywhere; reads public prices only.

One command:  python3 paper_ledger.py
- Uses completed daily candles (UTC day) from the public Coinbase Exchange API.
- Signals use the last completed daily close; fills are booked at the next day's open
  (the first daily open after the signal), same as the backtest.
- Tracks 4 paper sleeves of $10,000 each (notional only):
    bh_btc        buy-and-hold BTC benchmark
    dca_btc       weekly DCA into BTC (Mondays)
    trend200_btc  BTC 200-day trend filter (in when close > 200d MA, else cash)
    cross2050_btc BTC 20/50-day MA crossover (in when MA20 > MA50, else cash)
- Safe to run more than once a day or after missed days: it catches up day by day
  and never records the same day twice.
- Costs: taker 0.90% + 0.05% spread per side (same as backtest).
Files: ledger/ledger.csv (every paper action), ledger/equity.csv (daily value per sleeve),
       ledger/state.json (sleeve holdings).
"""
import csv, json, os, sys, time, urllib.request, datetime as dt

HERE = os.path.dirname(os.path.abspath(__file__))
LEDGER_DIR = os.path.join(HERE, "ledger")
STATE = os.path.join(LEDGER_DIR, "state.json")
LEDGER = os.path.join(LEDGER_DIR, "ledger.csv")
EQUITY = os.path.join(LEDGER_DIR, "equity.csv")
TAKER, SLIP = 0.009, 0.0005
START = 10000.0
SLEEVES = ["bh_btc", "dca_btc", "trend200_btc", "cross2050_btc"]
LEDGER_COLS = ["recorded_at_pt", "day_utc", "sleeve", "action", "signal_detail", "fill_price",
               "usd_amount", "fee_usd", "btc_units", "cash_after", "btc_after", "equity_at_close"]

def fetch_daily(product="BTC-USD", days=400):
    end = dt.datetime.now(dt.timezone.utc)
    start = end - dt.timedelta(days=days)
    rows, t = {}, start
    while t < end:
        t2 = min(t + dt.timedelta(days=299), end)
        url = (f"https://api.exchange.coinbase.com/products/{product}/candles?granularity=86400"
               f"&start={t.isoformat()}&end={t2.isoformat()}")
        req = urllib.request.Request(url, headers={"User-Agent": "paper-ledger"})
        last = None
        for i in range(4):
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    for c in json.load(r):
                        rows[int(c[0])] = c
                last = None
                break
            except Exception as e:
                last = e; time.sleep(1 + i)
        if last: raise RuntimeError(f"price source failed: {last}")
        t = t2; time.sleep(0.15)
    today0 = end.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    # keep only completed days
    days_ = sorted(k for k in rows if k < today0)
    return [dict(day=dt.datetime.fromtimestamp(k, dt.timezone.utc).date(), open=float(rows[k][3]),
                 close=float(rows[k][4])) for k in days_]

def sma(vals, n, i):
    if i + 1 < n: return None
    return sum(vals[i - n + 1:i + 1]) / n

def load_state():
    if os.path.exists(STATE):
        return json.load(open(STATE))
    return None

def new_state():
    return dict(last_day=None, sleeves={s: dict(cash=START, btc=0.0, fees=0.0, trades=0, sells=0,
                                                pending=None, target=None) for s in SLEEVES},
                dca_weeks_done=0, dca_weeks_total=52)

def buy(sl, usd, px):
    usd = min(usd, sl["cash"])
    if usd < 1: return 0.0, 0.0
    fee = usd * TAKER / (1 + TAKER)
    units = (usd - fee) / (px * (1 + SLIP))
    sl["cash"] -= usd; sl["btc"] += units; sl["fees"] += fee; sl["trades"] += 1
    return usd, fee

def sell_all(sl, px):
    if sl["btc"] <= 0: return 0.0, 0.0
    gross = sl["btc"] * px * (1 - SLIP); fee = gross * TAKER
    units = sl["btc"]
    sl["cash"] += gross - fee; sl["btc"] = 0.0; sl["fees"] += fee; sl["trades"] += 1; sl["sells"] += 1
    return units, fee

def append(path, cols, row):
    new = not os.path.exists(path)
    with open(path, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        if new: w.writeheader()
        w.writerow(row)

def main():
    os.makedirs(LEDGER_DIR, exist_ok=True)
    try:
        bars = fetch_daily()
    except Exception as e:
        print(f"ERROR: could not read public price data ({e}). Nothing recorded; this is NOT 'no change'.")
        sys.exit(2)
    if len(bars) < 210:
        print("ERROR: not enough daily history to compute the 200-day average. Nothing recorded.")
        sys.exit(2)
    closes = [b["close"] for b in bars]
    dates = [b["day"] for b in bars]
    st = load_state()
    now_pt = dt.datetime.now().strftime("%Y-%m-%d %H:%M PT")
    first_run = st is None
    if first_run:
        st = new_state()
        start_i = len(bars) - 1  # decisions start from the latest completed close
    else:
        last = dt.date.fromisoformat(st["last_day"])
        start_i = next((i for i, d in enumerate(dates) if d > last), len(bars))
    if not first_run and start_i >= len(bars):
        d = dates[-1]
        print(f"Already recorded through {d} (last completed daily close). No new day yet.")
        report(st, bars, len(bars) - 1)
        return
    for i in range(start_i, len(bars)):
        day = dates[i]
        for name in SLEEVES:
            sl = st["sleeves"][name]
            # 1) execute anything decided at the previous close, at today's open
            if sl["pending"] is not None:
                act = sl["pending"]; sl["pending"] = None
                if act == "BUY_ALL":
                    usd, fee = buy(sl, sl["cash"], bars[i]["open"])
                    log(now_pt, day, name, "PAPER BUY", sl.get("pending_detail", ""), bars[i]["open"], usd, fee, sl["btc"], sl, closes[i])
                elif act == "SELL_ALL":
                    units, fee = sell_all(sl, bars[i]["open"])
                    log(now_pt, day, name, "PAPER SELL", sl.get("pending_detail", ""), bars[i]["open"], units * bars[i]["open"], fee, units, sl, closes[i])
                elif act.startswith("DCA:"):
                    usd, fee = buy(sl, float(act.split(":")[1]), bars[i]["open"])
                    log(now_pt, day, name, "PAPER DCA BUY", "weekly Monday buy", bars[i]["open"], usd, fee, sl["btc"], sl, closes[i])
            # 2) decide at today's close for execution at the next open
            if name == "bh_btc":
                if first_run and i == start_i:
                    sl["pending"] = "BUY_ALL"; sl["pending_detail"] = "benchmark entry"
                    if i == len(bars) - 1:
                        log(now_pt, day, name, "PLAN: buy all BTC at next daily open", "benchmark", None, None, None, None, sl, closes[i])
            elif name == "dca_btc":
                nxt = day + dt.timedelta(days=1)
                if nxt.weekday() == 0 and st["dca_weeks_done"] < st["dca_weeks_total"]:
                    amt = START / st["dca_weeks_total"]
                    if st["dca_weeks_done"] == st["dca_weeks_total"] - 1: amt = sl["cash"]
                    sl["pending"] = f"DCA:{amt}"; st["dca_weeks_done"] += 1
                    log(now_pt, day, name, "PLAN: weekly DCA buy at next daily open", f"week {st['dca_weeks_done']} of {st['dca_weeks_total']}", None, amt, None, None, sl, closes[i])
            else:
                if name == "trend200_btc":
                    ma = sma(closes, 200, i); want = 1 if (ma is not None and closes[i] > ma) else 0
                    detail = f"close {closes[i]:.2f} vs 200d MA {ma:.2f}" if ma else "MA not ready"
                else:
                    f_, s_ = sma(closes, 20, i), sma(closes, 50, i)
                    want = 1 if (s_ is not None and f_ > s_) else 0
                    detail = f"MA20 {f_:.2f} vs MA50 {s_:.2f}" if s_ else "MA not ready"
                have = 1 if sl["btc"] > 0 else 0
                if sl["target"] is None: sl["target"] = have
                if want != have:
                    sl["pending"] = "BUY_ALL" if want else "SELL_ALL"; sl["pending_detail"] = detail
                    log(now_pt, day, name, f"PLAN: {'buy BTC' if want else 'sell BTC to cash'} at next daily open", detail, None, None, None, None, sl, closes[i])
                sl["target"] = want
            eq = sl["cash"] + sl["btc"] * closes[i]
            append(EQUITY, ["day_utc", "sleeve", "close", "cash", "btc_units", "equity", "fees_paid", "trades", "sells_tax_events"],
                   dict(day_utc=day, sleeve=name, close=round(closes[i], 2), cash=round(sl["cash"], 2),
                        btc_units=round(sl["btc"], 8), equity=round(eq, 2), fees_paid=round(sl["fees"], 2),
                        trades=sl["trades"], sells_tax_events=sl["sells"]))
        st["last_day"] = str(day)
    json.dump(st, open(STATE, "w"), indent=1)
    report(st, bars, len(bars) - 1)

def log(now_pt, day, sleeve, action, detail, px, usd, fee, units, sl, close):
    append(LEDGER, LEDGER_COLS, dict(recorded_at_pt=now_pt, day_utc=day, sleeve=sleeve, action=action,
        signal_detail=detail, fill_price=None if px is None else round(px, 2),
        usd_amount=None if usd is None else round(usd, 2), fee_usd=None if fee is None else round(fee, 2),
        btc_units=None if units is None else round(units, 8), cash_after=round(sl["cash"], 2),
        btc_after=round(sl["btc"], 8), equity_at_close=round(sl["cash"] + sl["btc"] * close, 2)))

def report(st, bars, i):
    closes = [b["close"] for b in bars]
    ma200 = sma(closes, 200, i); ma20 = sma(closes, 20, i); ma50 = sma(closes, 50, i)
    print(f"Paper ledger as of daily close {dates_str(bars[i]['day'])}. BTC close {closes[i]:,.2f}. PAPER ONLY, no orders placed.")
    print(f"  200d MA {ma200:,.2f} -> trend200 signal: {'IN (hold BTC)' if closes[i] > ma200 else 'OUT (hold cash)'}")
    print(f"  MA20 {ma20:,.2f} vs MA50 {ma50:,.2f} -> cross signal: {'IN (hold BTC)' if ma20 > ma50 else 'OUT (hold cash)'}")
    for name in SLEEVES:
        sl = st["sleeves"][name]
        eq = sl["cash"] + sl["btc"] * closes[i]
        pend = f", pending next open: {sl['pending']}" if sl["pending"] else ""
        print(f"  {name:14s} equity {eq:10,.2f}  ({eq / START - 1:+.1%})  cash {sl['cash']:9,.2f}  BTC {sl['btc']:.6f}  fees {sl['fees']:.2f}  sells {sl['sells']}{pend}")

def dates_str(d): return d.isoformat()

if __name__ == "__main__":
    main()
