# T1.2 Snapshot 探针结论

- 日期：2026-12-23；临时实例 tag：`probe-snap`（镜像 `v3.0.7`，`user.yaml` 开启 `common.storage.useLoonFFI: true`）
- 对应 needs §11：#4（Snapshot 创建/查询/pin/restore/GC 与备份边界）
- 最小复现脚本：`scripts/probes/snapshot_probe.py`
- 原始输出：`run.json`、`run.err`

## 结论：**支持（API 全链路可跑）**

| 步骤 | 结果 | 关键输出 |
| --- | --- | --- |
| 建表写入 10 行（id 0–9） | OK | `initial.ids = [0..9]` |
| `create_snapshot(snapshot_name='snap_probe_1', collection_name='demo_snap_probe')` | OK | — |
| `list_snapshots` / `describe_snapshot` | OK | name=`snap_probe_1`、partition=`_default`、`create_ts=471331917755318284`、`s3_location=minio://minio:9000/a-bucket/files/snapshots/471331914020291625/metadata/471331914021532682.json` |
| 快照后写入 id 10–14、删除 id 0–4 | OK | 当前集合 ids 变为 `[5..14]` |
| `restore_snapshot(... target='demo_snap_restored')` | OK | job 状态 `RestoreSnapshotCompleted`、progress 100、`time_cost=5756`；目标集合 ids `[0..9]`（恢复出快照时刻的数据） |
| `pin_snapshot_data(ttl_seconds=120)` / `unpin_snapshot_data(pin_id)` | OK | `pin_id=6484138680524646839` |
| `drop_snapshot` | OK | 再 `list_snapshots` 返回 `[]` |

## 语义结论（与 needs 一致）

- 快照是只读的时间点视图；**读取快照数据的方式是 `restore_snapshot` 到新集合**（SDK 3.0.5 的 `search/query` 没有 snapshot 参数）。
- 快照 ≠ 备份：本探针只验证了元数据/视图级恢复；持久化备份、跨实例迁移与灾难恢复仍需 `milvus-backup`/卷备份（20、L6 篇）。
- `describe_snapshot` 暴露 MinIO 内 `files/snapshots/<id>/metadata/<id>.json`，可作为 12 篇解释「快照元数据落盘」的一手证据。

## 限制与未验证

- 未触发/计时 GC：`drop_snapshot` 后只能确认列表为空，没有观测 MinIO 对象何时被回收（SDK 3.0.5 无显式 GC API，说明为后台异步）；12 篇不得编造 GC 延迟/删除行为的实测数字。
- 单机单副本环境，未验证跨副本或并发写入下的快照一致性。
- `restore_snapshot` 耗时 `time_cost=5756`（原始字段单位以服务端返回为准，脚本未换算），仅作相对参考。

## 对写作的影响

- 12 篇可用本探针完整演示「创建 → 变更 → 恢复快照 → pin/unpin → drop」；GC 段用官方口径并标注「未实测」。
- 12 篇门禁 `T1.1、T1.2` 已满足（12 可按计划写）。
