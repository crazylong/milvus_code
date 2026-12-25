# T1.6 补测：milvus-backup 0.6.0 备份与恢复实测

- 日期：2026-12-23；实例：`probe-storage`（T0.11 临时实例，`v3.0.7` + `useLoonFFI: true`；独立 MinIO 桶 `a-bucket`，备份目录 `backup/demo_bk`）
- 工具：`/opt/tools/milvus-backup-0.6.0/milvus-backup`，版本 `0.6.0 (Built on 2026-09-16T11:36:30Z, git 6e52dffb)`，SHA256 校验通过，未入库
- 配置：`/opt/tmp/milvus-probe/storage/backup.yaml`（v2 schema `configVersion: v2`，随临时实例清理，不含真实密钥）
- 原始输出：`setup.json`、`check.log`、`create.log`、`get.log`、`restore.log`、`verify.json`、`SHA256SUMS`

## 结论：supported（snapshot 格式，备份/恢复行数与 ID 一致）

| 步骤 | 命令 | 结果 |
| --- | --- | --- |
| 连通性 | `milvus-backup --config backup.yaml check` | `rc=0` |
| 写入源数据 | `pymilvus 3.0.5` 建 `demo_bk_probe`（dim=8）写入 5 行 `[0..4]` | `count=5` |
| 创建快照备份 | `create -n demo_bk --format snapshot --strategy skip_flush --filter default.demo_bk_probe` | `rc=0`，`duration=3.12s`；日志 `backup collection with snapshot done`，`snapshot_name=mbk_demo_bk`，`total_files=5, total_bytes=13175`；备份后自动 drop 快照 |
| 查询备份元信息 | `get -n demo_bk` | `rc=0`，`"format": "snapshot"`、`meta_size=3257` |
| 恢复到新集合 | `restore -n demo_bk -s _recover` | `rc=0`，`duration=6.09s`；`restore collection from snapshot success`，目标 `default.demo_bk_probe_recover` |
| 校验 | `query` 两集合 | 源与恢复均 `count=5, ids=[0,1,2,3,4]` |

## 关键坑（写作必记）

1. 0.6.0 的 `create` **移除了 `-f/--force`**；`-f snapshot` 会被解析为已删除的 `--force` 而报 `--force was removed in 0.6, use --strategy=skip_flush instead`。正确参数是 `--format snapshot --strategy skip_flush`。
2. 0.6.0 配置必须用 v2 schema（`configVersion: v2`），`milvus.grpc.address/port`、`milvus.management.endpoint`、`milvus.etcd.endpoints`、`milvus.storage`、`backup.storage` 均需与实例一致；探针端口为 29530/29091/22379/29000。
3. 默认 `pauseGC: true`；未加 `--backup_index_extra` 时日志会 WARN「dynamic field not recorded, this backup cannot serve a secondary restore」，同实例恢复不受影响；L6 如需 secondary 恢复须加 `--backup_index_extra`。
4. 0.6.0 备份会**跳过 External Collection**（官方文档口径），恢复命令的 `--filter` 匹配的是应用 `--suffix`/`--rename` 后的目标集合名。
5. 本轮仅在临时实例验证，未触碰主实例 `/opt/db`。
