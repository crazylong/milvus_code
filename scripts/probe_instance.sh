#!/usr/bin/env bash
# Temporary Milvus probe instance manager (plan T0.11).
#
# Usage: probe_instance.sh <preflight|up|ps|down|clean> <tag> [image-tag]
#   tag        frozen list: v304 storage snap features cfg rbac upgrade26
#   image-tag  default v3.0.7 (also v3.0.4, v2.6.x ...)
#
# Isolation guarantees:
#   - root dir is /opt/tmp/milvus-probe/<tag>/ only (never /opt/db)
#   - own compose project probe-<tag>, container names probe-<tag>-*, own network
#   - host ports: base 29530/29091/29090/22379/22380/29000/29001 + SLOT*10
#   - mem_limit 4g / 2 CPU, volume budget <= 2G, only one instance at a time
set -euo pipefail

ROOT_BASE="${PROBE_ROOT:-/opt/tmp/milvus-probe}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TEMPLATE="$SCRIPT_DIR/probe_compose.template.yml"
DEFAULT_IMAGE="v3.0.7"
SLOT="${PROBE_SLOT:-0}"
MIN_FREE_KB=$((3 * 1024 * 1024))     # 3 GiB free disk required to start
MIN_MEM_KB=$((4 * 1024 * 1024))      # 4 GiB MemAvailable required to start

die() { echo "[probe] ERROR: $*" >&2; exit 1; }
log() { echo "[probe] $*"; }

cmd="${1:-}"
tag="${2:-}"
image_tag="${3:-$DEFAULT_IMAGE}"

[[ "$cmd" =~ ^(preflight|up|ps|down|clean)$ ]] || die "usage: $0 <preflight|up|ps|down|clean> <tag> [image-tag]"
[[ "$tag" =~ ^[a-z0-9][a-z0-9-]*$ ]] || die "invalid tag: '$tag'"
[[ "$tag" != *"/"* && "$tag" != *".."* ]] || die "invalid tag: '$tag'"

offset=$((SLOT * 10))
MILVUS_GRPC_PORT=$((29530 + offset))
MILVUS_HEALTH_PORT=$((29091 + offset))
MILVUS_METRICS_PORT=$((29090 + offset))   # reserved; standalone serves /metrics on health port
ETCD_CLIENT_PORT=$((22379 + offset))
ETCD_PEER_PORT=$((22380 + offset))
MINIO_API_PORT=$((29000 + offset))
MINIO_CONSOLE_PORT=$((29001 + offset))

DIR="$ROOT_BASE/$tag"
COMPOSE_FILE="$DIR/docker-compose.yml"

check_ports() {
  local p occupied=0
  for p in "$MILVUS_GRPC_PORT" "$MILVUS_HEALTH_PORT" "$ETCD_CLIENT_PORT" "$ETCD_PEER_PORT" "$MINIO_API_PORT" "$MINIO_CONSOLE_PORT"; do
    if ss -ltn 2>/dev/null | awk '{print $4}' | grep -qE "[:.]${p}$"; then
      echo "[probe] port $p is already in use" >&2
      occupied=1
    fi
  done
  return "$occupied"
}

preflight() {
  check_ports || die "preflight failed: host port conflict (see above)"
  local free_kb mem_kb
  free_kb=$(df -Pk /opt | awk 'NR==2 {print $4}')
  mem_kb=$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)
  [[ "$free_kb" -ge "$MIN_FREE_KB" ]] || die "preflight failed: free disk ${free_kb}KB < ${MIN_FREE_KB}KB"
  [[ "$mem_kb" -ge "$MIN_MEM_KB" ]] || die "preflight failed: MemAvailable ${mem_kb}KB < ${MIN_MEM_KB}KB"
  if [[ "$cmd" == "up" ]]; then
    docker image inspect "milvusdb/milvus:${image_tag}" >/dev/null 2>&1 \
      || die "image milvusdb/milvus:${image_tag} not found locally (pull is a separate manual step)"
    if docker ps --format '{{.Names}}' | grep -qE '^probe-[a-z0-9-]+-standalone$'; then
      die "another probe instance is already running; only one at a time is allowed"
    fi
  fi
  log "preflight OK tag=$tag slot=$SLOT ports=$MILVUS_GRPC_PORT/$MILVUS_HEALTH_PORT/$ETCD_CLIENT_PORT/$MINIO_API_PORT free=${free_kb}KB mem=${mem_kb}KB"
}

export TAG="$tag" PROBE_DIR="$DIR" PROBE_IMAGE="milvusdb/milvus:${image_tag}"
export MILVUS_GRPC_PORT MILVUS_HEALTH_PORT MILVUS_METRICS_PORT
export ETCD_CLIENT_PORT ETCD_PEER_PORT MINIO_API_PORT MINIO_CONSOLE_PORT

compose() {
  docker-compose -p "probe-${tag}" -f "$COMPOSE_FILE" "$@"
}

case "$cmd" in
  preflight)
    preflight
    ;;
  up)
    preflight
    mkdir -p "$DIR/volumes/etcd" "$DIR/volumes/minio" "$DIR/volumes/milvus" "$DIR/logs"
    [[ -f "$DIR/user.yaml" ]] || : > "$DIR/user.yaml"
    cp "$TEMPLATE" "$COMPOSE_FILE"
    compose up -d
    log "waiting for http://127.0.0.1:${MILVUS_HEALTH_PORT}/healthz ..."
    for i in $(seq 1 90); do
      if curl -fsS "http://127.0.0.1:${MILVUS_HEALTH_PORT}/healthz" 2>/dev/null | grep -qi ok; then
        log "healthy after ~$((i * 2))s; gRPC=127.0.0.1:${MILVUS_GRPC_PORT}; MinIO=127.0.0.1:${MINIO_API_PORT}"
        exit 0
      fi
      sleep 2
    done
    log "health check timeout; recent logs:"
    compose logs --tail=30 standalone || true
    die "probe instance did not become healthy"
    ;;
  ps)
    [[ -f "$COMPOSE_FILE" ]] || die "no compose file at $COMPOSE_FILE"
    compose ps
    ;;
  down)
    if [[ -f "$COMPOSE_FILE" ]]; then
      compose down
      log "stopped (volumes kept at $DIR/volumes)"
    else
      log "nothing to stop ($COMPOSE_FILE missing)"
    fi
    ;;
  clean)
    [[ "${CONFIRM_CLEAN:-}" == "1" ]] || die "refusing to clean without CONFIRM_CLEAN=1 (pull evidence first)"
    if [[ -f "$COMPOSE_FILE" ]]; then
      compose down -v || true
    fi
    case "$DIR" in
      "$ROOT_BASE"/*) rm -rf -- "$DIR" ;;
      *) die "refusing to remove unexpected path: $DIR" ;;
    esac
    log "cleaned $DIR"
    ;;
esac
