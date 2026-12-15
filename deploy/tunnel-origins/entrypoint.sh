#!/bin/sh
set -eu

# Порты LISTEN должны совпадать с Public Hostname → Service в Cloudflare Zero Trust.
APP_ORIGIN="${TUNNEL_APP_ORIGIN:-frontend:5173}"
S3_ORIGIN="${TUNNEL_S3_ORIGIN:-s3:9000}"

socat TCP-LISTEN:5173,bind=127.0.0.1,fork,reuseaddr "TCP:${APP_ORIGIN}" &
socat TCP-LISTEN:9000,bind=127.0.0.1,fork,reuseaddr "TCP:${S3_ORIGIN}" &

wait
