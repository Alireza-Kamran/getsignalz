import glob, os, subprocess, sys
ROOT = os.path.dirname(os.path.abspath(__file__))
import shutil

# AUDIT suites assert properties of the LIVE data (the journal, real fills),
# not of the code. They run on the server and are reported, but never gate a
# change: on 2026-12-09 test_stop_fill "failed" because real testnet stops
# fill -0.97R worse than modelled -- a true finding about testnet, not a bug.
AUDIT = {
    "test_signal_join.py": "asserts on the live journal's report text",
    "test_stop_fill.py": "asserts real stop fills are unbiased (they are not on testnet)",
}
CI = "--ci" in sys.argv

if CI:
    # a clean checkout has no live state or journal (both gitignored); tests
    # that read them get frozen samples (fixtures/, snapshot of 2026-12-09)
    for live_name, sample in (("state.json", "state.sample.json"),
                              ("journal.json", "journal.sample.json")):
        if not os.path.exists(os.path.join(ROOT, live_name)):
            shutil.copy(os.path.join(ROOT, "fixtures", sample),
                        os.path.join(ROOT, live_name))

fails = []
for t in sorted(glob.glob(os.path.join(ROOT, "test_*.py"))):
    if CI and os.path.basename(t) in AUDIT:
        print(f"skip {os.path.basename(t):28s} audit: {AUDIT[os.path.basename(t)]}")
        continue
    p = subprocess.run([sys.executable, t], capture_output=True, text=True,
                       cwd=ROOT, timeout=600)
    last = [l for l in (p.stdout + p.stderr).strip().splitlines() if l.strip()]
    tail = last[-1][:90] if last else "(no output)"
    flag = "ok " if p.returncode == 0 else "FAIL"
    if p.returncode != 0:
        fails.append(t)
    print(f"{flag} {t.split('/')[-1]:28s} {tail}")
print(f"\n{len(fails)} failing suite(s)")
for f in fails:
    print("  ", f)
sys.exit(1 if fails else 0)
