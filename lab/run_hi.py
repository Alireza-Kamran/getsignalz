"""Families H (fade the crowd) and I (follow the large accounts) on TRAIN.

Specs: HYPOTHESES.md, registered before this file was run. Positioning data
starts 2021-12, so train here is 2022-01-01 .. 2024-12-31 (three years).
Every positioning value is lagged one full day (flow.zscore does the shift;
the raw-ratio neighbour shifts explicitly).
"""
import pandas as pd
from lab import data, engine, validate as v
from lab.strats import flow

END = "2025-01-01"
A, B = pd.Timestamp("2022-01-01"), pd.Timestamp(END)
fr = data.load_all(tf="1d", end=END)
closes = pd.DataFrame({c: d["close"] for c, d in fr.items()})
fund = pd.DataFrame({c: data.load_funding(c).resample("1D").sum() for c in fr}).reindex(closes.index).fillna(0.0)
# local pickles written by data.rebuild() from parsed CSV, never downloaded
# (see the note at data._pkl); never point this at a pickle from elsewhere
met = {c: pd.read_pickle(data._pkl(c, "metrics")) for c in fr}


def panel(col):
    return pd.DataFrame({c: m[col] for c, m in met.items()}).reindex(closes.index)


def run(label, score, **kw):
    w = flow.rank_weights(score, **kw)
    out = []
    for cm in (1, 2):
        r = engine.weights_backtest(closes, w, funding=fund, cost_mult=cm)
        out.append(r[(r.index >= A) & (r.index < B)])
    s, s2 = v.returns_summary(out[0], 365), v.returns_summary(out[1], 365)
    yr = " ".join("%d:%+.0f%%" % (y, 100 * ((1 + g).prod() - 1)) for y, g in out[0].groupby(out[0].index.year))
    print("%-30s ann %+6.1f%% vol %5.1f%% sharpe %+5.2f t %+5.2f maxDD %6.1f%% mo+ %3.0f%% worstMo %+6.1f%% | x2cost sharpe %+5.2f | %s" % (
        label, s["ann_ret"], s["ann_vol"], s["sharpe"], s["t"], s["max_dd"], s["pos_months"], s["worst_month"], s2["sharpe"], yr))


acct = panel("ls_acct")
top_pos = panel("ls_top_pos")
top_acct = panel("ls_top_acct")

print("── H: fade the crowd (short the most crowded long vs its own norm)")
run("H PRIMARY z90 fifths weekly", -flow.zscore(acct, 90))
run("  z window 30", -flow.zscore(acct, 30))
run("  z window 180", -flow.zscore(acct, 180))
run("  raw ratio (lagged 1d)", -acct.shift(1))
run("  thirds", -flow.zscore(acct, 90), frac=1 / 3)

print("── I: follow the large accounts (long the highest top-trader position z)")
run("I PRIMARY z90 fifths weekly", flow.zscore(top_pos, 90))
run("  z window 30", flow.zscore(top_pos, 30))
run("  z window 180", flow.zscore(top_pos, 180))
run("  top-trader ACCOUNT ratio", flow.zscore(top_acct, 90))
