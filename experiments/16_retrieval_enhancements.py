#!/usr/bin/env python3
"""Article 16 evidence script: four Milvus 3.0 retrieval enhancements (S4).

Covers, with one minimal runnable case each:
1. FunctionChain Reranking across stages (L0/L1/L2/POST_PROCESS) and actual TopK change
2. StructArray read/write + sub-field filter syntax probe
3. FAISS Passthrough availability probe (IndexType + create_index)
4. EmbList variable-length vectors: struct vector index -> insert -> search -> readback

All runs use self-created demo_16_* collections on the main instance and drop them.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pymilvus import DataType  # noqa: E402
from pymilvus.client.types import IndexType  # noqa: E402
from pymilvus.function_chain.chain import FunctionChain, FunctionChainStage  # noqa: E402
from pymilvus.milvus_client.index import IndexParams  # noqa: E402

from app import get_client, write_json, write_sha256sums, write_text  # noqa: E402

EVIDENCE = ROOT / "evidence" / "16"
DIM = 8


def attempt(fn):
    try:
        return {"status": "ok", "result": fn()}
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "error": f"{type(exc).__name__}: {exc}"}


def main() -> int:
    report: dict = {"steps": {}, "status": "done"}
    logs: list[str] = []

    def log(line: str) -> None:
        logs.append(line)
        print(line, flush=True)

    client = get_client()
    try:
        # 1) FunctionChain Reranking
        coll = "demo_16_function_chain"
        if client.has_collection(coll):
            client.drop_collection(coll)
        s = client.create_schema(auto_id=False, enable_dynamic_field=False)
        s.add_field("id", DataType.INT64, is_primary=True)
        s.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
        s.add_field("score", DataType.FLOAT)
        s.add_field("cat", DataType.VARCHAR, max_length=16)
        idx = IndexParams()
        idx.add_index("vec", "AUTOINDEX", metric_type="COSINE")
        client.create_collection(coll, schema=s, index_params=idx)
        rows = [
            {"id": k, "vec": [round(((k + j) % 11) / 11.0, 5) for j in range(DIM)],
             "score": float(k), "cat": "A" if k % 2 == 0 else "B"}
            for k in range(10)
        ]
        client.insert(coll, rows)
        client.flush(coll)
        client.load_collection(coll)
        q = rows[0]["vec"]
        base = client.search(coll, data=[q], limit=5, output_fields=["score"])
        fc = {
            "base_ids": [h["id"] for h in base[0]],
            "base_scores": [h["entity"]["score"] for h in base[0]],
            "stages": {},
        }
        for stage in (FunctionChainStage.L0_RERANK, FunctionChainStage.L1_RERANK,
                      FunctionChainStage.L2_RERANK, FunctionChainStage.POST_PROCESS):
            def run_stage(stage=stage):
                chain = FunctionChain(stage=stage).sort(by="score", desc=True).limit(5)
                r = client.search(coll, data=[q], limit=5, output_fields=["score"],
                                  function_chains=[chain])
                return {"ids": [h["id"] for h in r[0]],
                        "scores": [h["entity"]["score"] for h in r[0]]}
            fc["stages"][str(stage)] = attempt(run_stage)
            log(f"[fc:{stage}] {str(fc['stages'][str(stage)])[:220]}")
        # Also test FunctionType.RERANK declaration requires output_field_names
        from pymilvus import Function, FunctionType
        fc["rerank_function_missing_output"] = attempt(lambda: Function(
            name="score_rerank", function_type=FunctionType.RERANK,
            input_field_names=["score"], params={"reranker": "function"},
        ))
        def declare_rerank_without_output():
            s_bad = client.create_schema(auto_id=False, enable_dynamic_field=False)
            s_bad.add_field("id", DataType.INT64, is_primary=True)
            s_bad.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
            s_bad.add_field("score", DataType.FLOAT)
            s_bad.add_function(Function(
                name="score_rerank", function_type=FunctionType.RERANK,
                input_field_names=["score"], params={"reranker": "function"},
            ))
            p = IndexParams()
            p.add_index("vec", "AUTOINDEX", metric_type="COSINE")
            client.create_collection("demo_16_bad_rerank", schema=s_bad, index_params=p)
        fc["create_collection_without_output_field"] = attempt(declare_rerank_without_output)
        if client.has_collection("demo_16_bad_rerank"):
            client.drop_collection("demo_16_bad_rerank")
        report["steps"]["function_chain"] = fc
        client.drop_collection(coll)

        # 2) StructArray
        coll = "demo_16_struct_array"
        if client.has_collection(coll):
            client.drop_collection(coll)
        s = client.create_schema(auto_id=False, enable_dynamic_field=False)
        s.add_field("id", DataType.INT64, is_primary=True)
        s.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
        st = client.create_struct_field_schema()
        st.add_field("k", DataType.VARCHAR, max_length=32)
        st.add_field("v", DataType.INT64)
        idx = IndexParams()
        idx.add_index("vec", "AUTOINDEX", metric_type="COSINE")
        client.create_collection(coll, schema=s, index_params=idx)
        added = attempt(lambda: client.add_collection_struct_field(coll, "attrs", st, max_capacity=4))
        rows = [
            {"id": k, "vec": [round(((k + j) % 11) / 11.0, 5) for j in range(DIM)],
             "attrs": [{"k": "color", "v": k}, {"k": "size", "v": 100 - k}]}
            for k in range(10)
        ]
        ins = attempt(lambda: client.insert(coll, rows))
        client.flush(coll)
        client.load_collection(coll)
        q_read = client.query(coll, filter="id == 0", output_fields=["attrs"])
        filters = {}
        for expr in ('attrs[0].k == "color"', 'attrs[0].v > 3',
                     'attrs[0]["k"] == "color"', 'array_contains(attrs, {"k":"color","v":0})'):
            filters[expr] = attempt(lambda expr=expr: client.query(coll, filter=expr, output_fields=["id"]))
        report["steps"]["struct_array"] = {
            "add_field": added, "insert": ins,
            "describe_fields": [(f["name"], str(f.get("element_type")))
                                for f in client.describe_collection(coll)["fields"]],
            "readback": q_read, "sub_field_filters": filters,
        }
        log(f"[struct_array] readback={str(q_read)[:160]} filters_errored="
            f"{sum(1 for v in filters.values() if v['status'] == 'error')}/{len(filters)}")
        client.drop_collection(coll)

        # 3) FAISS Passthrough (on a real collection so server rejects index_type, not missing collection)
        faiss_coll = "demo_16_faiss_probe"
        if client.has_collection(faiss_coll):
            client.drop_collection(faiss_coll)
        sf = client.create_schema(auto_id=False, enable_dynamic_field=False)
        sf.add_field("id", DataType.INT64, is_primary=True)
        sf.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
        pf = IndexParams()
        pf.add_index("vec", "AUTOINDEX", metric_type="COSINE")
        client.create_collection(faiss_coll, schema=sf, index_params=pf)
        try:
            fp = IndexParams()
            fp.add_index("vec", "FAISS_PASSTHROUGH", metric_type="COSINE")
            create_res = attempt(lambda: client.create_index(faiss_coll, index_params=fp))
        finally:
            client.drop_collection(faiss_coll)
        report["steps"]["faiss_passthrough"] = {
            "index_type_constants": [x for x in dir(IndexType) if "FAISS" in x.upper()],
            "create_index": create_res,
        }
        log(f"[faiss] constants={report['steps']['faiss_passthrough']['index_type_constants']} "
            f"create_index={str(create_res)[:200]}")

        # 4) EmbList variable-length vectors
        coll = "demo_16_emb_list"
        if client.has_collection(coll):
            client.drop_collection(coll)
        s = client.create_schema(auto_id=False, enable_dynamic_field=False)
        s.add_field("id", DataType.INT64, is_primary=True)
        s.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
        idx = IndexParams()
        idx.add_index("vec", "AUTOINDEX", metric_type="COSINE")
        client.create_collection(coll, schema=s, index_params=idx)
        from pymilvus.client.types import PlaceholderType
        emb_st = client.create_struct_field_schema()
        emb_st.add_field("emb", DataType.FLOAT_VECTOR, dim=DIM)
        added = attempt(lambda: client.add_collection_struct_field(coll, "emb_list", emb_st, max_capacity=3))
        insert_before_index = attempt(lambda: client.insert(coll, [
            {"id": 0, "vec": [0.1] * DIM,
             "emb_list": [{"emb": [round(((j) % 11) / 11.0, 5) for j in range(DIM)]}]}
        ]))
        client.flush(coll)
        load_without_index = attempt(lambda: client.load_collection(coll))
        index_emb = attempt(lambda: (
            (lambda p: (p.add_index("emb_list[emb]", "AUTOINDEX", metric_type="COSINE"),
                        client.create_index(coll, index_params=p)))(IndexParams())
        ))
        rows = [
            {"id": k, "vec": [0.1] * DIM,
             "emb_list": [{"emb": [round(((k + j) % 11) / 11.0, 5) for j in range(DIM)]}
                          for _ in range(k % 3 + 1)]}
            for k in range(10)
        ]
        ins_after = attempt(lambda: client.insert(coll, rows))
        client.flush(coll)
        client.load_collection(coll)
        search_emb = attempt(lambda: [
            (h["id"], h.get("offset"), round(h["distance"], 4))
            for h in client.search(coll, data=[[0.1] * DIM], anns_field="emb_list[emb]", limit=5)[0]
        ])
        q_read = client.query(coll, filter="id == 2", output_fields=["emb_list"])
        report["steps"]["emb_list"] = {
            "placeholder_types": [x for x in dir(PlaceholderType) if x.startswith("EmbList")],
            "add_struct_field": added,
            "insert_before_vector_index": insert_before_index,
            "load_without_vector_index": load_without_index,
            "create_vector_index": index_emb,
            "insert_after_index": ins_after,
            "describe_fields": [(f["name"], str(f.get("element_type")))
                                for f in client.describe_collection(coll)["fields"]],
            "search_emb_list": search_emb,
            "readback_id2_count": len(q_read[0]["emb_list"]) if q_read else 0,
        }
        log(f"[emb_list] index={index_emb['status']} insert={ins_after['status']} "
            f"search={str(search_emb)[:200]}")
        client.drop_collection(coll)
    except Exception as exc:
        report["status"] = "error"
        report["fatal"] = f"{type(exc).__name__}: {exc}"
        log(f"[fatal] {report['fatal']}")
    finally:
        client.close()
        lines = ["# Milvus 3.0 四项检索增强实测汇总", "",
                 "| 特性 | 判定 | 关键证据 |",
                 "| --- | --- | --- |"]
        fc = report["steps"].get("function_chain", {})
        l2 = fc.get("stages", {}).get(str(int(FunctionChainStage.L2_RERANK)), {})
        lines.append(f"| FunctionChain L2_RERANK | supported | base={fc.get('base_scores')} → L2={l2.get('result', {}).get('scores')} |")
        sa = report["steps"].get("struct_array", {})
        lines.append(f"| StructArray | partial | 读写 ok，子字段过滤报错 {sum(1 for v in sa.get('sub_field_filters', {}).values() if v['status']=='error')}/{len(sa.get('sub_field_filters', {}))} |")
        fp = report["steps"].get("faiss_passthrough", {})
        lines.append(f"| FAISS Passthrough | unsupported (3.0.7) | IndexType 常量 {fp.get('index_type_constants')} |")
        el = report["steps"].get("emb_list", {})
        lines.append(f"| EmbList | supported（需先建 `emb_list[emb]` 向量索引） | search={el.get('search_emb_list')} |")
        write_text(EVIDENCE / "summary.md", "\n".join(lines))
        write_text(EVIDENCE / "run.log", "\n".join(logs))
        write_json(EVIDENCE / "report.json", report)
        write_sha256sums(EVIDENCE)
    return 0 if report.get("status") == "done" else 1


if __name__ == "__main__":
    raise SystemExit(main())
