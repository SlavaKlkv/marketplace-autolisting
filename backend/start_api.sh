#!/bin/sh
# Запуск HTTP API uvicorn с конфигурируемым числом воркеров и лимитом одновременных соединений.
# Дефолты рассчитаны на небольшой VPS: 2 воркера, 128 одновременных соединений на воркер.
# UVICORN_WORKERS / UVICORN_LIMIT_CONCURRENCY / UVICORN_BACKLOG можно переопределить через env.
set -eu

WORKERS="${UVICORN_WORKERS:-2}"
LIMIT_CONCURRENCY="${UVICORN_LIMIT_CONCURRENCY:-128}"
BACKLOG="${UVICORN_BACKLOG:-512}"

exec uvicorn app.main:app \
  --host 0.0.0.0 \
  --port 8000 \
  --proxy-headers \
  --forwarded-allow-ips '*' \
  --workers "$WORKERS" \
  --limit-concurrency "$LIMIT_CONCURRENCY" \
  --backlog "$BACKLOG" \
  --timeout-keep-alive 30
