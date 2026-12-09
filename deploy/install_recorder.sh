#!/bin/sh
# Install or update the recorder. Run as root from the repo root.
set -e
id getsignal >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin getsignal
install -d -m 755 /opt/getsignal
install -m 644 getsignal/recorder.py /opt/getsignal/recorder.py
install -d -o getsignal -g getsignal -m 750 /srv/getsignal-data /srv/getsignal-data/hl
install -m 644 deploy/getsignal-recorder.service /etc/systemd/system/getsignal-recorder.service
systemctl daemon-reload
systemctl enable getsignal-recorder.service >/dev/null
systemctl restart getsignal-recorder.service
systemctl --no-pager --lines=0 status getsignal-recorder.service | head -3
