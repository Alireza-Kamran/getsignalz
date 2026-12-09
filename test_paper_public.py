"""Channel texts for the paper books: correct figures, house style, no leaks,
and a publisher that posts each week exactly once.

Drives the real engine (run.run_book) with a fake exchange through two weekly
rebalances, then checks what a subscriber would see.
"""
import os
ROOT = os.path.dirname(os.path.abspath(__file__))
import json
import re
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from decimal import Decimal

import pandas as pd

sys.path.insert(0, ROOT)
import brand
from getsignal.ledger import Ledger
from getsignal.paper import public, run, strategies

passed = failed = 0


def check(name, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
        print(f"  PASS  {name}")
    else:
        failed += 1
        print(f"  FAIL  {name}  {detail}")


TAG = re.compile(r"<[^>]+>")
PERSIAN = re.compile(r"[؀-ۿ]")
LATIN = re.compile(r"[A-Za-z]")
LEAKS = ("taker", "crowd", "contrarian", "order flow", "long/short ratio",
         "z-score", "zscore", "positioning", "imbalance")


def mixed(msg):
    return [l for l in TAG.sub("", msg).split("\n") if PERSIAN.search(l) and LATIN.search(l)]


def style(name, msg):
    check(f"{name}: no ZWNJ", brand.ZWNJ not in msg)
    bad = mixed(msg)
    check(f"{name}: every line single-script", not bad, bad[:2])
    hit = [w for w in LEAKS if w in msg.lower()]
    check(f"{name}: does not name the method", not hit, hit)


ms = lambda ts: int(pd.Timestamp(ts).value // 1_000_000)


def book(bid, ask):
    return {"time": 1, "levels": [[{"px": bid, "sz": "1000", "n": 1}],
                                  [{"px": ask, "sz": "1000", "n": 1}]]}


class FakeHL:
    def __init__(self):
        self.mid = {"ETH": "2000", "BTC": "50000", "SOL": "100"}

    def mids(self):
        return dict(self.mid)

    def sz_decimals(self):
        return {"ETH": 4, "BTC": 5, "SOL": 2}

    def l2book(self, c):
        m = Decimal(self.mid[c])
        return book(str(m - Decimal("0.01")), str(m + Decimal("0.01")))

    def funding_history(self, c, a, b):
        return []

    def hourly_opens(self, c, a, b):
        out, h = {}, a - a % 3_600_000
        while h <= b:
            out[h] = self.mid[c]
            h += 3_600_000
        return out


TMP = tempfile.mkdtemp(prefix="paper-public-")
hl = FakeHL()
W1 = {"ETH": 0.25, "SOL": 0.25, "BTC": -0.5}
W2 = {"ETH": 0.5, "BTC": -0.5}
cur = {"w": W1}
tgt = lambda b, bar: (dict(cur["w"]), {c: 1.0 for c in cur["w"]})
step = lambda when: run.run_book("G", ms(when), TMP, hl, tgt, lambda: None, strategies)

sent, edits, fail_edit = [], [], {"on": False}


def send(text):
    sent.append(text)
    return 900 + len(sent)


def edit(mid, text):
    if fail_edit["on"]:
        return False
    edits.append((mid, text))
    return True


STORE = os.path.join(TMP, "posts.json")
pub = lambda: public.publish(send, edit, STORE, TMP, mids=hl.mids())

print("── before any trade ──")
run.genesis("G", ms("2026-12-09 05:30"), TMP, ["ETH", "BTC", "SOL"], {"family": "G"})
dash0 = public.dashboard_section(public.summaries(TMP), datetime(2026, 12, 9, 6, tzinfo=timezone.utc))
style("dashboard (fresh)", dash0)
check("fresh dashboard shows the starting NAV and the product name",
      "10,000" in dash0 and "Pillar" in dash0)
check("next rebalance is Thursday 10 Dec", "Thu 10 Dec" in dash0, dash0)
daily0 = public.daily_section(public.summaries(TMP))
style("daily (before first mark)", daily0)
check("no basket is posted before a decision exists", pub() == [] and not sent)

print("── week 1 ──")
step("2026-12-10 00:10")
check("W1 posted once when its fills are in", pub() == [("sent", "G:2026-12-09")] and len(sent) == 1)
style("basket W1 (live)", sent[0])
check("W1 lists longs and shorts", "ETH" in sent[0] and "SOL" in sent[0] and "BTC" in sent[0])
check("W1 is labelled paper in both languages", "آزمایشی" in sent[0] and "Paper only" in sent[0])
dec_hash = [e["hash"] for e in Ledger(os.path.join(TMP, "G.jsonl")).events() if e["type"] == "SignalEmitted"][0]
check("W1 carries the decision's ledger hash", dec_hash[:16] in sent[0])
check("nothing changed -> no edit", pub() == [])

hl.mid = {"ETH": "2100", "BTC": "49000", "SOL": "105"}
step("2026-12-11 00:10")
acts = pub()
check("a new daily mark edits the live W1 post", acts == [("edited", "G:2026-12-09")], acts)
check("W1 now shows a live weekly return", "live" in edits[-1][1] and "+" in edits[-1][1])

print("── live P&L on the pin ──")
now11 = datetime(2026, 12, 11, 9, tzinfo=timezone.utc)
sm = public.summaries(TMP)
dl = public.dashboard_section(sm, now11, hl.mids())
style("dashboard (live)", dl)
lv = public.live_nav(sm[0]["cash"], sm[0]["positions"], hl.mids())
check("live NAV = cash + positions at mids", lv is not None and f"{lv:,.2f}" in dl, (lv,))
check("live P&L in dollars against the start", public._usd(lv - Decimal("10000")) in dl, dl)
check("live block says it is live, with the time", "Live at market prices · 09:00 UTC" in dl)
check("Today row is there when the last mark is today's", "Today" in dl)
hl.mid["SOL"] = "107"
dl2 = public.dashboard_section(public.summaries(TMP), now11, hl.mids())
check("a price move changes the pin without any new ledger event", dl2 != dl)
hl.mid["SOL"] = "105"
partial = {k: v for k, v in hl.mids().items() if k != "SOL"}
dp = public.dashboard_section(public.summaries(TMP), now11, partial)
check("a missing price -> no live numbers, says official 00:00",
      "Live at" not in dp and "Official 00:00 UTC valuation" in dp and "P&L" not in dp)
dn = public.dashboard_section(public.summaries(TMP), now11, None)
check("no prices at all -> same honest fallback", "Official 00:00 UTC valuation" in dn)
sent_n, edit_n = len(sent), len(edits)
acts = public.publish(send, edit, STORE, TMP, mids=None)
check("basket without prices says 'at 00:00', never 'live'",
      acts == [("edited", "G:2026-12-09")] and "at 00:00 UTC" in edits[-1][1] and "live" not in edits[-1][1].split("Week")[1][:30],
      acts)
pub()

daily1 = public.daily_section(public.summaries(TMP))
style("daily (with marks)", daily1)
check("daily shows Day, Total and the mark date", all(k in daily1 for k in ("Day", "Total", "11 Dec")))

print("── week 2 ──")
step("2026-12-12 00:10")
pub()
cur["w"] = W2
step("2026-12-17 00:10")
acts = pub()
check("rebalance: W1 finalised AND W2 posted",
      ("edited", "G:2026-12-09") in acts and ("sent", "G:2026-12-16") in acts, acts)
w1_final = [t for m, t in edits if m == 901][-1]
evs = list(Ledger(os.path.join(TMP, "G.jsonl")).events())
sigs = [e["data"] for e in evs if e["type"] == "SignalEmitted"]
expect = Decimal(sigs[1]["nav"]) / Decimal(sigs[0]["nav"]) - 1
check("W1 final = NAV at the W2 decision / NAV at W1 decision - 1",
      "final" in w1_final and f"{expect * 100:+.2f}%" in w1_final, (expect, w1_final[-200:]))
check("W1 final carries ✅ or ❌", "✅" in w1_final or "❌" in w1_final)
style("basket W1 (closed)", w1_final)
style("basket W2", sent[-1])

print("── publisher robustness ──")
fail_edit["on"] = True
hl.mid = {"ETH": "2200", "BTC": "48000", "SOL": "110"}
step("2026-12-18 00:10")
check("a failed edit is reported, not recorded as done", ("edit-failed", "G:2026-12-16") in pub())
fail_edit["on"] = False
check("...and is retried on the next pass", ("edited", "G:2026-12-16") in pub())

store = json.load(open(STORE))
store.pop("G:2026-12-09")
json.dump(store, open(STORE, "w"))
n = len(sent)
pub()
check("a superseded week missing from the store is NOT re-posted (no backlog flood)", len(sent) == n)

print("── a broken ledger gets no numbers ──")
p = os.path.join(TMP, "G.jsonl")
raw = open(p).read().replace('"nav":"10000.000000"', '"nav":"12345.000000"', 1)
open(p, "w").write(raw)
dash_bad = public.dashboard_section(public.summaries(TMP), datetime(2026, 12, 18, tzinfo=timezone.utc))
check("dashboard says the ledger failed, prints no NAV for it", "⛔" in dash_bad and "12,345" not in dash_bad)
n = len(sent) + len(edits)
check("publisher touches nothing for a broken ledger", pub() == [] and len(sent) + len(edits) == n)

print("── the real message sites ──")
import tracker
import review
os.environ["GETSIGNAL_PAPER"] = TMP
state = json.load(open(os.path.join(ROOT, "state.json")))
dash = tracker._dashboard_text(state, {})
style("pinned dashboard", dash)
check("dashboard: no Trust Score, no summed leverage %",
      "Trust Score" not in dash and "With leverage" not in dash)
check("dashboard: testnet archive is labelled", "Testnet archive" in dash and "Keystone" in dash)
blk = review._paper_block()
check("nightly report gets the paper block", blk is not None and "Paper books" in blk)
style("nightly live status", review._live_status())
check("the nightly no longer claims a setup was searched for",
      "No qualifying setup" not in review._live_status())
sample = dict(state["closed_trades"][-1])
msg = tracker._live_text(sample, sample["exit"], closed=True,
                         close_result=sample.get("result"), final_pct=sample.get("lev_pct") or 0.0)
check("old closed signals are labelled Testnet", "Testnet" in msg)
sample["venue"] = "mainnet"
msg2 = tracker._live_text(sample, sample["exit"], closed=True,
                          close_result=sample.get("result"), final_pct=sample.get("lev_pct") or 0.0)
check("a mainnet trade is not", "Testnet" not in msg2)

shutil.rmtree(TMP)
print(f"\ntest_paper_public: {passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
