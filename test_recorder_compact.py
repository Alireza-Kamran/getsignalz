"""Recorder storage + hourly compaction: every on-disk state, every race.

The recorded order flow cannot be re-downloaded, so the storage path is held
to the standard of a ledger: no state a crash can leave may lose or corrupt a
row, and the compactor must never eat rows the recorder is still writing.
"""
import os
ROOT = os.path.dirname(os.path.abspath(__file__))
import calendar
import gzip
import lzma
import shutil
import sys
import tempfile
import threading
import time

sys.path.insert(0, ROOT)
from getsignal import compact, recorder

passed = failed = 0


def check(name, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
        print(f"  PASS  {name}")
    else:
        failed += 1
        print(f"  FAIL  {name}  {detail}")


TMP = tempfile.mkdtemp(prefix="getsignal-compact-")
DAY = "2026-12-01"
H_START = calendar.timegm(time.strptime(f"{DAY} 05", "%Y-%m-%d %H"))
LATER = H_START + 3 * 3600          # "now": hour 05 long finished


def hour_path(ch="trade", hh="05", ext="gz"):
    d = os.path.join(TMP, ch, DAY)
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, f"{ch}_{hh}.jsonl.{ext}")


def write_rows(path, n, tag):
    blob = "".join(f'{{"t":{i},"id":"{tag}{i}"}}\n' for i in range(n)).encode()
    recorder.append_locked(path, gzip.compress(blob))
    old = LATER - 3600
    os.utime(path, (old, old))       # settled


def xz_rows(path):
    with lzma.open(path) as f:
        return f.read().count(b"\n")


print("── a finished, settled hour is compacted ──")
gz = hour_path()
write_rows(gz, 30, "a")
write_rows(gz, 20, "b")              # two gzip members, as the recorder writes
r = compact.compact_one(gz, now=LATER)
xz = gz[:-3] + ".xz"
check("result is 'compacted'", r == "compacted", r)
check(".gz removed", not os.path.exists(gz))
check("every row survives (50)", xz_rows(xz) == 50, xz_rows(xz))
check("no .part left behind", not os.path.exists(xz + ".part"))

print("── the current hour is never touched ──")
cur = hour_path(hh="07")
write_rows(cur, 5, "c")
check("hour 07 at 07:xx is skipped",
      compact.compact_one(cur, now=H_START + 2 * 3600 + 600) == "skip")
check("an hour just ended but inside the settle window is skipped",
      compact.compact_one(cur, now=H_START + 3 * 3600 + 60) == "skip")
fresh = hour_path(hh="04")
write_rows(fresh, 5, "d")
os.utime(fresh, (LATER - 10, LATER - 10))
check("a finished hour still being appended to (fresh mtime) is skipped",
      compact.compact_one(fresh, now=LATER) == "skip")

print("── late replayed rows are MERGED, not lost and not overwritten ──")
write_rows(gz, 7, "late")            # recorder recreates hour 05 after a reconnect
r = compact.compact_one(gz, now=LATER)
check("result is 'merged'", r == "merged", r)
check("old 50 + late 7 rows = 57", xz_rows(xz) == 57, xz_rows(xz))

print("── crash before the .gz was removed: .part discarded, work redone ──")
write_rows(gz, 3, "e")
with open(xz + ".part", "wb") as f:
    f.write(b"half-written garbage")
r = compact.compact_one(gz, now=LATER)
check("redo merges cleanly", r == "merged" and xz_rows(xz) == 60, (r, xz_rows(xz)))
check("garbage .part gone", not os.path.exists(xz + ".part"))

print("── crash after the .gz was removed: verified .part is the truth ──")
shutil.copy(xz, xz + ".part")
with lzma.open(xz + ".part", "rb") as f:
    full = f.read()
with open(xz + ".part", "wb") as f:
    f.write(lzma.compress(full + b'{"t":1,"id":"z"}\n'))
c = compact.run(TMP, now=LATER)
check("run() reports the recovery", c.get("recovered") == 1, c)
check(".part promoted to .xz (61 rows)", xz_rows(xz) == 61, xz_rows(xz))

print("── the writer never writes into an unlinked inode ──")
race = hour_path(hh="03")
write_rows(race, 4, "r")
fd = os.open(race, os.O_RDWR)
import fcntl
fcntl.flock(fd, fcntl.LOCK_EX)       # compactor holds the lock ...
t = threading.Thread(target=recorder.append_locked,
                     args=(race, gzip.compress(b'{"t":9,"id":"late"}\n')))
t.start()
time.sleep(0.3)                      # ... the writer is now blocked on it
os.unlink(race)                      # compactor removes the file
fcntl.flock(fd, fcntl.LOCK_UN)
os.close(fd)
t.join(5)
check("writer finished", not t.is_alive())
check("writer reopened the PATH: row is on disk, not in the orphan",
      os.path.exists(race) and gzip.open(race).read().count(b"\n") == 1)
os.utime(race, (LATER - 3600, LATER - 3600))   # written at wall-clock time; settle it

print("── foreign and broken files ──")
other = os.path.join(TMP, "trade", DAY, "notes.jsonl.gz")
with open(other, "wb") as f:
    f.write(gzip.compress(b"x\n"))
os.utime(other, (LATER - 3600, LATER - 3600))
bad = hour_path(hh="01")
with open(bad, "wb") as f:
    f.write(b"not gzip at all")
os.utime(bad, (LATER - 3600, LATER - 3600))
import contextlib, io
_err = io.StringIO()
with contextlib.redirect_stderr(_err):     # the corrupt file's error is EXPECTED
    c = compact.run(TMP, now=LATER)
check("the error names the file and the cause",
      "trade_01.jsonl.gz" in _err.getvalue() and "BadGzipFile" in _err.getvalue(),
      _err.getvalue())
check("a file not named like the recorder's is never compacted",
      os.path.exists(other) and not os.path.exists(other[:-3] + ".xz"))
check("a corrupt .gz is reported as an error", c.get("error") == 1, c)
check("the corrupt .gz is left in place for a human", os.path.exists(bad))
check("one bad file does not stop the others (hour 03 compacted)",
      os.path.exists(hour_path(hh="03", ext="xz")))

shutil.rmtree(TMP)
print(f"\ntest_recorder_compact: {passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
