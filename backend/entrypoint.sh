#!/bin/sh
# Точка входа backend-контейнера: опционально применяет миграции Alembic перед стартом процесса.
set -eu

if [ "${RUN_MIGRATIONS:-0}" = "1" ]; then
  alembic upgrade head
fi

exec "$@"
