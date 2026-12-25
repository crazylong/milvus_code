# T1.8 生产化前置探针（RBAC / 限流 / 健康 / 指标 / 恢复）

- 日期：2026-12-23；实例：`probe-rbac`（`/opt/tmp/milvus-probe/rbac`，T0.11 临时实例），镜像 `milvusdb/milvus:v3.0.7`
- 代码：`scripts/probes/production_probe.py`；原始输出：`run.json`、`run.err`、`quota-deny.txt`、`SHA256SUMS`
- 配置挂载：`/opt/tmp/milvus-probe/rbac/user.yaml`（随实例清理，不入库，仅含探针口令）
  - 阶段 1：`common.security.authorizationEnabled: true`、`common.security.defaultRootPassword`；`quotaAndLimits.ddl.enabled: true`、`collectionRate: 2`（后降为 1）
  - 阶段 2：`quotaAndLimits.forceDenyAllDDL: true`

## 结论：supported（限流速率需按 21 篇演示方式调整）

| 项目 | 结果 | 关键输出 |
| --- | --- | --- |
| 无凭据连接 | 被拒（符合预期） | `MilvusException code=2 Fail connecting ... illegal connection params or server unavailable` |
| root 凭据连接 | supported | `server_version=3.0.7`，`databases=["default"]` |
| 用户/角色/授权 | supported | `create_user`、`create_role`、`grant_privilege(Collection, Search, demo_rbac_probe)`、`grant_role` 全通；`list_users=["demo_writer","root"]`，`list_roles=["admin","demo_role","public"]` |
| 权限隔离 | supported | 受限用户 `demo_writer` 可 `Search`；`CreateCollection` 被拒：`StatusCode.PERMISSION_DENIED / PrivilegeCreateCollection: permission deny to demo_writer in the default database` |
| 限流配置生效 | supported | `/management/config/get?keys=...` 返回 `quotaAndLimits.ddl.enabled=true`、`collectionRate=2/1`、`forceDenyAllDDL=true`（`source=FileSource`） |
| 限流触发 | supported（用 `forceDenyAllDDL`） | `MilvusException code=9 quota exceeded[reason=rate type: DDLCollection]`；`collectionRate=1/2` 在串行 30 次与 16 线程并发 32 次 create/drop 下平均速率低于阈值，未触发 |
| `/healthz` | supported | `OK` |
| `/metrics` | supported | 4266 行 Prometheus 指标（含 `go_*` 与 Milvus 指标）；29091 端口无需鉴权 |
| 快照式恢复校验 | supported | `before_restore=[0..7]` → `restore_snapshot` 到新集合 `demo_rbac_restored` → `after_restore=[0..4]`；`RestoreSnapshotCompleted, progress=100, time_cost=4864ms` |
| 权限与集合清理 | supported | revoke/drop 全通；实例已 `CONFIRM_CLEAN=1 clean rbac` |

## 对 21 篇的约束

- RBAC 演示必须在临时实例开启 `common.security.authorizationEnabled: true`（默认 `false`），用 `token="root:<pw>"` 连接；root 默认口令配置项为 `common.security.defaultRootPassword`。
- `/healthz` 与 `/metrics` 在 9091 端口开放；`common.security.adminAuthEnabled` 才控制 `/management/*` 等管理端点的 Basic 认证（本探针未开启，21 篇可按此分层讲解）。
- 速率限流演示建议直接用 `quotaAndLimits.forceDenyAllDDL: true` 获得确定性 `code=9` 报错，避免依赖短时间高并发；`collectionRate` 阈值受 `quotaCenterCollectInterval=3s` 影响，另需说明。
- 恢复校验基于 3.0 Snapshot（快照≠备份）；远程无 `milvus-backup` 二进制（见 T1.6），21 篇中备份工具部分需标注「未实测」或后续补测。
