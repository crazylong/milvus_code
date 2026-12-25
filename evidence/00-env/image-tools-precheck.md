# T1.6 镜像与工具核对（P1 前置）

- 日期：2026-12-23；对应 needs §11 #12、#13
- 原始证据：`evidence/00-env/upgrade26-precheck/`（`image.txt`、`healthz.txt`、`smoke.json`、`SHA256SUMS`）

## 1. 2.6 镜像可拉取与临时实例启动

- 远程原仅有 `v3.0.4`、`v3.0.7`、`v2.4.15`；`docker manifest inspect` 直连 `registry-1.docker.io` 超时，但 `/etc/docker/daemon.json` 已配置 registry mirrors，`docker pull milvusdb/milvus:v2.6.17` 经加速镜像**拉取成功**（913MB）。
- 首次启动 `probe-upgrade26` 失败：`milvus-volume-init` 报 `id: 'milvus': no such user`（2.6 镜像无 `milvus` 用户，3.0 才有）。已修正 `scripts/probe_compose.template.yml`：检测 `id -u milvus`，不存在则回退 `0:0`；此后可同时服务 2.6 与 3.0 探针实例。
- 启动成功：`milvusdb/milvus:v2.6.17 running`，`/healthz` 返回 `OK`，`pymilvus 3.0.5` 连接后 `server_version=2.6.17`，创建小集合并写入 3 行、搜索返回 `search_ids=[0,1]`。实例已 `CONFIRM_CLEAN=1 clean upgrade26`。
- 结论：**20 篇 2.6→3.0 升级演练具备可行性**（独立端口与目录由 T0.11 提供；执行前须按 T0.12 复核磁盘余量，当前根盘可用约 8.6G，2.6 镜像已占 913MB）。

## 2. milvus-backup 支持

- 官方文档（2026-12-23 核对）：<https://milvus.io/docs/zh-hant/milvus_backup_overview.md>
  - `milvus-backup 0.6.0` 新增 Milvus 3.0 快照备份（snapshot 格式、`auto` 在 3.0 上自动选 snapshot）、v2 版本化配置；**对 Milvus 3.0 的官方备份/恢复支持自 3.0.1 开始**（本系列基线 3.0.7 满足）。
  - 0.6.0 也支持在受支持的 2.x 上走 binlog 工作流；**备份会跳过 External Collection**（任务成功不代表包含外部集合数据）。
  - 旧版 0.5.16 对应 2.x binlog 工作流，配置不兼容 0.6.x。
- 二进制：已从 GitHub Releases `v0.6.0` 下载 `milvus-backup_0.6.0_Linux_x86_64.tar.gz`，SHA256 校验通过，解压至 `/opt/tools/milvus-backup-0.6.0/`（未入库）。**已在 `probe-storage` 临时实例完成 create(snapshot)+restore 全链路实测**：源与恢复集合均 5 行、ids `[0..4]`；详见 `evidence/s1-probes/backup-restore/backup-restore.md`。关键参数坑：`create` 用 `--format snapshot --strategy skip_flush`，`-f snapshot` 已被移除。

## 3. Attu v3.0.0

- 主实例宿主 3034 端口 `curl` 可达（HTTP 401，未提供凭据时的鉴权响应），与 `zilliz/attu:v3.0.0` 同栈运行。
- 新特性界面支持（Storage V3 / Snapshot / External Collection 等）留待截图前实测；截图须脱敏，Attu 只作辅助展示，不作为功能判定依据。
