"""
Positioning data for round 3: open interest and long/short ratios.

Source: Binance USDT-M daily "metrics" dumps (5-minute rows), available from
2021-12. Price and volume say what traded; these say who is still holding --
information none of the round-1 rules had.

Each day is reduced, on download, to one row per coin:

    oi          open interest in COINS at the day's last print. In coins, not
                dollars, so a change in it is positions opened or closed and
                not just the price moving.
    oi_value    the same in USD
    ls_acct     global long/short ACCOUNT ratio, day mean: how many accounts
                are net long per account net short -- the retail crowd
    ls_top_acct top-trader long/short account ratio, day mean
    ls_top_pos  top-trader long/short POSITION ratio, day mean
    taker_ratio taker buy/sell volume ratio, day mean

A row for day D is complete only at D+1 00:00 UTC. Callers must lag it by one
day before acting on it; `load()` returns it un-lagged and says so here.

The raw 5-minute archives are parsed in memory and not kept (44k files).
A day that 404s is stored as an all-NaN row so it is not requested again --
but only once it is older than RECENT_DAYS: Binance publishes a day's dump
some hours after it ends, so a 404 for yesterday usually means "not yet",
and caching it would turn a delay into a permanent hole (live use). A day
that fails for any OTHER reason is not stored, so a network error can never
be mistaken for "no data".
"""
import io
import os
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import requests

from lab import data

URL = "https://data.binance.vision/data/futures/um/daily/metrics/%s/%s-metrics-%s.zip"
FIRST = pd.Timestamp("2021-12-01")
RECENT_DAYS = 3         # a 404 this recent is "not published yet", not "no data"
HEAL_DAYS = 45          # all-NaN rows this recent are asked for again (they may
                        # have been cached by older code before publication)
COLS = ["oi", "oi_value", "ls_acct", "ls_top_acct", "ls_top_pos", "taker_ratio"]
RAW = {"sum_open_interest": "oi", "sum_open_interest_value": "oi_value",
       "count_long_short_ratio": "ls_acct",
       "count_toptrader_long_short_ratio": "ls_top_acct",
       "sum_toptrader_long_short_ratio": "ls_top_pos",
       "sum_taker_long_short_vol_ratio": "taker_ratio"}


def _path(coin):
    # Local derived cache written by this module only -- see data._pkl.
    return os.path.join(data.CACHE, "%s_metrics.pkl" % coin)


def _one(sym, day):
    """-> (day, dict) | (day, None) for a 404 | None on a transient failure."""
    try:
        r = requests.get(URL % (sym, sym, day.strftime("%Y-%m-%d")), timeout=data.TIMEOUT)
    except requests.RequestException:
        return None
    if r.status_code == 404:
        return day, None
    if r.status_code != 200:
        return None
    try:
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            df = pd.read_csv(io.BytesIO(z.read(z.namelist()[0])))
    except Exception:
        return None
    df = df.rename(columns=RAW)
    for c in COLS:
        df[c] = pd.to_numeric(df.get(c), errors="coerce")
    row = {"oi": df["oi"].dropna().iloc[-1] if df["oi"].notna().any() else np.nan,
           "oi_value": df["oi_value"].dropna().iloc[-1] if df["oi_value"].notna().any() else np.nan}
    for c in COLS[2:]:
        row[c] = df[c].mean()
    return day, row


def fetch(coins=None, workers=16):
    os.makedirs(data.CACHE, exist_ok=True)
    yesterday = pd.Timestamp.utcnow().tz_localize(None).normalize() - pd.Timedelta(days=1)
    for coin in coins or data.UNIVERSE:
        sym = coin + "USDT"
        have = pd.read_pickle(_path(coin)) if os.path.exists(_path(coin)) else pd.DataFrame(columns=COLS)
        start = max(FIRST, data.load(coin).index[0].normalize())
        heal_from = yesterday - pd.Timedelta(days=HEAL_DAYS)
        holes = set(have.index[have[COLS].isna().all(axis=1) & (have.index >= heal_from)])
        want = [d for d in pd.date_range(start, yesterday, freq="D")
                if d not in have.index or d in holes]
        ok = miss = err = pending = 0
        rows = {}
        recent = yesterday - pd.Timedelta(days=RECENT_DAYS - 1)
        with ThreadPoolExecutor(workers) as ex:
            for res in ex.map(lambda d: _one(sym, d), want):
                if res is None:
                    err += 1
                elif res[1] is None and res[0] >= recent:
                    pending += 1        # not published yet: ask again next run
                elif res[1] is None:
                    miss += 1
                    if res[0] not in holes:          # a known hole stays as it is
                        rows[res[0]] = {c: np.nan for c in COLS}
                else:
                    ok += 1
                    rows[res[0]] = res[1]
        if rows:
            new = pd.DataFrame.from_dict(rows, orient="index")[COLS]
            have = pd.concat([have.drop(index=[d for d in rows if d in have.index]), new]).sort_index()
            have.to_pickle(_path(coin))
        print("%-5s wanted %5d  ok %5d  404 %4d  pending %d  errors %3d  -> %d days cached" % (
            coin, len(want), ok, miss, pending, err, len(have)), flush=True)


def load(coin, end=None):
    """Daily metrics, indexed by the day they DESCRIBE (un-lagged)."""
    df = pd.read_pickle(_path(coin)).astype(float)
    if end is not None:
        df = df[df.index < pd.Timestamp(end)]
    return df


def panel(field, coins=None, end=None):
    """days x coins frame of one field."""
    out = {}
    for c in coins or data.UNIVERSE:
        if os.path.exists(_path(c)):
            out[c] = load(c, end)[field]
    return pd.DataFrame(out)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "fetch":
        fetch()
    else:
        for c in data.UNIVERSE:
            if os.path.exists(_path(c)):
                d = load(c)
                print("%-5s %5d days  %s -> %s  oi NaN %.1f%%  ls_acct NaN %.1f%%" % (
                    c, len(d), d.index[0].date(), d.index[-1].date(),
                    100 * d["oi"].isna().mean(), 100 * d["ls_acct"].isna().mean()))
