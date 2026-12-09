"""
Round 3 cross-sectional families: G (taker flow), H (fade the crowd),
I (follow the large accounts).

All three share one construction -- rank coins on a score, long one tail and
short the other, dollar neutral -- so they share one function. Only the score
and its sign differ, which keeps them comparable with each other and with B.
"""
import numpy as np
import pandas as pd


def rank_weights(score, frac=0.2, rebalance=7, min_coins=10, gross=1.0):
    """Long the top `frac` of `score`, short the bottom, on rebalance days.

    `score` is days x coins and must ALREADY be lag-safe: row t may only use
    information available at the close of day t.
    """
    w = pd.DataFrame(np.nan, index=score.index, columns=score.columns)
    for i in range(0, len(score), rebalance):
        row = score.iloc[i].dropna()
        w.iloc[i] = 0.0
        if len(row) < min_coins:
            continue
        k = max(1, int(round(frac * len(row))))
        order = row.sort_values()
        w.iloc[i, w.columns.get_indexer(order.index[-k:])] = gross / 2 / k
        w.iloc[i, w.columns.get_indexer(order.index[:k])] = -gross / 2 / k
    return w.ffill().fillna(0.0)


def taker_imbalance(frames_1d, window=7):
    """G: net taker buying as a share of volume over `window` days.

    Built from the daily bars themselves, which are complete at their close,
    so row t is usable at the close of day t with no extra lag.
    """
    net = pd.DataFrame({c: 2 * d["taker_buy_volume"] - d["volume"] for c, d in frames_1d.items()})
    vol = pd.DataFrame({c: d["volume"] for c, d in frames_1d.items()})
    return net.rolling(window).sum() / vol.rolling(window).sum()


def zscore(panel, window=90):
    """Each coin against its OWN trailing history, then lagged one day: the
    positioning dump for day D is only complete at D+1 00:00, so the value
    acted on at the close of day t is the one describing day t-1."""
    mu = panel.rolling(window, min_periods=window // 2).mean()
    sd = panel.rolling(window, min_periods=window // 2).std()
    return ((panel - mu) / sd.replace(0, np.nan)).shift(1)
