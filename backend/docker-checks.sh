#!/bin/sh
# Полный набор проверок качества backend внутри TEST-образа.
# Переменная CHECK_MODE: all (по умолчанию) | lint | types | test
set -eu

MODE="${CHECK_MODE:-all}"

run_lint() {
  ruff check app tests alembic
  ruff format --check app tests alembic
}

run_types() {
  # Docker: pyright только по app (alembic/tests — make lint-host / CI pyright full).
  # На Docker Desktop ~5GiB полный охват стабильно OOM вместе с зависимостями compose.
  export NODE_OPTIONS="${NODE_OPTIONS:---max-old-space-size=1536}"
  PYRIGHT_PYTHON="$(command -v python)"
  pyright --project pyrightconfig.json --pythonpath "$PYRIGHT_PYTHON" app
  mypy app tests alembic
}

run_tests() {
  # Интеграционные миграции включаются, когда доступен SYNC_DATABASE_URL (Docker TEST)
  if [ -n "${SYNC_DATABASE_URL:-}" ]; then
    export RUN_MIGRATION_TESTS=1
  fi
  pytest --cov=app --cov-branch --cov-report=term-missing --cov-fail-under=85
}

case "$MODE" in
  lint)
    run_lint
    ;;
  types)
    run_types
    ;;
  test)
    run_tests
    ;;
  all)
    run_lint
    run_types
    run_tests
    ;;
  *)
    echo "Неизвестный CHECK_MODE=$MODE (ожидается: all|lint|types|test)" >&2
    exit 1
    ;;
esac
