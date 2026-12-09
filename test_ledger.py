"""The ledger is what the public statement rests on: it must catch every edit.

Each attack below is something that would make a track record lie: change a
losing fill's price, delete a losing trade, reorder events, re-type a number.
verify() must name the exact line in every case.
"""
import os
ROOT = os.path.dirname(os.path.abspath(__file__))
import json
import multiprocessing
import shutil
import sys
import tempfile

sys.path.insert(0, ROOT)
from getsignal.ledger import Ledger, LedgerError, verify, canonical, event_hash

passed = failed = 0


def check(name, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
        print(f"  PASS  {name}")
    else:
        failed += 1
        print(f"  FAIL  {name}  {detail}")


def raises(exc, fn, *a, **k):
    try:
        fn(*a, **k)
    except exc:
        return True
    return False


TMP = tempfile.mkdtemp(prefix="getsignal-ledger-")
P = os.path.join(TMP, "ledger.jsonl")
L = Ledger(P)

print("── building a small book ──")
check("first event must be Genesis",
      raises(LedgerError, L.append, "Fill", {"px": "1"}))
L.append("Genesis", {"mode": "paper", "venue": "hyperliquid-mainnet", "nav": "1000"}, ts=1)
L.append("SignalEmitted", {"coin": "ETH", "side": "short", "stop": "2558.7"}, ts=2)
L.append("Fill", {"coin": "ETH", "oid": 11, "tid": 901, "px": "2509.6", "sz": "0.1489", "fee": "0.168"}, ts=3)
L.append("Fill", {"coin": "ETH", "oid": 12, "tid": 902, "px": "2444.0", "sz": "-0.1489", "fee": "0.164"}, ts=4)
L.append("PositionClosed", {"coin": "ETH", "pnl": "9.44", "r": "1.34"}, ts=5)
ok, n, head, why = verify(P)
check("clean chain verifies", ok and n == 5, (ok, n, why))
check("head() agrees with verify()", L.head() == (4, head), (L.head(), head))

print("── what may not enter the ledger ──")
check("a float is rejected (hashes must be reproducible in any language)",
      raises(TypeError, L.append, "Fill", {"px": 2509.6}))
check("a nested float is rejected too",
      raises(TypeError, L.append, "Note", {"legs": [{"sz": 0.1}]}))
check("an unknown event type is rejected",
      raises(LedgerError, L.append, "Trade", {"x": "1"}))
check("rejections wrote nothing", verify(P)[1] == 5)

lines = open(P, "rb").read().splitlines(keepends=True)


def attack(name, mutate, expect):
    bad = os.path.join(TMP, "attacked.jsonl")
    with open(bad, "wb") as f:
        f.writelines(mutate(list(lines)))
    ok, _, _, why = verify(bad)
    check(f"{name} -> detected: {why}", (not ok) and expect in (why or ""), why)


def edit_line(i, fn):
    def m(ls):
        ev = json.loads(ls[i])
        fn(ev)
        ls[i] = canonical(ev) + b"\n"
        return ls
    return m


def rehash_line(i, fn):
    def m(ls):
        ev = json.loads(ls[i])
        fn(ev)
        ev["hash"] = event_hash(ev)           # a forger who knows the scheme
        ls[i] = canonical(ev) + b"\n"
        return ls
    return m


print("── attacks ──")
attack("losing exit price edited", edit_line(3, lambda e: e["data"].update(px="2400.0")), "line 4: content")
attack("edited AND re-hashed (forger knows the scheme)",
       rehash_line(3, lambda e: e["data"].update(px="2400.0")), "line 5: prev hash")
attack("a losing trade's event deleted", lambda ls: ls[:2] + ls[3:], "line 3: seq")
attack("two events swapped", lambda ls: [ls[0], ls[2], ls[1]] + ls[3:], "line 2: seq")
# Tail truncation is the one edit a hash chain CANNOT catch by itself: the
# shorter chain is internally valid. Only an externally published head
# exposes it -- which is why the head goes out daily (channel + timestamp).
_cut = os.path.join(TMP, "truncated.jsonl")
with open(_cut, "wb") as f:
    f.writelines(lines[:-1])
_ok, _n, _head, _ = verify(_cut)
check("tail truncation: chain still self-consistent (a known limit, not a bug)",
      _ok and _n == 4)
check("... but its head no longer matches the published one", _head != head)
check("... and the published head is nowhere in the truncated file",
      head.encode() not in open(_cut, "rb").read())
attack("number re-typed as float in a re-encoded line",
       lambda ls: ls[:2] + [ls[2].replace(b'"px":"2509.6"', b'"px":2509.6')] + ls[3:], "line 3")
attack("pretty-printed / re-encoded line",
       lambda ls: [ls[0].replace(b'","', b'", "', 1)] + ls[1:], "line 1: not canonical")

print("── torn write (crash mid-line) ──")
with open(P, "ab") as f:
    f.write(b'{"seq":5,"ts":6,"type":"Fill","da')
check("verify refuses a torn tail", "torn" in (verify(P)[3] or ""))
moved = L.repair()
sides = [x for x in os.listdir(TMP) if ".torn-" in x]
check("repair moved the torn bytes aside, not deleted", moved > 0 and len(sides) == 1)
check("the side file holds exactly the torn bytes",
      open(os.path.join(TMP, sides[0]), "rb").read().startswith(b'{"seq":5'))
check("chain verifies again after repair", verify(P)[0])
L.append("Note", {"text": "after repair"}, ts=7)
check("appends continue the chain at seq 5", verify(P)[:2] == (True, 6))


def _writer(path, k):
    lg = Ledger(path)
    for i in range(25):
        lg.append("Note", {"w": str(k), "i": str(i)})


print("── concurrent writers ──")
P2 = os.path.join(TMP, "concurrent.jsonl")
Ledger(P2).append("Genesis", {"mode": "test"}, ts=1)
procs = [multiprocessing.Process(target=_writer, args=(P2, k)) for k in range(4)]
for p in procs:
    p.start()
for p in procs:
    p.join(60)
ok, n, _, why = verify(P2)
check("4 processes x 25 appends: chain intact, nothing lost (101 events)",
      ok and n == 101, (ok, n, why))

shutil.rmtree(TMP)
print(f"\ntest_ledger: {passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
