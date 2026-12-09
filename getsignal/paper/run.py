"""Paper engine: one run = whatever is DUE for each book, written to its ledger.

    python -m getsignal.paper.run              # all books
    python -m getsignal.paper.run --book G
    python -m getsignal.paper.run --genesis    # create missing ledgers
    python -m getsignal.paper.run --dry-run    # on a temp copy, prints events

Hourly timer. Each run, per book, in this order:
  1. funding   accrue every funding record since the last cursor, using the
               positions held (they only change later in a run, so exact)
  2. NAV mark  once per UTC day, at 00:00, priced at each coin's 1h candle
               OPEN at 00:00 on Hyperliquid mainnet (public, re-checkable)
  3. rebalance once per Wednesday decision bar: targets from the lab code,
               sized on NAV at live mids, filled by walking the live book.
               The SignalEmitted event records target sizes BEFORE any fill,
               so a crash mid-rebalance resumes the same plan, coin by coin.
Nothing due -> no events, exit 0. Inputs not ready -> wait; only a wait
longer than ALERT_AFTER_H exits non-zero (systemd OnFailure -> owner DM).
"""
import argparse
import os
import shutil
import sys
import tempfile
import time
import traceback
from decimal import Decimal

import pandas as pd

from getsignal.ledger import Ledger
from getsignal.paper import book as bk
from getsignal.paper.fills import D, USD_Q, fill, round_size, FEE, SLIP_FLOOR

DATA_DIR = os.environ.get("GETSIGNAL_PAPER", "/srv/getsignal-data/paper")
BOOKS = ("G", "H")
NAV0 = "10000"
MIN_ORDER_USD = Decimal("10")          # Hyperliquid minimum order value
ALERT_AFTER_H = 6
DAY_MS = 86_400_000
APP_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def log(book, msg):
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime())} [{book}] {msg}", flush=True)


def _version():
    """The commit the engine runs: BUILD (written by the installer) or git."""
    try:
        return open(os.path.join(APP_ROOT, "BUILD")).read().strip()
    except OSError:
        pass
    try:
        import subprocess
        out = subprocess.run(["git", "-C", APP_ROOT, "rev-parse", "HEAD"],
                             capture_output=True, text=True, timeout=5).stdout.strip()
        return out or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def genesis(book, now_ms, ledger_dir, universe, spec):
    L = Ledger(os.path.join(ledger_dir, f"{book}.jsonl"))
    if L.head() is not None:
        return False
    L.append("Genesis", {
        "book": book, "mode": "paper", "venue": "hyperliquid-mainnet",
        "nav0": NAV0, "fee": str(FEE), "slip_floor": str(SLIP_FLOOR),
        "min_order_usd": str(MIN_ORDER_USD), "start_ms": now_ms,
        "strategy": spec, "universe": list(universe), "code": _version(),
        "marks": "daily 00:00 UTC, Hyperliquid 1h candle open",
        "fills": "walk the live l2Book; charged = worse of VWAP and mid +/- slip_floor",
    }, ts=now_ms)
    return True


def _accrue_funding(L, st, now_ms, hl):
    pos = st.positions()
    start = st.funding_to_ms
    records, prices = {}, {}
    for coin in pos:
        records[coin] = hl.funding_history(coin, start, now_ms)
        if records[coin]:
            prices[coin] = hl.hourly_opens(coin, min(r["time"] for r in records[coin]), now_ms)
    by_coin, total = bk.funding_amounts(pos, records, prices)
    L.append("FundingPaid", {"from_ms": start, "to_ms": now_ms, "by_coin": by_coin,
                             "total": str(total),
                             "price": "1h candle open at the funding hour"}, ts=now_ms)


def _mark(L, st, day, hl):
    at = int(pd.Timestamp(day).value // 1_000_000)
    prices, pos_out = {}, {}
    for coin, sz in st.positions().items():
        opens = hl.hourly_opens(coin, at, at)
        if at not in opens:
            raise RuntimeError(f"{coin}: no 1h candle opening at {day} 00:00")
        prices[coin] = opens[at]
        pos_out[coin] = {"sz": str(sz), "px": opens[at],
                         "value": str((sz * D(opens[at])).quantize(USD_Q))}
    nav = st.nav(prices).quantize(USD_Q)
    L.append("NavMark", {"date": str(pd.Timestamp(day).date()), "at_ms": at,
                         "cash": str(st.cash.quantize(USD_Q)), "positions": pos_out,
                         "nav": str(nav)})
    return nav


def _plan(book, bar, st, hl, targets_fn):
    weights, scores = targets_fn(book, bar)
    mids, szd = hl.mids(), hl.sz_decimals()
    held = st.positions()
    coins = sorted(set(weights) | set(held))
    nav = st.nav({c: mids[c] for c in held}).quantize(USD_Q)
    target_sz, orders, skipped = {}, {}, {}
    for c in coins:
        w = Decimal(str(weights.get(c, 0.0)))
        tsz = round_size(w * nav / D(mids[c]), szd[c]) if w else Decimal(0)
        target_sz[c] = str(tsz)
        delta = tsz - held.get(c, Decimal(0))
        if delta == 0:
            continue
        if abs(delta) * D(mids[c]) < MIN_ORDER_USD:
            skipped[c] = str(delta)
            continue
        orders[c] = str(delta)
    return {
        "decision_bar": str(bar.date()), "nav": str(nav),
        "weights": {c: str(Decimal(str(v)).quantize(Decimal("0.000001"))) for c, v in weights.items()},
        "scores": {c: str(Decimal(str(v)).quantize(Decimal("0.000001"))) for c, v in scores.items()},
        "mids": {c: str(mids[c]) for c in coins},
        "target_sz": target_sz, "orders": orders, "skipped_below_min": skipped,
        "code": _version(),
    }


def _execute(L, st, bar_s, hl):
    sig = st.signals[bar_s]
    for coin in st.incomplete(bar_s):
        delta = D(sig["target_sz"][coin]) - st.pos.get(coin, Decimal(0))
        if delta == 0:
            continue
        side = "B" if delta > 0 else "A"
        L.append("OrderSubmitted", {"decision_bar": bar_s, "coin": coin, "side": side,
                                    "sz": str(abs(delta)), "type": "market (paper)"})
        f = fill(hl.l2book(coin), side, abs(delta))
        f.update({"decision_bar": bar_s, "coin": coin})
        L.append("Fill", f)
        st = bk.project(L.events())
    return st


def run_book(book, now_ms, ledger_dir, hl, targets_fn, refresh_fn, strategies_mod):
    L = Ledger(os.path.join(ledger_dir, f"{book}.jsonl"))
    st = bk.project(L.events())
    if st.genesis is None:
        raise RuntimeError(f"{book}: no Genesis -- run with --genesis first")
    now = pd.Timestamp(now_ms, unit="ms")
    today = now.normalize()
    bar = strategies_mod.latest_decision_bar(now)
    bar_s = str(bar.date())
    allowed = int((bar + pd.Timedelta(days=1)).value // 1_000_000) > st.genesis["start_ms"]
    # a day is marked only if its 00:00 is not before the book existed
    due_nav = (int(today.value // 1_000_000) >= st.genesis["start_ms"]
               and str(today.date()) not in st.nav_dates)
    due_plan = allowed and bar_s not in st.signals
    due_exec = bar_s in st.signals and bool(st.incomplete(bar_s))
    if not (due_nav or due_plan or due_exec):
        nav_why = "done" if str(today.date()) in st.nav_dates else "before Genesis"
        plan_why = "done" if bar_s in st.signals else "before Genesis"
        log(book, f"nothing due (NAV {today.date()}: {nav_why}; decision {bar_s}: {plan_why})")
        return
    _accrue_funding(L, st, now_ms, hl)
    st = bk.project(L.events())
    if due_nav:
        if st.nav_dates:                       # say so when days went unmarked
            last = pd.Timestamp(max(st.nav_dates))
            gap = pd.date_range(last + pd.Timedelta(days=1), today - pd.Timedelta(days=1))
            if len(gap):
                L.append("Note", {"kind": "missed_nav_marks",
                                  "dates": [str(d.date()) for d in gap],
                                  "why": "engine did not run on these days; not backfilled"})
        nav = _mark(L, st, today, hl)
        log(book, f"NAV {today.date()} = {nav}")
        st = bk.project(L.events())
    if due_plan:
        try:
            refresh_fn()
            plan = _plan(book, bar, st, hl, targets_fn)
        except strategies_mod.StaleData as e:
            waited_h = (now - (bar + pd.Timedelta(days=1))).total_seconds() / 3600
            log(book, f"decision {bar_s} waiting for data ({waited_h:.1f}h): {e}")
            if waited_h > ALERT_AFTER_H:
                raise RuntimeError(f"{book}: decision {bar_s} still waiting after {waited_h:.1f}h: {e}")
            return
        L.append("SignalEmitted", plan)
        st = bk.project(L.events())
        log(book, f"decision {bar_s}: {len(plan['orders'])} orders, "
                  f"{len(plan['skipped_below_min'])} below min, NAV {plan['nav']}")
    if bar_s in st.signals and st.incomplete(bar_s):
        st = _execute(L, st, bar_s, hl)
        log(book, f"decision {bar_s}: executed; positions {len(st.positions())}")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--book", choices=BOOKS)
    ap.add_argument("--genesis", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    from getsignal.paper import hl, strategies
    from lab import data

    ledger_dir = DATA_DIR
    if a.dry_run:
        ledger_dir = tempfile.mkdtemp(prefix="paper-dry-")
        for b in BOOKS:
            src = os.path.join(DATA_DIR, f"{b}.jsonl")
            if os.path.exists(src):
                shutil.copy(src, ledger_dir)
    os.makedirs(ledger_dir, exist_ok=True)
    now_ms = int(time.time() * 1000)
    failed = []
    refreshed = []

    def refresh_once():               # both books read the same cache
        if not refreshed:
            strategies.refresh()
            refreshed.append(True)
    for b in [a.book] if a.book else BOOKS:
        try:
            if a.genesis:
                made = genesis(b, now_ms, ledger_dir, data.UNIVERSE, strategies.SPECS[b])
                log(b, "Genesis written" if made else "already has a ledger")
                continue
            run_book(b, now_ms, ledger_dir, hl, strategies.targets, refresh_once, strategies)
        except Exception:
            failed.append(b)
            log(b, "FAILED\n" + traceback.format_exc())
    if a.dry_run:
        print(f"dry run ledgers: {ledger_dir}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
