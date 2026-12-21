#!/usr/bin/env python3
"""FlowScan data builder: pulls end-of-day prices and options chains, computes
GEX, levels, a flow proxy and IV z-score, and writes data.json for index.html.

  python fetch_data.py          # real data (needs: pip install yfinance)
  python fetch_data.py --demo   # synthetic data, to test your setup offline
"""
import datetime as dt
import json
import math
import random
import sys
import time

ETFS = "SPY QQQ DIA IWM GLD SLV USO SOXL SOXS".split()
SECS = "XLK XLF XLE XLV XLY XLP XLI XLU".split()
STOCKS = ("AAPL MSFT NVDA AMZN GOOGL META TSLA AMD AVGO NFLX CRM ORCL COST JPM BAC XOM "
          "CVX LLY UNH V MA DIS UBER PLTR COIN SHOP SNOW INTC BA").split()
SYMBOLS = ETFS + SECS + STOCKS
RISK_FREE = 0.04  # used by the Black-Scholes gamma calculation
OUT = "data.json"


def num(x):
    try:
        x = float(x)
        return 0.0 if math.isnan(x) or math.isinf(x) else x
    except (TypeError, ValueError):
        return 0.0


def third_friday(y, m):
    d = dt.date(y, m, 1)
    return d + dt.timedelta(days=(4 - d.weekday()) % 7 + 14)


def pick_expiry(exps, asof):
    """First monthly expiry (third Friday, or the Thursday before a holiday) after asof."""
    ds = sorted(dt.date.fromisoformat(e) for e in exps)
    for e in ds:
        tf = third_friday(e.year, e.month)
        if e > asof and e in (tf, tf - dt.timedelta(days=1)):
            return e.isoformat()
    for e in ds:
        if e >= asof + dt.timedelta(days=14):
            return e.isoformat()
    return None


def bs_gamma(S, K, T, iv, r):
    if S <= 0 or K <= 0 or T <= 0 or iv <= 0:
        return 0.0
    d1 = (math.log(S / K) + (r + 0.5 * iv * iv) * T) / (iv * math.sqrt(T))
    return math.exp(-0.5 * d1 * d1) / math.sqrt(2 * math.pi) / (S * iv * math.sqrt(T))


def compute_symbol(sym, S, prev, asof, expiry, rows):
    """rows: dicts with type, strike, oi, vol, iv, mark. GEX is in $M per 1% move."""
    T = max((dt.date.fromisoformat(expiry) - dt.date.fromisoformat(asof)).days, 1) / 365.0
    by, net, flow = {}, 0.0, 0.0
    for o in rows:
        k, call = o["strike"], o["type"] == "call"
        iv = o["iv"] if o["iv"] >= 0.02 else 0.0  # ignore junk IVs on dead strikes
        g = bs_gamma(S, k, T, iv, RISK_FREE) * o["oi"] * 100 * S * S * 0.01 / 1e6 if iv else 0.0
        v = o["vol"] * o["mark"] * 100 / 1e6
        b = by.setdefault(k, {"g": 0.0, "c": 0.0, "p": 0.0, "civ": 0.0, "piv": 0.0})
        b["g"] += g if call else -g
        if call:
            b["c"] += g
            b["civ"] = iv
        else:
            b["p"] += g
            b["piv"] = iv
        net += g if call else -g
        flow += v if call else -v
    ks = sorted(by)
    if not ks:
        return None
    i0 = min(range(len(ks)), key=lambda i: abs(ks[i] - S))
    lo = max(0, min(i0 - 6, len(ks) - 13))
    up, dn = [k for k in ks if k > S], [k for k in ks if k < S]
    ivs = [x for x in (by[ks[i0]]["civ"], by[ks[i0]]["piv"]) if x > 0]
    chg = (S / prev - 1) * 100 if prev else 0.0
    return {
        "s": sym, "p": round(S, 2), "chg": round(chg, 3),
        "trend": round(max(-1.0, min(1.0, chg / 2)), 3),
        "flow": round(flow, 3), "gex": round(net, 2),
        "res": max(up, key=lambda k: by[k]["c"]) if up else S,
        "sup": max(dn, key=lambda k: by[k]["p"]) if dn else S,
        "aiv": round(sum(ivs) / len(ivs), 4) if ivs else 0.0,
        "strikes": [{"k": k, "g": round(by[k]["g"], 3)} for k in ks[lo:lo + 13]],
        "exp": expiry,
    }


def finalize(items):
    """Adds IV z-score (vs the other symbols) and the momentum score."""
    L = [d for d in items if d["aiv"] > 0]
    n = len(L) or 1
    m = sum(d["aiv"] for d in L) / n
    sd = math.sqrt(sum((d["aiv"] - m) ** 2 for d in L) / n) or 1.0
    mf = max([abs(d["flow"]) for d in items] + [1e-9])
    for d in items:
        d["iv"] = round((d["aiv"] - m) / sd, 3) if d["aiv"] > 0 else 0.0
        sc = 50 + d["trend"] * 18 + d["flow"] / mf * 15 + d["chg"] * 3 + (4 if d["gex"] > 0 else -4) - abs(d["iv"]) * 2
        d["score"] = int(max(1, min(99, round(sc))))
    return items


def demo_all():
    random.seed(11)
    asof = dt.date.today().isoformat()
    ex = (dt.date.today() + dt.timedelta(days=28)).isoformat()
    out = []
    for sym in SYMBOLS:
        S = random.uniform(30, 700)
        step = 10 if S > 300 else 5 if S > 100 else 2.5
        atm = round(S / step) * step
        rows = []
        for i in range(-25, 26):
            k = atm + i * step
            if k <= 0:
                continue
            w = math.exp(-i * i / 90)
            for typ in ("call", "put"):
                rows.append({"type": typ, "strike": k, "oi": random.randint(50, 20000) * w,
                             "vol": random.randint(0, 4000) * w, "iv": random.uniform(0.2, 0.6),
                             "mark": max(0.05, random.uniform(0.2, 8) * w)})
        d = compute_symbol(sym, S, S * random.uniform(0.96, 1.04), asof, ex, rows)
        if d:
            out.append(d)
    return out, asof


def fetch_all():
    import yfinance as yf  # imported here so --demo and tests need no install
    out, asof_max = [], ""
    for sym in SYMBOLS:
        try:
            t = yf.Ticker(sym)
            h = t.history(period="7d")
            if len(h) < 2:
                raise ValueError("no price history")
            S, prev = float(h["Close"].iloc[-1]), float(h["Close"].iloc[-2])
            asof = h.index[-1].date().isoformat()
            ex = pick_expiry(list(t.options), dt.date.fromisoformat(asof))
            if not ex:
                raise ValueError("no suitable expiry")
            ch = t.option_chain(ex)
            rows = []
            for df, typ in ((ch.calls, "call"), (ch.puts, "put")):
                for r in df.itertuples():
                    bid, ask = num(r.bid), num(r.ask)
                    rows.append({"type": typ, "strike": float(r.strike), "oi": num(r.openInterest),
                                 "vol": num(r.volume), "iv": num(r.impliedVolatility),
                                 "mark": (bid + ask) / 2 if bid > 0 and ask > 0 else num(r.lastPrice)})
            d = compute_symbol(sym, S, prev, asof, ex, rows)
            if d:
                out.append(d)
                asof_max = max(asof_max, asof)
                print(f"ok   {sym:5s} exp {ex}")
        except Exception as e:  # keep going: one bad symbol should not stop the run
            print(f"skip {sym:5s} {type(e).__name__}: {e}", file=sys.stderr)
        time.sleep(0.6)
    return out, asof_max


def main():
    items, asof = demo_all() if "--demo" in sys.argv else fetch_all()
    if not items:
        sys.exit("No symbols loaded; leaving the existing data.json untouched.")
    payload = {"generated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
               "asof": asof, "demo": "--demo" in sys.argv, "symbols": finalize(items)}
    with open(OUT, "w") as f:
        json.dump(payload, f, separators=(",", ":"))
    print(f"wrote {OUT}: {len(items)} of {len(SYMBOLS)} symbols")


if __name__ == "__main__":
    main()
