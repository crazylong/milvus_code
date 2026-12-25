#!/usr/bin/env bash
# Pull the whole remote evidence/ tree (00-env/, s1-probes/, NN/) into local repo.
set -euo pipefail

REMOTE_HOST="${REMOTE_HOST:-aliyun}"
REMOTE_DIR="${REMOTE_DIR:-/opt/code/milvus_code}"
LOCAL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

mkdir -p "$LOCAL_DIR/evidence"
rsync -az "$REMOTE_HOST:$REMOTE_DIR/evidence/" "$LOCAL_DIR/evidence/"

echo "[pull_evidence] done -> $LOCAL_DIR/evidence/"
