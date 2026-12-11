#!/usr/bin/env bash
# Ручной откат production-деплоя на предыдущий успешный IMAGE_TAG или указанный аргументом тег.
# Использование:
#   ./deploy/scripts/rollback.sh              # откат на .deploy-state/previous_tag
#   ./deploy/scripts/rollback.sh sha-abcdef1  # откат на конкретный тег

set -Eeuo pipefail

DEPLOY_DIR="${DEPLOY_DIR:-$(pwd)}"
STATE_DIR="$DEPLOY_DIR/.deploy-state"

TARGET_TAG="${1:-}"
if [[ -z "$TARGET_TAG" ]]; then
  if [[ -f "$STATE_DIR/previous_tag" ]]; then
    TARGET_TAG="$(tr -d '[:space:]' < "$STATE_DIR/previous_tag")"
  fi
fi

if [[ -z "$TARGET_TAG" ]]; then
  echo "[rollback] ERROR: No target tag provided and $STATE_DIR/previous_tag is missing." >&2
  exit 1
fi

echo "[rollback] Rolling back deployment to tag: $TARGET_TAG"
exec env \
  DEPLOY_DIR="$DEPLOY_DIR" \
  IMAGE_TAG="$TARGET_TAG" \
  SKIP_BACKUP=1 \
  ENABLE_AUTO_ROLLBACK=0 \
  "$DEPLOY_DIR/deploy/scripts/deploy.sh"
