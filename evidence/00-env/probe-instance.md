# T0.11 临时探针实例规范与冒烟记录

- 日期：2026-12-23
- 主机：`aliyun`；仓库：`/opt/code/milvus_code`
- 规范：`scripts/probe_instance.sh`（`preflight|up|ps|down|clean <tag> [image-tag]`）
- 模板：`scripts/probe_compose.template.yml`（由 `/opt/db/milvus/docker-compose.yml` 复制改写：project `probe-<tag>`、容器前缀 `probe-<tag>-`、独立卷/网络、不改原文件）
- 冻结 tag 清单：`v304`、`storage`、`snap`、`features`、`cfg`、`rbac`、`upgrade26`；冒烟使用临时 tag `smoke`

## 端口段（与 2026-12-23 已占端口比对后未占用）

单实例基准：`29530`（gRPC/SDK）、`29091`（`/healthz` 与 `/metrics`）、`29090`（保留给独立 metrics 端口）、`22379`（etcd client）、`22380`（etcd peer）、`29000`（MinIO API）、`29001`（MinIO console）。并发第 N 个实例整体加 `N×10`（环境变量 `PROBE_SLOT`）。

## 冒烟（tag=smoke）

1. `bash scripts/probe_instance.sh preflight smoke`

```text
[probe] preflight OK tag=smoke slot=0 ports=29530/29091/22379/29000 free=20271704KB mem=17946140KB
```

2. `bash scripts/probe_instance.sh up smoke`

```text
Network probe_smoke_net  Created
Container probe-smoke-etcd / probe-smoke-minio / probe-smoke-standalone ... Created & Started
[probe] healthy after ~12s; gRPC=127.0.0.1:29530; MinIO=127.0.0.1:29000
```

3. `curl -fsS http://127.0.0.1:29091/healthz` → `OK`

4. `MILVUS_URI=http://127.0.0.1:29530 MILVUS_DB= /opt/envs/milvus/bin/python scripts/smoke_connect.py`

```json
{
  "database": "",
  "databases": ["default"],
  "milvus_uri": "http://127.0.0.1:29530",
  "server_version": "3.0.7"
}
```

5. `bash scripts/probe_instance.sh ps smoke` → `probe-smoke-etcd`、`probe-smoke-minio`、`probe-smoke-standalone` 均 `Up (healthy)`；端口映射 `29530->19530`、`29091->9091`、`22379->2379`、`22380->2380`、`29000->9000`、`29001->9001`。

6. `bash scripts/probe_instance.sh down smoke` → 容器停止，卷保留在 `/opt/tmp/milvus-probe/smoke/volumes/`。

## 端口冲突拒绝

占用 `29530` 后运行 `bash scripts/probe_instance.sh preflight smoke`：

```text
rc=1
[probe] port 29530 is already in use
[probe] ERROR: preflight failed: host port conflict (see above)
```

## 清理

`CONFIRM_CLEAN=1 bash scripts/probe_instance.sh clean smoke` → `[probe] cleaned /opt/tmp/milvus-probe/smoke`，目录已删除（清理前要求 `CONFIRM_CLEAN=1`，即先 pull 证据）。

## H1 对照用临时实例（tag=v304，image v3.0.4）

- `bash scripts/probe_instance.sh up v304 v3.0.4` → healthy；`docker inspect` 确认 image `milvusdb/milvus:v3.0.4`、status running。
- 完成后 `CONFIRM_CLEAN=1 bash scripts/probe_instance.sh clean v304`，目录已删除；清理后 `df -h /` 可用 20G、`free -g` 可用约 17G。
