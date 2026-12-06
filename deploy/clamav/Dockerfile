# syntax=docker/dockerfile:1
# Нативный multi-arch образ ClamAV (linux/arm64 и linux/amd64) с clamd и freshclam.
FROM alpine:3.21

RUN apk add --no-cache clamav clamav-daemon clamav-libunrar netcat-openbsd \
    && mkdir -p /run/clamav /var/lib/clamav \
    && chown -R clamav:clamav /run/clamav /var/lib/clamav

COPY clamd.conf /etc/clamav/clamd.conf
COPY entrypoint.sh /usr/local/bin/clamav-entrypoint.sh
RUN chmod 755 /usr/local/bin/clamav-entrypoint.sh

EXPOSE 3310

ENTRYPOINT ["/usr/local/bin/clamav-entrypoint.sh"]
