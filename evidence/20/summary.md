# 20 篇证据摘要：2.6 → 3.0.7 升级演练

- 演练组合：`2.6.17 → 3.0.7`（官方文档验证组合为 2.6.20 → 3.0.7，本组合属非官方验证组合演练）。
- 实例：`probe-upgrade26`（独立端口 29530/29091/29000、独立卷），未触碰 `/opt/db`。
- 行数：`count(*)` 升级前后均为 `[{'count(*)': 20}]`，ID 全量一致：`True`。
- Top3 ID 一致：`True`；Top3 距离完全一致：`False`，最大绝对差 `0.00000006`（1e-5 容差内一致：`True`，float32 精度差异）。
- 字段列表一致：`True`。
- Storage V3 未随升级开启：TEXT 建表结果 `rejected`；`<MilvusException: (code=1100, message=TEXT field requires StorageV3; enable common.storage.useLoonFFI: invalid parameter: invalid parameter)>`。
- Snapshot API 探测：`ok`；`None`。
- 镜像：`milvusdb/milvus:v2.6.17` → `milvusdb/milvus:v3.0.7`。
- 卷占用：`272M	/opt/tmp/milvus-probe/upgrade26/volumes` → `272M	/opt/tmp/milvus-probe/upgrade26/volumes`。

## 升级四阶段（官方文档口径，2026-12-24 核对）

1. 升级前：备份元数据与持久化数据；保存当前 compose/CR；确认消息队列类型不变；记录镜像与配置基线。
2. 升级中：仅替换 Milvus 镜像 tag（保留 etcd、对象存储、消息队列、数据目录与配置），不切换 MQ，不同时改拓扑。
3. 升级后：健康检查 + 现有集合 query/search 核对；集群场景确认无 IndexNode 副本；**先验证再启用 3.0 专属能力**。
4. 回滚：官方不支持「仅把镜像降回 2.6.x」；停止写入并用升级前备份还原元数据与持久化数据。

## 风险与边界

- 升级不启用 Storage V3；一旦写入 Storage V3 数据，即不支持降级到无法读取 Storage V3 的旧版。
- 官方文档验证组合为 2.6.20 → 3.0.7；本演练为 2.6.17 → 3.0.7，生产升级前须在自身版本组合上复演。

## 复算命令

```bash
bash scripts/probe_instance.sh up upgrade26 v2.6.17
/opt/envs/milvus/bin/python experiments/20_upgrade_drill.py --stage before
bash scripts/probe_instance.sh down upgrade26
bash scripts/probe_instance.sh up upgrade26 v3.0.7
/opt/envs/milvus/bin/python experiments/20_upgrade_drill.py --stage after
/opt/envs/milvus/bin/python experiments/20_upgrade_drill.py --merge
```
