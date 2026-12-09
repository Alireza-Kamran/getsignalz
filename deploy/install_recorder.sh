#!/bin/sh
# Install or update the recorder + hourly compaction. Run as root from the repo root.
set -e
id getsignal >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin getsignal
install -d -m 755 /opt/getsignal
install -m 644 getsignal/recorder.py getsignal/compact.py /opt/getsignal/
install -d -o getsignal -g getsignal -m 750 /srv/getsignal-data /srv/getsignal-data/hl
install -m 644 deploy/getsignal-recorder.service deploy/getsignal-compact.service \
               deploy/getsignal-compact.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable getsignal-recorder.service >/dev/null
systemctl enable --now getsignal-compact.timer >/dev/null
systemctl restart getsignal-recorder.service
systemctl --no-pager --lines=0 status getsignal-recorder.service | head -3
systemctl list-timers getsignal-compact.timer --no-pager | head -2
