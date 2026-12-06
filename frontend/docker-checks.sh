#!/bin/sh
# Проверки качества frontend внутри TEST-образа.
# Переменная CHECK_MODE: all (по умолчанию) | lint | types | test | build
set -eu

MODE="${CHECK_MODE:-all}"

run_lint() {
  npm run lint
  npm run format:check
}

run_types() {
  npm run typecheck
}

run_tests() {
  npm test
}

run_build() {
  npm run build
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
  build)
    run_build
    ;;
  all)
    run_lint
    run_types
    run_tests
    run_build
    ;;
  *)
    echo "Неизвестный CHECK_MODE=$MODE (ожидается: all|lint|types|test|build)" >&2
    exit 1
    ;;
esac
