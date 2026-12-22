#!/usr/bin/env python3
"""Download public Coinbase Exchange candles (no auth, read-only) to data/*.csv.
Usage: python3 fetch_data.py"""
import csv, json, time, urllib.request, datetime as dt, os
PRODUCTS = ["BTC-USD", "ETH-USD", "SOL-USD"]
START = dt.datetime(2024, 6, 1, tzinfo=dt.timezone.utc)  # long history so the 200-day MA is warm
HERE = os.path.dirname(os.path.abspath(__file__))

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "paper-backtest"})
    for i in range(5):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except Exception as e:
            time.sleep(1 + i)
    raise RuntimeError("failed " + url)

def fetch(product, gran):
    step = gran * 300
    t = int(START.timestamp()); end = int(time.time())
    rows = {}
    while t < end:
        s = dt.datetime.fromtimestamp(t, dt.timezone.utc).isoformat()
        e = dt.datetime.fromtimestamp(min(t + step, end), dt.timezone.utc).isoformat()
        for c in get(f"https://api.exchange.coinbase.com/products/{product}/candles?granularity={gran}&start={s}&end={e}"):
            rows[int(c[0])] = c
        t += step
        time.sleep(0.15)
    return [rows[k] for k in sorted(rows)]

def resample_4h(path):
    """Coinbase has no 4h candles; build them from 1h (UTC buckets 00,04,08,12,16,20)."""
    import pandas as pd
    df = pd.read_csv(path, parse_dates=["time_utc"]).set_index("time_utc")
    g = df.resample("4h", label="left", closed="left")
    out = pd.DataFrame({"low": g.low.min(), "high": g.high.max(), "open": g.open.first(), "close": g.close.last(), "volume": g.volume.sum(), "n": g.close.count()}).dropna()
    out = out[out.n > 0].drop(columns="n")
    out.index = out.index.strftime("%Y-%m-%dT%H:%M:%SZ")
    out.to_csv(path.replace("_1h", "_4h"), index_label="time_utc")

if __name__ == "__main__":
    for p in PRODUCTS:
        for gran, name in [(86400, "1d"), (3600, "1h")]:
            rows = fetch(p, gran)
            path = os.path.join(HERE, "data", f"{p}_{name}.csv")
            with open(path, "w", newline="") as f:
                w = csv.writer(f); w.writerow(["time_utc", "low", "high", "open", "close", "volume"])
                for c in rows:
                    w.writerow([dt.datetime.fromtimestamp(c[0], dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")] + c[1:])
            if name == "1h":
                resample_4h(path)
            print(p, name, len(rows), "candles", dt.datetime.fromtimestamp(rows[0][0], dt.timezone.utc).date(), "->", dt.datetime.fromtimestamp(rows[-1][0], dt.timezone.utc))
