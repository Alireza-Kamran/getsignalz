"""Hyperliquid MAINNET market-data recorder.

Records, for every coin in the research universe:
  * every public trade (price, size, side, trade id, BUYER AND SELLER address)
  * every L2 book update, top LEVELS levels per side

Why: the lab has only candles and daily positioning. Order-flow and
microstructure ideas (lab families G/M, Quant Circle posts #69/#74) need tick
data that cannot be bought later for Hyperliquid. Every day not recorded is
lost for good. Public data only -- no keys, runs as an unprivileged user.

Storage: <DATA_DIR>/<channel>/YYYY-MM-DD/<channel>_HH.jsonl.gz
  Each flush (every FLUSH_S seconds) appends ONE complete gzip member, so a
  crash loses at most FLUSH_S seconds and never corrupts earlier data.
  Python's gzip module reads multi-member files transparently.
  Finished hours are recompressed to <channel>_HH.jsonl.xz by compact.py
  (~58% of the gzip size). Readers must accept both suffixes, and an hour
  may briefly have both (late replayed rows not yet merged).

Rows (compact keys):
  book   {"t": ms, "c": coin, "b": [[px, sz, n], ...], "a": [[px, sz, n], ...]}
  trade  {"t": ms, "c": coin, "s": "B"|"A", "p": px, "z": sz, "id": tid,
          "u": [buyer, seller]}
  gap    {"t0": ms, "t1": ms, "why": str}   -- connection gaps, never hidden

Health: <DATA_DIR>/health.json every minute (last message age per channel,
counts, reconnects). Anything reading this data must check gaps first.

Readers must DEDUPLICATE trades by (coin, id): on every (re)subscribe the
server replays the most recent trades, so rows repeat around reconnects.

Measured 2026-12-09 (20 coins): ~1.8 book rows/s at 120 B, ~13 trades/s at
37 B -> about 60 MB/day, 1.8 GB/month.
"""
import fcntl
import gzip
import json
import os
import signal
import sys
import time

import websocket

WS_URL = os.environ.get("HL_WS_URL", "wss://api.hyperliquid.xyz/ws")
DATA_DIR = os.environ.get("GETSIGNAL_DATA", "/srv/getsignal-data/hl")
COINS = os.environ.get(
    "RECORDER_COINS",
    "BTC,ETH,SOL,AVAX,SUI,DOGE,BNB,AAVE,ARB,ADA,WLD,TIA,INJ,NEAR,APT,OP,ATOM,"
    "XLM,FIL,LDO").split(",")
LEVELS = 10
FLUSH_S = 60
PING_S = 30           # server drops idle sockets after 60 s
RECV_TIMEOUT_S = 75   # nothing at all for this long -> reconnect
HEALTH_S = 60

_stop = False


def _now_ms():
    return int(time.time() * 1000)


def _path(channel, ts_ms):
    tm = time.gmtime(ts_ms / 1000)
    day = time.strftime("%Y-%m-%d", tm)
    d = os.path.join(DATA_DIR, channel, day)
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, f"{channel}_{tm.tm_hour:02d}.jsonl.gz")


class Buffer:
    """Rows grouped by target file; flushed as one gzip member per file."""

    def __init__(self):
        self.rows = {}
        self.last_flush = time.time()

    def add(self, channel, ts_ms, row):
        self.rows.setdefault(_path(channel, ts_ms), []).append(row)

    def flush(self):
        for path, rows in self.rows.items():
            if not rows:
                continue
            data = ("\n".join(json.dumps(r, separators=(",", ":")) for r in rows)
                    + "\n").encode()
            append_locked(path, gzip.compress(data, compresslevel=6))
        self.rows = {}
        self.last_flush = time.time()


def append_locked(path, blob):
    """Append under an exclusive lock, to the file that is AT `path` now.

    compact.py may read, merge and unlink an hour file. A writer that opened
    it before the unlink would write into the orphaned inode and the rows
    would vanish without a trace. So: lock, then check that the path still
    names the inode we hold; if not, reopen (creating a fresh file that the
    next compaction merges).
    """
    while True:
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            same = os.stat(path).st_ino == os.fstat(fd).st_ino
        except FileNotFoundError:
            same = False
        if same:
            break
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)
    try:
        os.write(fd, blob)
        os.fsync(fd)
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


class Stats:
    def __init__(self):
        self.count = {"book": 0, "trade": 0}
        self.last = {"book": 0, "trade": 0}
        self.reconnects = 0
        self.connected_since = None
        self.started = _now_ms()

    def write(self):
        now = _now_ms()
        h = {
            "now": now,
            "started": self.started,
            "connected": self.connected_since is not None,
            "connected_since": self.connected_since,
            "reconnects": self.reconnects,
            "count": self.count,
            "last_msg_age_s": {k: (round((now - v) / 1000, 1) if v else None)
                               for k, v in self.last.items()},
            "coins": COINS,
        }
        tmp = os.path.join(DATA_DIR, ".health.json.tmp")
        with open(tmp, "w") as f:
            json.dump(h, f)
        os.replace(tmp, os.path.join(DATA_DIR, "health.json"))


def _book_row(d):
    bids, asks = d["levels"]
    lv = lambda side: [[x["px"], x["sz"], x["n"]] for x in side[:LEVELS]]
    return {"t": d["time"], "c": d["coin"], "b": lv(bids), "a": lv(asks)}


def _trade_row(x):
    return {"t": x["time"], "c": x["coin"], "s": x["side"], "p": x["px"],
            "z": x["sz"], "id": x["tid"], "u": x.get("users")}


def run_once(buf, stats):
    """One connection lifetime. Returns normally on any disconnect."""
    ws = websocket.create_connection(WS_URL, timeout=RECV_TIMEOUT_S)
    try:
        for c in COINS:
            for typ in ("trades", "l2Book"):
                ws.send(json.dumps({"method": "subscribe",
                                    "subscription": {"type": typ, "coin": c}}))
        stats.connected_since = _now_ms()
        last_ping = last_health = time.time()
        while not _stop:
            now = time.time()
            if now - last_ping >= PING_S:
                ws.send(json.dumps({"method": "ping"}))
                last_ping = now
            if now - buf.last_flush >= FLUSH_S:
                buf.flush()
            if now - last_health >= HEALTH_S:
                stats.write()
                last_health = now
            raw = ws.recv()
            if not raw:
                # websocket-client returns "" on a close frame: a disconnect,
                # not a parse error. Name it so the gap row says what happened.
                raise ConnectionError("server closed the socket")
            try:
                msg = json.loads(raw)
            except ValueError:
                continue        # a plain-text notice; never worth a reconnect
            ch = msg.get("channel")
            if ch == "l2Book":
                row = _book_row(msg["data"])
                buf.add("book", row["t"], row)
                stats.count["book"] += 1
                stats.last["book"] = _now_ms()
            elif ch == "trades":
                for x in msg["data"]:
                    row = _trade_row(x)
                    buf.add("trade", row["t"], row)
                    stats.count["trade"] += 1
                stats.last["trade"] = _now_ms()
    finally:
        stats.connected_since = None
        try:
            ws.close()
        except Exception:
            pass


def main():
    global _stop

    def _handle(sig, _frm):
        global _stop
        _stop = True
    signal.signal(signal.SIGTERM, _handle)
    signal.signal(signal.SIGINT, _handle)

    os.makedirs(DATA_DIR, exist_ok=True)
    buf, stats = Buffer(), Stats()
    backoff = 1
    while not _stop:
        t0 = _now_ms()
        why = "stopped"
        try:
            run_once(buf, stats)
        except Exception as e:  # any network/protocol failure -> reconnect
            why = f"{type(e).__name__}: {e}"[:200]
        buf.flush()
        if _stop:
            break
        t1 = _now_ms()
        stats.reconnects += 1
        buf.add("gap", t1, {"t0": stats.last["trade"] or t0, "t1": t1, "why": why})
        buf.flush()
        stats.write()
        print(f"disconnected ({why}); reconnecting in {backoff}s", file=sys.stderr, flush=True)
        time.sleep(backoff)
        backoff = min(backoff * 2, 60) if (_now_ms() - t0) < 120_000 else 1
    buf.flush()
    stats.write()


if __name__ == "__main__":
    main()
