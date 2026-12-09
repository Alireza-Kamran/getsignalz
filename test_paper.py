"""Paper engine: fills, accounting, scheduling, crash resume, lab parity.

Drives run_book with a FAKE exchange and a fake clock through a whole week,
including a crash in the middle of a rebalance. The parity section runs the
live target code against the lab's own computation on real cached data
(skipped, and said so, where the cache is absent, e.g. CI).
"""
import os
ROOT = os.path.dirname(os.path.abspath(__file__))
import shutil
import sys
import tempfile
from decimal import Decimal

import pandas as pd

sys.path.insert(0, ROOT)
from getsignal.ledger import Ledger, verify
from getsignal.paper import book as bk, fills, run, strategies

passed = failed = 0


def check(name, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
        print(f"  PASS  {name}")
    else:
        failed += 1
        print(f"  FAIL  {name}  {detail}")


def ms(ts):
    return int(pd.Timestamp(ts).value // 1_000_000)


def mkbook(bid, ask, depth=("5", "5", "5")):
    step = Decimal("0.1")
    return {"time": 1, "levels": [
        [{"px": str(Decimal(bid) - i * step), "sz": d, "n": 1} for i, d in enumerate(depth)],
        [{"px": str(Decimal(ask) + i * step), "sz": d, "n": 1} for i, d in enumerate(depth)]]}


print("── fills ──")
b = mkbook("100.0", "100.2")
f = fills.fill(b, "B", Decimal("7"))
_vwap = ((5 * Decimal("100.2") + 2 * Decimal("100.3")) / 7).quantize(fills.PX_Q)
check("buy walks 5 @100.2 then 2 @100.3", Decimal(f["walk_px"]) == _vwap, (f["walk_px"], _vwap))
check("walk worse than the floor -> floor NOT applied", not f["floor_applied"])
tight = mkbook("100.00", "100.01", depth=("50", "50", "50"))
f2 = fills.fill(tight, "B", Decimal("1"))
check("tight book -> charged at mid + 0.03% (never kinder than the lab)",
      f2["floor_applied"] and Decimal(f2["charged_px"]) == (Decimal("100.005") * Decimal("1.0003")).quantize(fills.PX_Q))
f3 = fills.fill(tight, "A", Decimal("1"))
check("sell mirror: charged at mid - 0.03%",
      Decimal(f3["charged_px"]) == (Decimal("100.005") * Decimal("0.9997")).quantize(fills.PX_Q))
f4 = fills.fill(mkbook("100.0", "100.2"), "B", Decimal("20"))
check("beyond visible depth -> flagged and penalised",
      f4["depth_exhausted"] and Decimal(f4["charged_px"]) > Decimal("100.4"))
check("fee = 0.045% of charged notional",
      Decimal(f["fee"]) == (Decimal(f["notional"]) * Decimal("0.00045")).quantize(fills.USD_Q))
check("round_size goes toward zero", fills.round_size(Decimal("-1.239"), 2) == Decimal("-1.23"))

print("── funding ──")
by, tot = bk.funding_amounts({"ETH": Decimal("2"), "BTC": Decimal("-0.1")},
                             {"ETH": [{"time": 3_600_000 + 45, "fundingRate": "0.0001"}],
                              "BTC": [{"time": 3_600_000 + 45, "fundingRate": "0.0001"}]},
                             {"ETH": {3_600_000: "1000"}, "BTC": {3_600_000: "50000"}})
check("long pays a positive rate", Decimal(by["ETH"]["amount"]) == Decimal("-0.2"))
check("short receives it", Decimal(by["BTC"]["amount"]) == Decimal("0.5"))
check("total is the sum", tot == Decimal("0.3"))

print("── scheduling ──")
L = strategies.latest_decision_bar
check("Thu 00:10 -> Wednesday just closed", L(pd.Timestamp("2026-12-10 00:10")) == pd.Timestamp("2026-12-09"))
check("Wed 12:00 -> the PREVIOUS Wednesday", L(pd.Timestamp("2026-12-09 12:00")) == pd.Timestamp("2026-12-02"))
check("2020-01-01 is the origin and a decision bar", strategies.is_decision_bar("2020-01-01"))


class FakeHL:
    def __init__(self):
        self.mid = {"ETH": "2000", "BTC": "50000", "SOL": "100"}
        self.fail_on = None
        self.calls = 0
        self.rate = "0.0001"

    def mids(self):
        return dict(self.mid)

    def sz_decimals(self):
        return {"ETH": 4, "BTC": 5, "SOL": 2}

    def l2book(self, coin):
        self.calls += 1
        if self.fail_on == coin:
            raise RuntimeError("simulated crash")
        m = Decimal(self.mid[coin])
        return mkbook(str(m - Decimal("0.05")), str(m + Decimal("0.05")), depth=("1000", "1000", "1000"))

    def funding_history(self, coin, start, end):
        out, h = [], start - start % 3_600_000 + 3_600_000
        while h <= end:
            out.append({"time": h + 45, "fundingRate": self.rate})
            h += 3_600_000
        return out

    def hourly_opens(self, coin, start, end):
        out, h = {}, start - start % 3_600_000
        while h <= end:
            out[h] = self.mid[coin]
            h += 3_600_000
        return out


TARGETS = {"ETH": 0.25, "SOL": 0.25, "BTC": -0.5}
stale = {"on": False}


def fake_targets(book, bar):
    if stale["on"]:
        raise strategies.StaleData("not yet")
    return dict(TARGETS), {"ETH": 1.0, "SOL": 0.5, "BTC": -1.0}


TMP = tempfile.mkdtemp(prefix="paper-test-")
hl = FakeHL()
SPEC = {"family": "T"}
step = lambda when: run.run_book("T", ms(when), TMP, hl, fake_targets, lambda: None, strategies)
events = lambda: list(Ledger(os.path.join(TMP, "T.jsonl")).events())

print("── a week of the engine ──")
run.genesis("T", ms("2026-12-09 05:30"), TMP, ["ETH", "BTC", "SOL"], SPEC)
step("2026-12-09 06:10")
check("right after Genesis nothing is due (no NAV for a day it did not exist)",
      [e["type"] for e in events()] == ["Genesis"])

step("2026-12-10 00:10")
types = [e["type"] for e in events()]
check("Thursday 00:10: funding, NAV, decision, 3 orders + fills",
      types == ["Genesis", "FundingPaid", "NavMark", "SignalEmitted"] + ["OrderSubmitted", "Fill"] * 3, types)
st = bk.project(events())
check("first NAV is the starting capital", [e for e in events() if e["type"] == "NavMark"][0]["data"]["nav"] == "10000.000000")
check("positions match the planned target sizes",
      st.positions() == {"ETH": Decimal("1.25"), "SOL": Decimal("25.00"), "BTC": Decimal("-0.1")}, st.positions())
nav_after = st.nav(hl.mids())
check("NAV after trading = 10000 minus costs only (costs > 0, < 0.2%)",
      Decimal("9980") < nav_after < Decimal("10000"), nav_after)

n = len(events())
step("2026-12-10 01:10")
check("an hour later nothing is due: no new events", len(events()) == n)

print("── crash in the middle of a rebalance ──")
TMP2 = tempfile.mkdtemp(prefix="paper-crash-")
hl2 = FakeHL()
run.genesis("T", ms("2026-12-09 05:30"), TMP2, ["ETH", "BTC", "SOL"], SPEC)
hl2.fail_on = "SOL"           # orders run in coin order BTC, ETH, SOL
try:
    run.run_book("T", ms("2026-12-10 00:10"), TMP2, hl2, fake_targets, lambda: None, strategies)
    crashed = False
except RuntimeError:
    crashed = True
ev2 = list(Ledger(os.path.join(TMP2, "T.jsonl")).events())
check("the crash happened after two fills", crashed and sum(e["type"] == "Fill" for e in ev2) == 2)
hl2.fail_on = None
run.run_book("T", ms("2026-12-10 01:10"), TMP2, hl2, fake_targets, lambda: None, strategies)
ev2 = list(Ledger(os.path.join(TMP2, "T.jsonl")).events())
fills_by = [e["data"]["coin"] for e in ev2 if e["type"] == "Fill"]
check("resume fills ONLY the missing coin, once", sorted(fills_by) == ["BTC", "ETH", "SOL"], fills_by)
check("the plan was not recomputed (one SignalEmitted)", sum(e["type"] == "SignalEmitted" for e in ev2) == 1)
check("resumed book equals the uncrashed book",
      bk.project(ev2).positions() == bk.project(events()).positions())

print("── funding the next day ──")
step("2026-12-11 00:10")
fp = [e for e in events() if e["type"] == "FundingPaid"][-1]["data"]
eth = Decimal(fp["by_coin"]["ETH"]["amount"])
btc = Decimal(fp["by_coin"]["BTC"]["amount"])
check("24 hourly funding records charged", fp["by_coin"]["ETH"]["hours"] == 24, fp["by_coin"]["ETH"])
check("long ETH paid, short BTC received", eth < 0 < btc, (eth, btc))
check("no rebalance on Friday", sum(e["type"] == "SignalEmitted" for e in events()) == 1)

print("── a missed day is said, not hidden ──")
step("2026-12-13 00:10")
notes = [e["data"] for e in events() if e["type"] == "Note"]
check("Dec 12 never ran -> one Note naming exactly that day",
      len(notes) == 1 and notes[0]["dates"] == ["2026-12-12"], notes)
check("Genesis records the code commit", len(events()[0]["data"]["code"]) >= 7)
check("every decision records the commit that made it",
      all(len(e["data"].get("code", "")) >= 7 for e in events() if e["type"] == "SignalEmitted"))

print("── data not ready ──")
TMP3 = tempfile.mkdtemp(prefix="paper-stale-")
run.genesis("T", ms("2026-12-09 05:30"), TMP3, ["ETH", "BTC", "SOL"], SPEC)
stale["on"] = True
run.run_book("T", ms("2026-12-10 00:10"), TMP3, FakeHL(), fake_targets, lambda: None, strategies)
ev3 = list(Ledger(os.path.join(TMP3, "T.jsonl")).events())
check("stale inputs: NAV still marked, NO decision guessed",
      "NavMark" in [e["type"] for e in ev3] and "SignalEmitted" not in [e["type"] for e in ev3])
try:
    run.run_book("T", ms("2026-12-10 07:30"), TMP3, FakeHL(), fake_targets, lambda: None, strategies)
    alerted = False
except RuntimeError:
    alerted = True
check("still stale after 6h -> raises (systemd alert)", alerted)
stale["on"] = False

check("every ledger verifies", all(verify(os.path.join(d, "T.jsonl"))[0] for d in (TMP, TMP2, TMP3)))

print("── owner report: numbers only from a chain that verifies ──")
from getsignal.paper import report
from getsignal import notify
rs = report.summarize(os.path.join(TMP, "T.jsonl"))
check("report NAV = the last NavMark", rs["ok"] and rs["last_mark"][1] == Decimal(
      [e for e in events() if e["type"] == "NavMark"][-1]["data"]["nav"]))
check("report fees = sum of Fill fees",
      -rs["fees"] == sum(Decimal(e["data"]["fee"]) for e in events() if e["type"] == "Fill"))
check("report shows 2 long / 1 short", (rs["longs"], rs["shorts"]) == (2, 1))
txt = report.text([rs], "2026-12-13")
check("report text has the chain head and no raw Python objects",
      rs["head"][:10] in txt and "Decimal(" not in txt and "None" not in txt)
bad = os.path.join(TMP, "T.jsonl")
raw = open(bad).read().replace('"nav":"10000.000000"', '"nav":"99999.000000"', 1)
open(bad, "w").write(raw)
rb = report.summarize(bad)
tb = report.text([rb], "2026-12-13")
check("tampered ledger -> report refuses to print numbers",
      not rb["ok"] and "NAV" not in tb and "⛔" in tb, rb.get("problem"))
saved = {k: os.environ.pop(k, None) for k in ("TELEGRAM_TOKEN", "TELEGRAM_OWNER_ID")}
check("notify without credentials fails closed (no send, no crash)", notify.send("x") is False)
for k, v in saved.items():
    if v is not None:
        os.environ[k] = v
for d in (TMP, TMP2, TMP3):
    shutil.rmtree(d)

print("── parity: live targets == the lab's own computation ──")
from lab import data as labdata
if not os.path.exists(labdata._pkl("ETH", "1h")):
    print("  SKIP  parity (no lab cache: clean checkout)")
else:
    from lab import metrics
    from lab.strats import flow
    bar = pd.Timestamp("2024-12-25")
    fr = labdata.load_all(tf="1d", end="2025-01-01")
    closes = pd.DataFrame({c: d["close"] for c, d in fr.items()})
    wg = flow.rank_weights(flow.taker_imbalance(fr, 7).reindex(closes.index)).loc[bar]
    live_g, _ = strategies.targets("G", bar)
    check("G: identical weights to run_g on 2024-12-25",
          {c: v for c, v in wg.items() if v != 0} == live_g, (len(live_g),))
    acct = pd.DataFrame({c: metrics.load(c)["ls_acct"] for c in fr if os.path.exists(metrics._path(c))}).reindex(closes.index)
    wh = flow.rank_weights(-flow.zscore(acct, 90)).loc[bar]
    live_h, _ = strategies.targets("H", bar)
    check("H: identical weights to run_hi on 2024-12-25",
          {c: v for c, v in wh.items() if v != 0} == live_h, (len(live_h),))
    try:
        strategies.targets("G", pd.Timestamp("2024-12-24"))
        rej = False
    except ValueError:
        rej = True
    check("a non-Wednesday bar is refused", rej)

print(f"\ntest_paper: {passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
