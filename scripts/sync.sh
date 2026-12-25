#!/usr/bin/env bash
# Push local milvus_code to the remote server.
# Excludes .git, .env, __pycache__ and the evidence directory (evidence only
# flows remote -> local via pull_evidence.sh so remote runs are never clobbered).
set -euo pipefail

REMOTE_HOST="${REMOTE_HOST:-aliyun}"
REMOTE_DIR="${REMOTE_DIR:-/opt/code/milvus_code}"
LOCAL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

ssh "$REMOTE_HOST" "mkdir -p '$REMOTE_DIR'"
rsync -az --delete \
  --exclude '.git' \
  --exclude '.env' \
  --include '.env.sample' \
  --exclude '.env.*' \
  --exclude '__pycache__' \
  --exclude '*.pyc' \
  --exclude '.DS_Store' \
  --exclude 'evidence' \
  "$LOCAL_DIR/" "$REMOTE_HOST:$REMOTE_DIR/"

echo "[sync] done -> $REMOTE_HOST:$REMOTE_DIR"
