"""T1.4 高级特性补充探针（probe-features 临时实例，Storage V3 开启）。

覆盖：SearchAggregation 分面、group_by_field、FunctionChain + FunctionType.RERANK、
StructArray、EmbList、FAISS Passthrough、TEXT 64 KiB LOB 阈值。
所有输出为「支持 / 部分支持 / 不支持 + 原始报错」，不触碰主实例。
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone

from pymilvus import DataType, Function, FunctionType, MilvusClient
from pymilvus.client.search_aggregation import SearchAggregation
from pymilvus.milvus_client.index import IndexParams
from pymilvus.function_chain.chain import FunctionChain, FunctionChainStage

DIM = 8
COLL = "demo_adv_probe"


def attempt(fn):
    try:
        return {"status": "ok", "result": fn()}
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "error": f"{type(exc).__name__}: {str(exc)[:500]}"}


def main() -> None:
    uri = os.environ.get("MILVUS_URI", "http://127.0.0.1:29530")
    c = MilvusClient(uri=uri, db_name="")
    report: dict = {
        "date_utc": datetime.now(timezone.utc).isoformat(),
        "uri": uri,
        "instance": "probe-features (T0.11 temporary, useLoonFFI=true)",
        "steps": {},
    }

    try:
        # 基础集合：category / score / vec / text
        schema = MilvusClient.create_schema(auto_id=False, enable_dynamic_field=False)
        schema.add_field("id", DataType.INT64, is_primary=True)
        schema.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
        schema.add_field("category", DataType.VARCHAR, max_length=64)
        schema.add_field("score", DataType.FLOAT)
        schema.add_field("text", DataType.TEXT, enable_analyzer=True)
        c.create_collection(COLL, schema=schema)
        p = IndexParams()
        p.add_index("vec", "AUTOINDEX", metric_type="COSINE")
        c.create_index(COLL, index_params=p)
        rows = [
            {"id": i, "vec": [float(i)] * DIM, "category": ["A", "B", "A", "B"][i % 4], "score": float(i), "text": f"milvus storage engine number {i}"}
            for i in range(8)
        ]
        c.insert(COLL, rows)
        c.load_collection(COLL)
        report["steps"]["setup"] = {"status": "ok", "rows": len(rows)}

        # 1) SearchAggregation（正确 metrics 格式：{alias: {op: field}}）
        agg = SearchAggregation(
            fields=["category"],
            size=10,
            metrics={"cnt": {"count": "*"}, "avg_score": {"avg": "score"}},
            order=[{"cnt": "desc"}],
        )
        def agg_test():
            res = c.search(COLL, data=[[0.1] * DIM], limit=5, search_aggregation=agg)
            return {
                "hits": str(res)[:300],
                "agg_buckets": [str(b) for b in (getattr(res, "agg_buckets", []) or [[]])[0]],
            }

        report["steps"]["search_aggregation"] = attempt(agg_test)

        # 2) search group_by_field（顶层 kwarg，由 Prepare 注入 search_params）
        report["steps"]["search_group_by_field"] = attempt(
            lambda: c.search(
                COLL,
                data=[[0.1] * DIM],
                limit=5,
                output_fields=["id", "category"],
                group_by_field="category",
                strict_group_size=True,
            )
        )
        # 3) query group_by_field / group_by
        for key, kw in [
            ("query_group_by_field", {"group_by_field": "category"}),
            ("query_group_by", {"group_by": "category"}),
        ]:
            report["steps"][key] = attempt(
                lambda kw=kw: c.query(COLL, filter="id >= 0", output_fields=["id", "category"], limit=10, **kw)
            )

        # 4) FunctionType.RERANK + FunctionChain（L1_RERANK）
        def fn_chain_test():
            rerank_fn = Function(
                name="score_rerank",
                function_type=FunctionType.RERANK,
                input_field_names=["score"],
                params={"reranker": "function"},
            )
            chain = FunctionChain(stage=FunctionChainStage.L1_RERANK)
            chain.sort(by="score", desc=True).limit(5)
            res = c.search(
                COLL,
                data=[[0.1] * DIM],
                limit=5,
                output_fields=["id", "score"],
                function_chains=[chain],
            )
            return {"function": str(rerank_fn), "chain_stage": str(chain.stage), "search": str(res)[:500]}

        report["steps"]["function_rerank_chain"] = attempt(fn_chain_test)

        # 5) StructArray（StructFieldSchema + add_collection_struct_field）
        def struct_test():
            st = c.create_struct_field_schema()
            st.add_field("k", DataType.VARCHAR, max_length=32)
            st.add_field("v", DataType.INT64)
            c.add_collection_struct_field(COLL, "attrs", st, max_capacity=4)
            res = c.describe_collection(COLL)
            return str(res)[:800]

        report["steps"]["struct_array"] = attempt(struct_test)

        def struct_insert_query():
            ins = c.insert(COLL, [{"id": 100, "vec": [0.2] * DIM, "category": "C", "score": 99.0, "text": "struct row", "attrs": [{"k": "a", "v": 1}, {"k": "b", "v": 2}]}])
            c.flush(COLL)
            c.load_collection(COLL)
            return {"insert": str(ins)[:200], "rows": c.query(COLL, filter="id == 100", output_fields=["id", "attrs"])}

        report["steps"]["struct_insert_query"] = attempt(struct_insert_query)

        # 6) TEXT 64 KiB 阈值：写入 1000 字符与 70000 字符
        for size in [1000, 70000]:
            def text_insert(size=size):
                ins = c.insert(COLL, [{"id": 1000 + size, "vec": [0.3] * DIM, "category": "T", "score": 1.0, "text": "x" * size}])
                c.flush(COLL)
                c.load_collection(COLL)
                rows = c.query(COLL, filter=f"id == {1000 + size}", output_fields=["text"])
                return {"requested": size, "insert": str(ins)[:200], "readback_len": len(rows[0]["text"]) if rows else None}

            report["steps"][f"text_{size}"] = attempt(text_insert)

        # 7) EmbList：仅验证枚举/占位与建字段可行性（放最后，避免影响其他写入）
        def emblist_test():
            from pymilvus.client.types import PlaceholderType
            names = [x for x in dir(PlaceholderType) if x.startswith("EmbList")]
            st = c.create_struct_field_schema()
            st.add_field("emb", DataType.FLOAT_VECTOR, dim=DIM)
            c.add_collection_struct_field(COLL, "emb_list", st, max_capacity=2)
            return {"placeholder_types": names, "struct_field_added": "emb_list"}

        report["steps"]["emb_list"] = attempt(emblist_test)

        # 8) FAISS Passthrough：检查索引类型常量与服务端能否建 FAISS 索引
        from pymilvus.client.types import IndexType
        report["steps"]["faiss_index_types"] = [x for x in dir(IndexType) if "FAISS" in x.upper()]
        def faiss_create():
            fp = IndexParams()
            fp.add_index("vec", "FAISS_PASSTHROUGH", metric_type="COSINE")
            return c.create_index(COLL, index_params=fp)

        report["steps"]["faiss_passthrough_create_index"] = attempt(faiss_create)
    finally:
        if c.has_collection(COLL):
            c.drop_collection(COLL)
        c.close()

    print(json.dumps(report, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
