# T1.4 高级特性补充探针（probe-features，Storage V3 开启）

- 日期：2026-12-23；实例：`probe-features`（T0.11 临时实例，`/opt/tmp/milvus-probe/features/user.yaml` 设 `common.storage.useLoonFFI: true`）
- 代码：`scripts/probes/features_advanced_probe.py`；原始输出：`run.json`、`run.err`、`SHA256SUMS`
- 对应 needs §11：#1、#5、#6、#7、#8；决定 13–16 篇内容边界

## 逐项结论

| 特性 | 判定 | 关键证据 / 正确调用方式 |
| --- | --- | --- |
| `SearchAggregation` 分面 | supported | `SearchAggregation(fields=["category"], size=10, metrics={"cnt": {"count": "*"}, "avg_score": {"avg": "score"}}, order=[{"cnt": "desc"}])`；结果在 `SearchResult.agg_buckets`（`MilvusClient.search` 返回的 list 本身只含 hits，须读 `.agg_buckets`），实测 `AggregationBucket(key=[{'field_name':'category','value':'A'}], count=1, metrics={'avg_score':6.0,'cnt':1})` 与 B 桶 |
| `group_by_field` 分组检索 | supported | 必须作为 `client.search(..., group_by_field="category", strict_group_size=True)` 顶层 kwarg 传给 `Prepare`，**不能**塞进 `search_params`；实测 8 行 4A/4B 返回 2 条（A、B 各 1 条） |
| `query(group_by_field=...)` / `query(group_by=...)` | 参数被接受但无分组语义 | 均返回原始 8 行；查询侧分组需使用 `group_by_fields` 列表参数（本次未验证分组效果） |
| `FunctionType.RERANK` + `FunctionChain` | partial | `Function(name="score_rerank", function_type=FunctionType.RERANK, input_field_names=["score"], params={"reranker":"function"})` 可构造；`FunctionChain(FunctionChainStage.L1_RERANK).sort(by="score", desc=True).limit(5)` 传入 `search(function_chains=[chain])` 无报错，但返回顺序仍按向量距离，**排序生效条件待 16 篇复核** |
| `StructArray` | supported | `c.create_struct_field_schema()` + `st.add_field("k", DataType.VARCHAR, max_length=32)` / `st.add_field("v", DataType.INT64)` + `c.add_collection_struct_field(COLL, "attrs", st, max_capacity=4)` → describe 显示 `DataType.ARRAY` / `element_type=DataType.STRUCT`；插入 `[{"k":"a","v":1},{"k":"b","v":2}]` 后 query 原样读回 |
| `EmbList` | partial | `PlaceholderType` 含 `EmbListFloatVector` 等 6 种；`add_collection_struct_field("emb_list", ...)` 成功；但插入时报错 `code=1100 there is no vector index on field: [emb_list[emb]], please create index firstly`，需另建 struct 向量索引，完整链路待实测 |
| `DataType.TEXT` 长度阈值 | supported（跨 64 KiB） | Storage V3 开启时写入 1000 字符与 **70000 字符**（超过官方 64 KiB 内联阈值）均成功，flush+load 后读回长度分别为 1000 / 70000；TEXT 字段**不支持**用户自建标量索引（`code=1100 TEXT field does not support user-created scalar index`） |
| FAISS Passthrough | unsupported（3.0.7 + pymilvus 3.0.5） | `IndexType` 无 `FAISS_*` 常量；`index_type="FAISS_PASSTHROUGH"` 报 `code=1100 invalid parameter[expected=valid index][actual=invalid index type: FAISS_PASSTHROUGH]` |

## 写作约束

- 15 篇聚合/分面以 `SearchAggregation.agg_buckets` 与 `search(group_by_field=...)` 为主，明确两者互斥（`Prepare.search_requests_with_expr` 校验）。
- 14 篇 TEXT 强调必须开启 Storage V3（`useLoonFFI: true`）；>64 KiB 走 LOB 引用可读写，禁止对 TEXT 建标量索引。
- 16 篇 StructArray 可直接成文；EmbList 与 FunctionChain 排序效果标注「部分支持 / 待复核」，FAISS Passthrough 标注「3.0.7 未支持」。
