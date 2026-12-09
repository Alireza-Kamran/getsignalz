"""Family G (cross-sectional taker flow) on TRAIN. See HYPOTHESES.md."""
import pandas as pd
from lab import data, engine, validate as v
from lab.strats import flow

END = "2025-01-01"
fr = data.load_all(tf="1d", end=END)
closes = pd.DataFrame({c: d["close"] for c, d in fr.items()})
fund = pd.DataFrame({c: data.load_funding(c).resample("1D").sum() for c in fr}).reindex(closes.index).fillna(0.0)
a, b = v.PERIODS["train"]


def run(label, window=7, **kw):
    w = flow.rank_weights(flow.taker_imbalance(fr, window).reindex(closes.index), **kw)
    out = []
    for cm in (1, 2):
        r = engine.weights_backtest(closes, w, funding=fund, cost_mult=cm)
        out.append(r[(r.index >= a) & (r.index < b)])
    s, s2 = v.returns_summary(out[0], 365), v.returns_summary(out[1], 365)
    yr = " ".join("%d:%+.0f%%" % (y, 100 * ((1 + g).prod() - 1)) for y, g in out[0].groupby(out[0].index.year))
    print("%-22s ann %+6.1f%% vol %5.1f%% sharpe %+5.2f t %+5.2f maxDD %6.1f%% mo+ %3.0f%% worstMo %+6.1f%% | x2cost sharpe %+5.2f | %s" % (
        label, s["ann_ret"], s["ann_vol"], s["sharpe"], s["t"], s["max_dd"], s["pos_months"], s["worst_month"], s2["sharpe"], yr))


run("G PRIMARY 7d top20%")
run("window 3d", window=3)
run("window 14d", window=14)
run("top/bottom third", frac=1 / 3)
run("daily rebalance", rebalance=1)
