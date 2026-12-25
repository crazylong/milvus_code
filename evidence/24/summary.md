# 24 篇证据摘要：Milvus Lite 本地原型与迁移 Standalone

- milvus-lite：`3.2.2`；pymilvus：`3.0.5`
- Lite server_version：`{'status': 'ok', 'result': 'milvus_lite-3.2.2'}`；主实例：`{'status': 'ok', 'result': '3.0.7'}`
- Lite flow：插入 `200` 行，删除前 `{'status': 'ok', 'result': 200}`，删除后立即 `{'status': 'ok', 'result': 198}`，flush 后 `{'status': 'ok', 'result': 198}`
- 主实例 flow：插入 `200` 行，删除前 `{'status': 'ok', 'result': 200}`，删除后立即 `{'status': 'ok', 'result': 200}`，flush 后 `{'status': 'ok', 'result': 198}`

## 端到端对照

| 项 | Lite | 主实例 | 一致 |
| --- | --- | --- | --- |
| Top5 ID | `[7, 158, 178, 15, 145]` | `[7, 158, 178, 15, 145]` | `True` |
| Top5 距离最大差 | 0.0 | - | - |
| 过滤 Top3 ID | `[15, 145, 10]` | `[15, 145, 10]` | `True` |

## 3.0 特性探针（Lite）

| 特性 | 结果 | 说明 |
| --- | --- | --- |
| `text_field` | error | `MilvusException: <MilvusException: (code=6, message=field 'body' uses Milvus type Text which MilvusLite does not support. Phase 10.2 supports: BOOL, INT8/16/32/64, FLOAT, DOUBLE, VARCHAR, JSON, ARRAY, GEOMETRY, TIMESTAMP` |
| `bm25_function` | error | `MilvusException: <MilvusException: (code=6, message=field 'body' uses Milvus type Text which MilvusLite does not support. Phase 10.2 supports: BOOL, INT8/16/32/64, FLOAT, DOUBLE, VARCHAR, JSON, ARRAY, GEOMETRY, TIMESTAMP` |
| `snapshot_api` | error | `_InactiveRpcError: <_InactiveRpcError of RPC that terminated with:
	status = StatusCode.UNIMPLEMENTED
	details = "Method not implemented!"
	debug_error_string = "UNIMPLEMENTED:Method not implemented!"
>` |
| `add_collection_field` | error | `_InactiveRpcError: <_InactiveRpcError of RPC that terminated with:
	status = StatusCode.UNIMPLEMENTED
	details = "Method not implemented!"
	debug_error_string = "UNIMPLEMENTED:Method not implemented!"
>` |
| `external_collection` | error | `MilvusException: <MilvusException: (code=6, message=schema has no primary key field)>` |
| `consistency_strong` | ok | `{'query': data: ["{'id': 0}"], extra_info: {}}` |
