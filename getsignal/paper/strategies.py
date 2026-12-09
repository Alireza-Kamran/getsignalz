"""Target weights for the paper books, computed BY THE LAB'S OWN CODE.

Not a port: the live targets come from lab.strats.flow on lab.data, i.e. the
exact functions and data path the research ran. rank_weights is evaluated
over the whole history and its LAST row taken, so the live book is the
research book by construction (same weekday, same ranking, same tie-breaks).

Never computes returns. The cache holds 2025-2026 (validation and the
unopened holdout); this module only reads the latest row of weights, so it
does not look at how anything performed there.
"""
import pandas as pd

from lab import data, metrics
from lab.strats import flow

ORIGIN = pd.Timestamp("2020-01-01")   # a Wednesday: rank_weights steps 7 rows from here
DAY = pd.Timedelta(days=1)

SPECS = {
    "G": {"family": "G", "name": "cross-sectional taker flow",
          "registered": "lab/HYPOTHESES.md round 3; train result commit be9bbbe",
          "params": {"window_days": 7, "frac": "0.2", "gross": "1.0", "min_coins": 10,
                     "rebalance": "weekly, decided at the close of each Wednesday daily bar (UTC)"},
          "data": "Binance USDT-M 1h klines, taker_buy_volume"},
    "H": {"family": "H", "name": "fade the crowd (global long/short account ratio)",
          "registered": "lab/HYPOTHESES.md round 3; train result commit be9bbbe",
          "params": {"z_window_days": 90, "lag_days": 1, "frac": "0.2", "gross": "1.0",
                     "min_coins": 10,
                     "rebalance": "weekly, decided at the close of each Wednesday daily bar (UTC)"},
          "data": "Binance USDT-M daily metrics, count_long_short_ratio"},
}


class StaleData(Exception):
    """Inputs for the decision bar are not complete yet: wait, do not guess."""


def is_decision_bar(day):
    return (pd.Timestamp(day) - ORIGIN).days % 7 == 0


def latest_decision_bar(now):
    """The most recent Wednesday bar that has CLOSED by `now` (UTC)."""
    d = pd.Timestamp(now).normalize() - DAY      # yesterday's bar is the newest closed one
    while not is_decision_bar(d):
        d -= DAY
    return d


def refresh():
    """Bring the cache up to date (idempotent). Prints its own progress."""
    data.fetch(verbose=True)
    data.rebuild(verbose=False)
    metrics.fetch()


def _frames(bar):
    bar = pd.Timestamp(bar)
    if not is_decision_bar(bar):
        raise ValueError(f"{bar.date()} is not a decision bar")
    end = bar + DAY
    h1 = data.load_all(tf="1h", end=end)
    want = bar + pd.Timedelta(hours=23)
    stale = sorted(c for c, d in h1.items() if d.index[-1] != want)
    if stale:
        raise StaleData(f"last 1h bar is not {want} for {stale}")
    fr = data.load_all(tf="1d", end=end)
    closes = pd.DataFrame({c: d["close"] for c, d in fr.items()})
    if closes.index[0] != ORIGIN:
        raise RuntimeError(f"history starts {closes.index[0]}, not {ORIGIN}: weekday alignment would shift")
    if closes.index[-1] != bar:
        raise StaleData(f"last daily bar {closes.index[-1].date()} != {bar.date()}")
    return fr, closes


def targets(book, bar):
    """-> (weights {coin: float != 0}, scores {coin: float}) at `bar`."""
    fr, closes = _frames(bar)
    if book == "G":
        score = flow.taker_imbalance(fr, 7).reindex(closes.index)
    elif book == "H":
        acct = metrics.panel("ls_acct", coins=list(fr)).reindex(closes.index)
        # zscore lags one day: row `bar` uses the day before. That day's dump
        # must be published, for every coin that has positioning at all.
        prev = acct.iloc[-2]
        covered = acct.iloc[-40:].notna().any()
        missing = sorted(c for c in acct.columns if covered[c] and pd.isna(prev[c]))
        if missing:
            raise StaleData(f"positioning for {(bar - DAY).date()} not published for {missing}")
        score = -flow.zscore(acct, 90)
    else:
        raise ValueError(book)
    w = flow.rank_weights(score)
    last_w, last_s = w.iloc[-1], score.iloc[-1]
    if last_w.abs().sum() == 0:
        raise StaleData(f"{book}: fewer than min_coins scores on {bar.date()}")
    weights = {c: float(v) for c, v in last_w.items() if v != 0}
    scores = {c: float(v) for c, v in last_s.dropna().items()}
    return weights, scores
