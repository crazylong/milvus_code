# 28 evidence: LangChain Milvus integration

- versions: {"langchain": "1.7.1", "langchain-core": "1.9.6", "langchain-milvus": "0.4.0", "pymilvus": "3.0.5", "openai": "3.74.1"}
- add_texts: {"count": 10, "elapsed_ms": 3421.2, "ids_head": ["471307337646428298", "471307337646428299", "471307337646428300"], "embed_calls": 1, "tokens": 197}
- schema: {"fields": ["text", "pk", "vector", "category", "score"], "indexes": {"vector": {"index_type": "FLAT", "metric_type": "COSINE", "field_name": "vector", "nlist": null}}, "row_count": 10}

## similarity_search_with_score (k=3)
- score 0.657097 | {'category': 'governance', 'score': 0.84, 'pk': 471307337646428304} | 开启 RBAC 后未授权用户建表会返回 PERMISSION_DENIED。
- score 0.505578 | {'category': 'upgrade', 'score': 0.77, 'pk': 471307337646428307} | 升级完成后先验证基础查询，再开启 Storage V3 并复测延迟。
- score 0.481863 | {'category': 'storage', 'score': 0.82, 'pk': 471307337646428299} | 快照是某个时间点的只读视图，不能替代独立备份。

## retriever (k=2)
- {"k": 2, "elapsed_ms": 176.48, "embed_calls_delta": 1, "texts": ["开启 RBAC 后未授权用户建表会返回 PERMISSION_DENIED。", "升级完成后先验证基础查询，再开启 Storage V3 并复测延迟。"], "categories": ["governance", "upgrade"]}

## expr filter
- used: category == "storage"
- {"expr": "category == \"storage\"", "status": "ok", "elapsed_ms": 290.95, "categories": ["storage", "storage"], "texts": ["快照是某个时间点的只读视图，不能替代独立备份。", "Milvus 的 Storage V3 默认关闭 useLoonFFI，开启后文本字段以 Parquet 落盘。"]}

## native compare
- {"native_top3": [{"pk": "471307337646428304", "text": "开启 RBAC 后未授权用户建表会返回 PERMISSION_DENIED。", "category": "governance", "distance": 0.657097}, {"pk": "471307337646428307", "text": "升级完成后先验证基础查询，再开启 Storage V3 并复测延迟。", "category": "upgrade", "distance": 0.505578}, {"pk": "471307337646428299", "text": "快照是某个时间点的只读视图，不能替代独立备份。", "category": "storage", "distance": 0.481863}], "lc_top3_texts": ["开启 RBAC 后未授权用户建表会返回 PERMISSION_DENIED。", "升级完成后先验证基础查询，再开启 Storage V3 并复测延迟。", "快照是某个时间点的只读视图，不能替代独立备份。"], "texts_equal": true, "embed_calls_total": 5, "tokens_total": 237}
- cleanup: {"collections_left": []}
