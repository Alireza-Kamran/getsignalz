"""Family J (open interest confirms a breakout) on TRAIN 2022-2024.

Spec: HYPOTHESES.md. Family A's primary (1d, 40-day breakout, 3 ATR stop,
3 ATR chandelier), taken only when open interest IN COINS rose over the last
7 days. OI for day D is complete at D+1 00:00, so a signal decided at the
close of bar t uses OI of day t-1 vs t-1-k: lagged one full day.

Judged against A itself on the same window and against the COMPLEMENT
(breakouts on falling OI). If the complement does as well, OI is not why.
"""
import pandas as pd
from lab import data, engine, validate as v
from lab.strats import trend

END = "2025-01-01"
A0, B0 = pd.Timestamp("2022-01-01"), pd.Timestamp(END)
frames = data.load_all(tf="1d", end=END)
fund = {c: data.load_funding(c) for c in frames}
mkt = engine.Market(frames, fund).add("atr", trend.prepare(frames))
# local pickles written by data.rebuild() from parsed CSV (see data._pkl)
oi = pd.DataFrame({c: pd.read_pickle(data._pkl(c, "metrics"))["oi"] for c in frames})
ex = {"chandelier": {"mult": 3.0}}

base = trend.signals(frames, lookback=40, stop_atr=3.0)
base = base[(base["ts"] >= A0) & (base["ts"] < B0)].reset_index(drop=True)


def oi_rose(sig, days=7, min_rise=0.0):
    """Boolean per signal; NaN OI (coin not covered yet) counts as False and is
    reported, so a filter never silently becomes 'no data'."""
    lag = oi.shift(1)
    chg = lag / oi.shift(1 + days) - 1.0
    vals = [chg.at[t, c] if (t in chg.index and c in chg.columns) else float("nan")
            for t, c in zip(sig["ts"], sig["coin"])]
    s = pd.Series(vals, index=sig.index)
    return s > min_rise, s.isna()


def run(label, sig):
    tr = engine.simulate(mkt, sig, ex, max_open=8, max_per_dir=6, fill="pess")
    v.show(label, tr)
    return tr


print(v.HEAD)
print("-- control: A primary, same window")
run("A primary 2022-24", base)
up, missing = oi_rose(base, 7)
print(f"   signals {len(base)} | OI rose {int(up.sum())} | fell {int((~up & ~missing).sum())} | no OI {int(missing.sum())}")
print("-- J")
tr = run("J PRIMARY OI up 7d", base[up])
v.by_year(tr, " ")
run("  complement: OI fell 7d", base[~up & ~missing])
print("-- neighbourhood")
for d in (3, 14):
    u, _ = oi_rose(base, d)
    run(f"  OI up {d}d", base[u])
u, _ = oi_rose(base, 7, 0.05)
run("  OI up >5% over 7d", base[u])
