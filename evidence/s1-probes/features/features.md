# T1.4 Schema / TEXT / 检索增强探针结论（部分）

- 日期：2026-12-23；主实例（`demo_blog` 内的 `demo_features_probe`）+ 临时实例 `probe-storage`（TEXT）
- 对应 needs §11：#1、#5、#6、#7、#8
- 最小复现脚本：`scripts/probes/features_probe.py`、`experiments/01_hello_milvus.py`（TEXT）、`scripts/probes/storage_v3_probe.py`
- 原始输出：本目录 `run.json`、`run.err`；TEXT 相关见 `../storage-v3/text-after-enable.json`

## 结论表

| 特性 | 结论 | 证据 / 备注 |
| --- | --- | --- |
| `add_collection_field` 在线加字段 | **支持** | 生成集合后加 nullable `extra`；旧行查询 `extra: null`（`old_row_after_add`） |
| 新写入带新字段 / 读回 | **支持** | insert id=100（`extra="filled"`），flush+load 后 query 返回 `extra="filled"`（`query_new_extra`） |
| `drop_collection_field` | **支持** | drop 成功；之后查询 `extra` 报 `code=1100 field extra not exist`（`query_after_drop`） |
| `DataType.TEXT` 字段 | **支持，但需 Storage V3 开启** | 默认 `useLoonFFI=false` 报 `code=1100 TEXT field requires StorageV3`；临时实例开启后写入 176 字符并原样读回（`roundtrip_equal=true`）；详见 `../storage-v3/storage-v3.md`（needs §11 #5） |
| 服务端 `order_by`（search） | **支持** | `search(..., order_by="score desc", output_fields=["id","score"])` 返回 score 20→16 的 5 条（id 0→4）（`search_order_by`） |
| `order_by`（query） | **支持（升序可用）** | `query(..., order_by="score", limit=5)` 返回 score 1,1,2,3,4 升序；`order_by="score desc"` 报字段 `score desc` 不存在，方向语法与 search 不同（`query_order_by` 及 `run.err` 早前记录） |
| `count(*)` 聚合 | **支持** | `query(..., output_fields=["count(*)"])` → 21（20 原始行 + 1 新增行）（`query_count_star`） |
| `query(group_by_field=...)` | **未通过** | 传 `output_fields=["category","count(*)"]` 报 `output field 'category' is not allowed ...`；需按聚合语法改写后再测，**当前不作为可写结论** |
| `SearchAggregation`（分面桶） | **未确认** | 构造 `SearchAggregation(fields=["category"], metrics={"cnt":{"count":"*"},"avg_score":{"avg":"score"}}, order=[{"cnt":"desc"}])` 调用返回 `[[]]`（空结果），未证明可用；需复核参数或服务端支持度（`search_with_aggregation`） |
| `FunctionChain` + `FunctionType.RERANK` | **未测** | 待 16 篇前补测 |
| `StructArray` | **未测** | SDK 有 `add_collection_struct_field`，待 16 篇前补测 |
| `EmbList` / `FAISS` Passthrough | **未测** | 待 16 篇前补测 |

## 对写作的影响

- 13 篇（在线加字段/删除字段）：**可直接写**，探针覆盖「旧行 NULL → 回填/新写带值 → 删除字段后查询报错」。
- 14 篇（TEXT）：**前置依赖 Storage V3 开关**；在默认 standalone（`demo_blog`）不可建 TEXT 表，需在开启 `useLoonFFI: true` 的实例（临时实例）完成，并在正文明确「默认配置不支持、需要开启 Storage V3」作为核心限制。
- 15 篇（ORDER BY / 聚合）：search 服务端排序与 `count(*)` 可用；分面桶（`SearchAggregation` / `group_by_field`）**尚未确认**，写前必须补一轮探针，跑不通则改写为「已确认的排序 + count 聚合 + 说明限制」，不得编造分面结果。
- 16 篇：FunctionChain / StructArray / EmbList / FAISS 全部未测，属 **S1 未完成项**，写稿前必须补测。
