"""Recompress finished recorder hours from gzip to xz (~58% of the size).

Run hourly (systemd timer). Safe to run at any time, any number of times, and
to kill at any point: every state it can leave on disk is recognised and
finished on the next run.

Per hour file  H = <channel>_HH.jsonl  the states are:
  H.gz              recorder output, maybe still being appended to
  H.xz              compacted
  H.xz + H.gz       late rows (the server replays recent trades on every
                    reconnect, and they belong to their OWN hour) -> merge
  H.xz.part + H.gz  crashed before the .gz was removed -> discard .part, redo
  H.xz.part alone   crashed after the .gz was removed; .part was verified
                    before that removal, so it is the truth -> rename

Order inside one compaction (each step durable before the next):
  1. write H.xz.part = old H.xz rows + H.gz rows, fsync
  2. verify: .part decompresses to exactly that many rows
  3. unlink H.gz            (under the same lock the recorder appends with)
  4. rename H.xz.part -> H.xz  (atomic)

Rows are never deduplicated here; readers dedupe trades by (coin, id).
"""
import calendar
import fcntl
import glob
import gzip
import lzma
import os
import re
import sys
import time

DATA_DIR = os.environ.get("GETSIGNAL_DATA", "/srv/getsignal-data/hl")
SETTLE_S = 300      # a .gz untouched this long, and from a finished hour
_NAME = re.compile(r"_(\d{2})\.jsonl\.gz$")


def _hour_finished(path, now):
    """True when the file's hour (from dir date + name) ended SETTLE_S ago."""
    m = _NAME.search(path)
    day = os.path.basename(os.path.dirname(path))
    try:
        start = calendar.timegm(time.strptime(f"{day} {m.group(1)}", "%Y-%m-%d %H"))  # dirs are UTC
    except (AttributeError, ValueError):
        return False            # not a recorder file; never touch it
    return now >= start + 3600 + SETTLE_S


def _rows(blob):
    return blob.count(b"\n")


def _fsync_dir(d):
    fd = os.open(d, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def recover(xz):
    """Finish an interrupted compaction for hour file `xz` (the .xz path)."""
    part, gz = xz + ".part", xz[:-3] + ".gz"
    if os.path.exists(part):
        if os.path.exists(gz):
            os.unlink(part)             # crashed before step 3: redo later
        else:
            os.replace(part, xz)        # crashed after step 3: .part is complete
            _fsync_dir(os.path.dirname(xz))
            return "recovered"
    return None


def compact_one(gz, now=None):
    now = time.time() if now is None else now
    if not _hour_finished(gz, now) or now - os.path.getmtime(gz) < SETTLE_S:
        return "skip"
    xz = gz[:-3] + ".xz"
    part = xz + ".part"
    recover(xz)
    fd = os.open(gz, os.O_RDWR)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)   # recorder cannot append while we work
        if not os.path.exists(gz) or os.stat(gz).st_ino != os.fstat(fd).st_ino:
            return "raced"               # replaced under us; next run handles it
        with gzip.open(gz) as f:
            new = f.read()
        old = b""
        if os.path.exists(xz):
            with lzma.open(xz) as f:
                old = f.read()
        merged = old + new
        with open(part, "wb") as f:
            f.write(lzma.compress(merged, preset=6))
            f.flush()
            os.fsync(f.fileno())
        with lzma.open(part) as f:
            got = _rows(f.read())
        if got != _rows(merged):
            os.unlink(part)
            raise RuntimeError(f"{part}: verify failed ({got} != {_rows(merged)} rows)")
        os.unlink(gz)
        os.replace(part, xz)
        _fsync_dir(os.path.dirname(xz))
        return "merged" if old else "compacted"
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def run(data_dir=DATA_DIR, now=None):
    counts = {}
    for part in glob.glob(os.path.join(data_dir, "*", "*", "*.jsonl.xz.part")):
        r = recover(part[:-5])
        if r:
            counts[r] = counts.get(r, 0) + 1
    for gz in sorted(glob.glob(os.path.join(data_dir, "*", "*", "*.jsonl.gz"))):
        try:
            r = compact_one(gz, now)
        except Exception as e:           # one bad file must not stop the rest
            print(f"ERROR {gz}: {type(e).__name__}: {e}", file=sys.stderr)
            r = "error"
        counts[r] = counts.get(r, 0) + 1
    return counts


if __name__ == "__main__":
    c = run()
    print(" ".join(f"{k}={v}" for k, v in sorted(c.items())) or "nothing to do")
    sys.exit(1 if c.get("error") else 0)
