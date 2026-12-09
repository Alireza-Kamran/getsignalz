"""Owner DM from systemd: failures of the GetSignal services, daily paper report.

    notify.py failed <unit>     # OnFailure=getsignal-notify@%n.service
    notify.py paper-report      # getsignal-paper-report.timer

Runs under DynamicUser with ONLY TELEGRAM_TOKEN and TELEGRAM_OWNER_ID in its
environment (/etc/getsignal/notify.env), never the trading key. Stdlib-only
for the send, so an alert still goes out when the app code is what broke.
The token is never printed: errors report the HTTP status only.
"""
import html
import json
import os
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

LIMIT = 4000


def send(text):
    token, owner = os.environ.get("TELEGRAM_TOKEN"), os.environ.get("TELEGRAM_OWNER_ID")
    if not token or not owner:
        print("notify: TELEGRAM_TOKEN / TELEGRAM_OWNER_ID not set", file=sys.stderr)
        return False
    if len(text) > LIMIT:
        text = text[:LIMIT - 20] + "\n…(cut)"
    body = urllib.parse.urlencode({"chat_id": owner, "text": text, "parse_mode": "HTML",
                                   "disable_web_page_preview": "true"}).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=body)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            ok = json.load(r).get("ok", False)
    except urllib.error.HTTPError as e:
        print(f"notify: telegram HTTP {e.code}", file=sys.stderr)
        return False
    except (urllib.error.URLError, OSError, ValueError) as e:
        print(f"notify: send failed ({type(e).__name__})", file=sys.stderr)
        return False
    print("notify: sent" if ok else "notify: telegram said not ok")
    return ok


def failed_text(unit):
    try:
        tail = subprocess.run(["journalctl", "-u", unit, "-n", "25", "--no-pager", "-o", "cat"],
                              capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError) as e:
        tail = f"(journal unreadable: {type(e).__name__})"
    return (f"⚠️ <b>{html.escape(unit)}</b> failed\n\n"
            f"<pre>{html.escape(tail[-3000:])}</pre>")


def main(argv):
    if len(argv) == 3 and argv[1] == "failed":
        return 0 if send(failed_text(argv[2])) else 1
    if len(argv) == 2 and argv[1] == "paper-report":
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        from getsignal.paper import report
        return 0 if send(report.main()) else 1
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
