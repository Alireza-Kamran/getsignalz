"""Append-only, hash-chained event ledger: the single source of the statement.

Every economically meaningful event (signal, order, fill, stop move, funding,
close, cash flow, NAV mark) is one JSON line:

    {"seq": 7, "ts": 1796790000000, "type": "Fill", "data": {...},
     "prev": "<hash of seq 6>", "hash": "<sha256 of this line minus 'hash'>"}

Anyone holding the file can recompute every hash (verify()). Publishing the
latest hash ("chain head") each day commits us to the whole history before
it: changing, removing or reordering any past event changes every later hash.

Rules that keep the hashes reproducible in ANY language:
  * canonical JSON: sorted keys, no spaces, UTF-8
  * no floats anywhere in an event. Prices, sizes, fees, PnL are decimal
    STRINGS ("2509.6"), exactly as Hyperliquid sends them; counts and
    timestamps are ints. A float is rejected at append time.

Crash safety: append() returns only after fsync. A torn last line (crash in
the middle of a write) is never silently dropped: repair() moves its bytes
to <ledger>.torn-<ts> and the chain continues from the last whole event.
"""
import fcntl
import hashlib
import json
import os
import time

GENESIS_PREV = "0" * 64

EVENT_TYPES = frozenset({
    "Genesis",          # first event: venue, mode (paper/testnet/live), start NAV
    "SignalEmitted",    # strategy decision, before any order
    "OrderSubmitted",   # what we asked the venue for
    "Fill",             # what the venue did: oid, tid, px, sz, fee
    "StopMoved",        # protective stop placed / ratcheted
    "FundingPaid",      # hourly funding (signed decimal string)
    "PositionClosed",   # summary of a round trip, derived from its fills
    "CashFlow",         # deposit / withdrawal (needed for time-weighted return)
    "NavMark",          # daily 00:00 UTC mark-to-market
    "Note",             # operator annotation (incident, config change)
})


class LedgerError(Exception):
    pass


def _no_floats(x, path="data"):
    if isinstance(x, float):
        raise TypeError(f"{path} is a float ({x!r}); use a decimal string")
    if isinstance(x, dict):
        for k, v in x.items():
            if not isinstance(k, str):
                raise TypeError(f"{path} has a non-string key {k!r}")
            _no_floats(v, f"{path}.{k}")
    elif isinstance(x, (list, tuple)):
        for i, v in enumerate(x):
            _no_floats(v, f"{path}[{i}]")


def canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def event_hash(ev: dict) -> str:
    body = {k: v for k, v in ev.items() if k != "hash"}
    return hashlib.sha256(canonical(body)).hexdigest()


def _last_whole_line(f):
    """(last complete line bytes or None, offset just after it) -- reads backwards."""
    f.seek(0, os.SEEK_END)
    end = f.tell()
    if end == 0:
        return None, 0
    pos, chunk, buf = end, 4096, b""
    while pos > 0:
        step = min(chunk, pos)
        pos -= step
        f.seek(pos)
        buf = f.read(step) + buf
        nl = buf.rfind(b"\n")
        if nl == -1:
            continue
        good_end = pos + nl + 1            # everything after this is torn
        prev_nl = buf.rfind(b"\n", 0, nl)
        if prev_nl != -1 or pos == 0:
            return buf[prev_nl + 1:nl], good_end
    return None, 0                         # no newline at all: whole file torn


class Ledger:
    def __init__(self, path):
        self.path = path

    # ── writing ────────────────────────────────────────────────────────
    def repair(self):
        """Move a torn tail aside (never delete it). Returns its size."""
        if not os.path.exists(self.path):
            return 0
        with open(self.path, "r+b") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            _, good_end = _last_whole_line(f)
            f.seek(0, os.SEEK_END)
            end = f.tell()
            if end == good_end:
                return 0
            f.seek(good_end)
            torn = f.read()
            side = f"{self.path}.torn-{int(time.time() * 1000)}"
            with open(side, "wb") as s:
                s.write(torn)
                s.flush()
                os.fsync(s.fileno())
            f.truncate(good_end)
            f.flush()
            os.fsync(f.fileno())
            return len(torn)

    def append(self, type_, data, ts=None):
        if type_ not in EVENT_TYPES:
            raise LedgerError(f"unknown event type {type_!r}")
        if not isinstance(data, dict):
            raise LedgerError("data must be a dict")
        _no_floats(data)
        ts = int(time.time() * 1000) if ts is None else ts
        if not isinstance(ts, int):
            raise TypeError("ts must be int milliseconds")
        self.repair()
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT | os.O_APPEND, 0o640)
        with os.fdopen(fd, "r+b") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            last, _ = _last_whole_line(f)
            if last is None:
                if type_ != "Genesis":
                    raise LedgerError("the first event must be Genesis")
                seq, prev = 0, GENESIS_PREV
            else:
                tail = json.loads(last)
                seq, prev = tail["seq"] + 1, tail["hash"]
            ev = {"seq": seq, "ts": ts, "type": type_, "data": data, "prev": prev}
            ev["hash"] = event_hash(ev)
            f.write(canonical(ev) + b"\n")
            f.flush()
            os.fsync(f.fileno())
        return ev

    # ── reading ────────────────────────────────────────────────────────
    def events(self):
        if not os.path.exists(self.path):
            return
        with open(self.path, "rb") as f:
            for line in f:
                if line.endswith(b"\n"):
                    yield json.loads(line)

    def head(self):
        last = None
        for last in self.events():
            pass
        return None if last is None else (last["seq"], last["hash"])


def verify(path):
    """Recompute the chain. Returns (ok, n_events, head_hash, problem or None).

    Stops at the FIRST problem and names its line: a broken chain means
    nothing after that point can be trusted, so counting further would only
    blur where the break is.
    """
    prev, n, head = GENESIS_PREV, 0, None
    if not os.path.exists(path):
        return False, 0, None, "no ledger file"
    with open(path, "rb") as f:
        for lineno, line in enumerate(f, 1):
            if not line.endswith(b"\n"):
                return False, n, head, f"line {lineno}: torn (no newline); run repair()"
            try:
                ev = json.loads(line)
            except ValueError:
                return False, n, head, f"line {lineno}: not JSON"
            if canonical(ev) + b"\n" != line:
                return False, n, head, f"line {lineno}: not canonical (re-encoded?)"
            if ev.get("seq") != n:
                return False, n, head, f"line {lineno}: seq {ev.get('seq')} != {n} (line missing or reordered)"
            if ev.get("prev") != prev:
                return False, n, head, f"line {lineno}: prev hash does not match line {lineno - 1}"
            if event_hash(ev) != ev.get("hash"):
                return False, n, head, f"line {lineno}: content does not match its hash (edited)"
            if n == 0 and ev.get("type") != "Genesis":
                return False, n, head, "line 1: first event is not Genesis"
            try:
                _no_floats(ev.get("data"))
            except TypeError as e:
                return False, n, head, f"line {lineno}: {e}"
            prev = head = ev["hash"]
            n += 1
    if n == 0:
        return False, 0, None, "empty ledger"
    return True, n, head, None
