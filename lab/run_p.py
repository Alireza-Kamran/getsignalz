"""Round 4, family P: the owner's indicator levels as PATH forecasts (TRAIN).

Spec: HYPOTHESES.md (registered in commit 07d7a0a before this ran).
Every event starts at the bar its element is KNOWABLE. Price paths use real
candles; order blocks are located on Heikin Ashi, as the indicator draws them.
Each event gets 5 controls: same coin, same year, random bar, a level at the
same ATR distance on the same side. Effect = event rate - control rate, with
a 95% bootstrap CI over coin-months.
"""
import numpy as np
import pandas as pd
from lab import data
from lab.strats.common import heikin_ashi, atr
from lab.strats.kamran import order_blocks

SEED = 20261209
TRAIN = (pd.Timestamp("2021-01-01"), pd.Timestamp("2025-01-01"))
K_CTRL = 5


def _ctrl_bars(rng, years, year, valid_idx_by_year, k=K_CTRL):
    pool = valid_idx_by_year.get(year)
    return rng.choice(pool, size=k) if pool is not None and len(pool) else np.array([], int)


def _summarise(label, rows):
    """rows: list of (coin_month, event_hit, control_rate)."""
    if not rows:
        print(f"{label:34s} no events")
        return
    df = pd.DataFrame(rows, columns=["cm", "hit", "ctrl"]).dropna()
    df["d"] = df["hit"] - df["ctrl"]
    eff = df["d"].mean()
    groups = [g["d"].values for _, g in df.groupby("cm")]
    sums = np.array([g.sum() for g in groups])
    ns = np.array([len(g) for g in groups])
    rng = np.random.default_rng(SEED)
    boots = []
    for _ in range(2000):
        pick = rng.integers(0, len(groups), len(groups))
        boots.append(sums[pick].sum() / ns[pick].sum())
    lo, hi = np.percentile(boots, [2.5, 97.5])
    informative = (lo > 0 or hi < 0) and abs(eff) >= 0.03
    print(f"{label:34s} n {len(df):6d} | event {df['hit'].mean():6.1%} | control {df['ctrl'].mean():6.1%}"
          f" | effect {eff*100:+5.1f}pp  CI [{lo*100:+5.1f}, {hi*100:+5.1f}]"
          f" | {'INFORMATIVE' if informative else 'no'}")


def p1_fvg(frames, horizon=48):
    rng = np.random.default_rng(SEED)
    rows = []
    for coin, df in frames.items():
        h, l, c = df["high"].values, df["low"].values, df["close"].values
        a = atr(df["high"], df["low"], df["close"], 20).values
        n = len(df)
        fut_min = pd.Series(l).rolling(horizon).min().shift(-horizon).values
        fut_max = pd.Series(h).rolling(horizon).max().shift(-horizon).values
        idx = df.index
        ok = (idx >= TRAIN[0]) & (idx < TRAIN[1]) & ~np.isnan(a) & (a > 0) & ~np.isnan(fut_min)
        years = idx.year.values
        valid = {y: np.where(ok & (years == y))[0] for y in np.unique(years[ok])}
        for t in range(2, n):
            if not ok[t]:
                continue
            bull = l[t] > h[t - 2] and c[t - 1] > h[t - 2]
            bear = h[t] < l[t - 2] and c[t - 1] < l[t - 2]
            if not (bull or bear):
                continue
            if bull:
                lvl, d = l[t], (c[t] - l[t]) / a[t]
                hit = fut_min[t] <= lvl
                cb = _ctrl_bars(rng, None, years[t], valid)
                ctrl = np.mean([fut_min[j] <= c[j] - d * a[j] for j in cb]) if len(cb) else np.nan
            else:
                lvl, d = h[t], (h[t] - c[t]) / a[t]
                hit = fut_max[t] >= lvl
                cb = _ctrl_bars(rng, None, years[t], valid)
                ctrl = np.mean([fut_max[j] >= c[j] + d * a[j] for j in cb]) if len(cb) else np.nan
            rows.append((f"{coin}-{idx[t]:%Y-%m}", float(hit), ctrl))
    return rows


def _first_touch(l, h, start, level, below, limit):
    seg = l[start:start + limit] if below else h[start:start + limit]
    m = seg <= level if below else seg >= level
    return start + int(np.argmax(m)) if m.any() else None


def _race(l, h, j, level, step, bull, limit=240):
    """From bar j+1: does price go `step` in the block's direction before
    `step` against it? A bar touching both counts AGAINST (pessimistic)."""
    up, dn = level + step, level - step
    hi_seg, lo_seg = h[j + 1:j + 1 + limit], l[j + 1:j + 1 + limit]
    hit_up, hit_dn = hi_seg >= up, lo_seg <= dn
    if not (hit_up.any() or hit_dn.any()):
        return None
    iu = int(np.argmax(hit_up)) if hit_up.any() else 10**9
    idn = int(np.argmax(hit_dn)) if hit_dn.any() else 10**9
    if bull:
        return 1.0 if iu < idn else 0.0
    return 1.0 if idn < iu else 0.0


def p2_ob(frames, k_atr=1.0, wait=240):
    rng = np.random.default_rng(SEED)
    rows, skipped_inside = [], 0
    for coin, df in frames.items():
        ha = heikin_ashi(df)
        bull_ob, bear_ob = order_blocks(ha, df["volume"], 5)
        h, l, c = df["high"].values, df["low"].values, df["close"].values
        a = atr(df["high"], df["low"], df["close"], 20).values
        hl2 = ((ha["high"] + ha["low"]) / 2).values
        idx, n = df.index, len(df)
        ok = (idx >= TRAIN[0]) & (idx < TRAIN[1]) & ~np.isnan(a) & (a > 0)
        ok &= np.arange(n) < n - wait - 241
        years = idx.year.values
        valid = {y: np.where(ok & (years == y))[0] for y in np.unique(years[ok])}

        def outcome(t, lvl, bull):
            j = _first_touch(l, h, t + 1, lvl, below=bull, limit=wait)
            if j is None:
                return None
            return _race(l, h, j, lvl, k_atr * a[j], bull)

        for t in np.where(ok & (bull_ob.values | bear_ob.values))[0]:
            bull = bool(bull_ob.values[t])
            lvl = hl2[t - 5]                  # bull: zone top; bear: zone bottom
            if (bull and c[t] <= lvl) or (not bull and c[t] >= lvl):
                skipped_inside += 1           # price already in the zone at confirmation
                continue
            ev = outcome(t, lvl, bull)
            if ev is None:
                continue
            d = abs(c[t] - lvl) / a[t]
            res = []
            for j in _ctrl_bars(rng, None, years[t], valid):
                cl = c[j] - d * a[j] if bull else c[j] + d * a[j]
                r = outcome(j, cl, bull)
                if r is not None:
                    res.append(r)
            rows.append((f"{coin}-{idx[t]:%Y-%m}", ev, np.mean(res) if res else np.nan))
    return rows, skipped_inside


if __name__ == "__main__":
    f1h = data.load_all(tf="1h", end="2025-01-01")
    f4h = data.load_all(tf="4h", end="2025-01-01")
    print("── P1 FVG fill (does price come back to the gap?)")
    _summarise("P1 PRIMARY 1h, 48 bars", p1_fvg(f1h, 48))
    _summarise("  24 bars", p1_fvg(f1h, 24))
    _summarise("  96 bars", p1_fvg(f1h, 96))
    _summarise("  4h, 48 bars", p1_fvg(f4h, 48))
    print("── P2 order block reaction (does the block hold on first return?)")
    rows, sk = p2_ob(f1h, 1.0)
    _summarise("P2 PRIMARY 1h, race 1 ATR", rows)
    print(f"   (skipped: price already inside the zone at confirmation: {sk})")
    _summarise("  race 0.5 ATR", p2_ob(f1h, 0.5)[0])
    _summarise("  race 2 ATR", p2_ob(f1h, 2.0)[0])
    _summarise("  4h, race 1 ATR", p2_ob(f4h, 1.0)[0])
