#!/bin/bash
# Install / update the paper engine, its report and the failure alerts.
# Idempotent. Run as root from the repo. Does NOT write Genesis: that is a
# separate, deliberate step (see README of getsignal/paper):
#   runuser -u getsignal -- env GETSIGNAL_PAPER=/srv/getsignal-data/paper \
#       LAB_CACHE=/srv/getsignal-data/labcache \
#       /opt/bots-venv/bin/python -I /opt/getsignal/app/paper_run.py --genesis
set -euo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
APP=/opt/getsignal/app
DATA=/srv/getsignal-data

id getsignal >/dev/null            # created by install_recorder.sh
# Genesis and every run record the commit: it must exist and match the files.
if ! git -C "$REPO" diff --quiet HEAD -- getsignal lab/__init__.py lab/data.py \
        lab/metrics.py lab/strats deploy; then
    echo "uncommitted engine code -- commit first (the ledger records the commit)" >&2
    exit 1
fi

install -d -m 755 "$APP" "$APP/getsignal" "$APP/getsignal/paper" "$APP/lab" "$APP/lab/strats"
install -m 644 "$REPO"/getsignal/__init__.py "$REPO"/getsignal/ledger.py \
               "$REPO"/getsignal/notify.py "$APP/getsignal/"
install -m 644 "$REPO"/getsignal/paper/*.py "$APP/getsignal/paper/"
install -m 644 "$REPO"/lab/__init__.py "$REPO"/lab/data.py "$REPO"/lab/metrics.py "$APP/lab/"
install -m 644 "$REPO"/lab/strats/__init__.py "$REPO"/lab/strats/flow.py "$APP/lab/strats/"
install -m 644 "$REPO"/deploy/paper_run.py "$APP/"
git -C "$REPO" rev-parse HEAD > "$APP/BUILD"

# The service keeps its own copy of the research cache: it never writes
# into the repo, and the lab's cache is never changed by live use.
if [ ! -d "$DATA/labcache" ]; then
    cp -a "$REPO/lab/cache" "$DATA/labcache"
fi
chown -R getsignal:getsignal "$DATA/labcache"
install -d -m 750 -o getsignal -g getsignal "$DATA/paper"

# Alerts get ONLY the Telegram token and owner id, never the trading key.
( umask 077
  grep -E '^(TELEGRAM_TOKEN|TELEGRAM_OWNER_ID)=' /etc/getsignal/secrets.env \
      > /etc/getsignal/notify.env.new
  mv /etc/getsignal/notify.env.new /etc/getsignal/notify.env )
[ "$(grep -c . /etc/getsignal/notify.env)" = 2 ] || { echo "notify.env incomplete" >&2; exit 1; }

for u in getsignal-paper.service getsignal-paper.timer getsignal-notify@.service \
         getsignal-paper-report.service getsignal-paper-report.timer \
         getsignal-recorder.service getsignal-compact.service; do
    install -m 644 "$REPO/deploy/$u" /etc/systemd/system/
done
systemctl daemon-reload
systemctl enable --now getsignal-paper.timer getsignal-paper-report.timer
echo "installed $(cat "$APP/BUILD")"
systemctl list-timers 'getsignal-*' --no-pager
