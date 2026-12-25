# user.yaml 覆盖前后对比（临时实例 probe-cfg）

| 项目 | 覆盖前（空 user.yaml） | 覆盖后（useLoonFFI: true + 重启） |
| --- | --- | --- |
| user.yaml | `(空)` | `common: /   storage: /     useLoonFFI: true` |
| /healthz | `OK` | `OK` |
| TEXT 集合建表/写入/回读 | `error`: MilvusException: <MilvusException: (code=1100, message=TEXT field requires StorageV3; enable common.storage.useLoonFFI: invalid parameter: invalid parameter)> | `ok`: [{'body': 'hello storage v3', 'id': 1}] |
| 普通集合检索 | `{'status': 'ok', 'top1_id': 1}` | `{'status': 'ok', 'top1_id': 1}` |
| probe 内存采样 | `{'metric': 'process_resident_memory_bytes', 'value': 463282176}` | `{'metric': 'process_resident_memory_bytes', 'value': 458129408}` |

说明：内存采样取自同一临时实例 `/metrics` 的 `process_resident_memory_bytes` 瞬时值，仅用于观察配置变更是否带来数量级变化，不作为严格性能对比。
