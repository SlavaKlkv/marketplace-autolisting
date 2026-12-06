#!/bin/sh
# Инициализация антивирусных баз при первом запуске, фоновый freshclam и запуск clamd.
set -eu

if [ ! -f /var/lib/clamav/main.cvd ] && [ ! -f /var/lib/clamav/main.cld ]; then
  echo "Первичная загрузка сигнатур ClamAV (freshclam)..."
  freshclam --stdout
fi

freshclam -d -c 4
exec clamd --config-file=/etc/clamav/clamd.conf
