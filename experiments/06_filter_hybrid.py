#!/usr/bin/env python3
"""Article 06 evidence script: filter, range search, BM25 and hybrid (S3).

Runs on the main instance in demo_blog using only demo_06_* collections.
Covers:
1. filter shortfall: filtered search with limit=10 when only 3 rows match
2. range search: pymilvus 3.0.5 has no MilvusClient.range_search; uses
   search_params={"radius", "range_filter"} + anns_field, plus a control
   showing top-level radius kwarg is ignored
3. BM25 Function on VARCHAR with enable_analyzer=True (sparse output field)
4. hybrid_search with RRFRanker vs WeightedRanker at two weight settings
5. TEXT_MATCH attempt (requires TEXT/Storage V3 -> exact error recorded)
6. explicit partitions and partition_key_field schema
"""

from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pymilvus import (  # noqa: E402
    AnnSearchRequest,
    DataType,
    Function,
    FunctionType,
    RRFRanker,
    WeightedRanker,
)

from app import get_client, write_json, write_sha256sums, write_text  # noqa: E402

EVIDENCE = ROOT / "evidence" / "06"
COLL_MAIN = "demo_06_filter_hybrid"
COLL_PARTKEY = "demo_06_partition_key"
DIM = 8
ROWS = 100


def make_rows() -> list[dict]:
    rows: list[dict] = []
    for k in range(ROWS):
        cat = "rare" if k < 3 else "common"
        text = ("milvus storage parquet " if k % 2 == 0 else "hybrid retrieval graph ") + f"doc{k:03d}"
        rows.append({
            "id": k,
            "vec": [round(((k + j) % 11) / 11.0, 5) for j in range(DIM)],
            "text": text,
            "category": cat,
            "score": k,
        })
    return rows


def main() -> int:
    report: dict = {"status": "done", "steps": {}}
    logs: list[str] = []
    client = get_client()

    def log(line: str) -> None:
        logs.append(line)
        print(line, flush=True)

    def clean(name: str) -> None:
        try:
            if client.has_collection(name):
                client.drop_collection(name)
        except Exception:
            pass

    try:
        report["server_version"] = client.get_server_version()
        clean(COLL_MAIN)
        clean(COLL_PARTKEY)

        schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
        schema.add_field("id", DataType.INT64, is_primary=True)
        schema.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
        schema.add_field("sparse", DataType.SPARSE_FLOAT_VECTOR)
        schema.add_field("text", DataType.VARCHAR, max_length=256, enable_analyzer=True)
        schema.add_field("category", DataType.VARCHAR, max_length=32)
        schema.add_field("score", DataType.INT64)
        schema.add_function(Function(
            name="bm25", function_type=FunctionType.BM25,
            input_field_names=["text"], output_field_names=["sparse"],
        ))
        idx = client.prepare_index_params()
        idx.add_index(field_name="vec", index_type="FLAT", metric_type="L2")
        idx.add_index(field_name="sparse", index_type="SPARSE_INVERTED_INDEX", metric_type="BM25")
        client.create_collection(COLL_MAIN, schema=schema, index_params=idx)
        rows = make_rows()
        client.insert(COLL_MAIN, rows)
        client.flush(COLL_MAIN)
        client.load_collection(COLL_MAIN)
        q = rows[0]["vec"]
        log(f"[setup] rows={len(rows)} rare=3")

        # 1. filter shortfall (candidate set smaller than limit)
        unfiltered = client.search(COLL_MAIN, data=[q], anns_field="vec", limit=10, output_fields=["category"])
        filtered = client.search(COLL_MAIN, data=[q], anns_field="vec", limit=10,
                                 filter='category == "rare"', output_fields=["category"])
        report["steps"]["filter_shortfall"] = {
            "unfiltered_hits": len(unfiltered[0]),
            "filtered_limit": 10,
            "filtered_hits": len(filtered[0]),
            "filtered_ids": [h["id"] for h in filtered[0]],
            "rare_row_count": 3,
        }
        log(f"[filter_shortfall] unfiltered={len(unfiltered[0])} filtered={len(filtered[0])} "
            f"ids={[h['id'] for h in filtered[0]]}")

        # 2. range search via search_params radius/range_filter
        range_results = {}
        for label, sp in (
            ("radius_0.4", {"radius": 0.4}),
            ("radius_1.32", {"radius": 1.32}),
            ("radius_1.34", {"radius": 1.34}),
            ("annulus_1.33_1.34", {"radius": 1.34, "range_filter": 1.33}),
        ):
            r = client.search(COLL_MAIN, data=[q], anns_field="vec", limit=100, search_params=sp)
            range_results[label] = {
                "search_params": sp,
                "hits": len(r[0]),
                "ids": [h["id"] for h in r[0]][:10],
                "distances": sorted({round(h["distance"], 4) for h in r[0]}),
            }
            log(f"[range:{label}] hits={len(r[0])} d={range_results[label]['distances']}")
        # Control: top-level radius kwarg is ignored
        r_kw = client.search(COLL_MAIN, data=[q], anns_field="vec", limit=100, radius=0.4)
        range_results["top_level_radius_0.4_control"] = {
            "hits": len(r_kw[0]),
            "note": "顶层 radius 参数被忽略（返回全部 100 条），与 search_params radius=0.4 的 10 条形成对照",
        }
        log(f"[range:top_level_radius_0.4_control] hits={len(r_kw[0])}")
        report["steps"]["range_search"] = {
            "api_note": "pymilvus 3.0.5 无 MilvusClient.range_search，使用 search_params radius/range_filter",
            "cases": range_results,
        }

        # 3. BM25 Function search
        bm25 = client.search(COLL_MAIN, data=["milvus storage"], anns_field="sparse",
                             limit=5, output_fields=["text"])
        bm25_ids = [h["id"] for h in bm25[0]]
        bm25_texts = [h["entity"]["text"] for h in bm25[0]]
        try:
            client.search(COLL_MAIN, data=[{0: 1.0, 1: 1.0}], anns_field="sparse", limit=5)
            bm25_error = {"status": "unexpected_ok"}
        except Exception as exc:
            bm25_error = {"status": "rejected", "error": f"{type(exc).__name__}: {exc}"}
        dense_only = client.search(COLL_MAIN, data=[q], anns_field="vec", limit=5, output_fields=["text"])
        report["steps"]["bm25"] = {
            "function": "Function(name='bm25', function_type=FunctionType.BM25, input=['text'], output=['sparse'])",
            "index": "sparse SPARSE_INVERTED_INDEX BM25",
            "query_text": "milvus storage",
            "bm25_top5_ids": bm25_ids,
            "bm25_top5_texts": bm25_texts,
            "dense_top5_ids": [h["id"] for h in dense_only[0]],
            "dense_top5_texts": [h["entity"]["text"] for h in dense_only[0]],
            "sparse_dict_query": bm25_error,
        }
        log(f"[bm25] ids={bm25_ids} dense={[h['id'] for h in dense_only[0]]}")

        # 4. hybrid_search + rankers
        reqs = [
            AnnSearchRequest(data=[q], anns_field="vec", param={}, limit=5),
            AnnSearchRequest(data=["milvus storage"], anns_field="sparse", param={}, limit=5),
        ]
        hybrid = {}
        for label, ranker in (
            ("RRF_k60", RRFRanker(k=60)),
            ("Weighted_0.7_0.3", WeightedRanker(0.7, 0.3)),
            ("Weighted_0.2_0.8", WeightedRanker(0.2, 0.8)),
        ):
            try:
                r = client.hybrid_search(COLL_MAIN, reqs=reqs, ranker=ranker, limit=5,
                                         output_fields=["text", "category"])
                hybrid[label] = [h["id"] for h in r[0]]
                log(f"[hybrid:{label}] {hybrid[label]}")
            except Exception as exc:
                hybrid[label] = {"error": f"{type(exc).__name__}: {exc}"}
                log(f"[hybrid:{label}] ERR {str(exc)[:200]}")
        report["steps"]["hybrid"] = hybrid

        # 5. TEXT_MATCH attempt on VARCHAR with analyzer
        try:
            tm = client.query(COLL_MAIN, filter='TEXT_MATCH(text, "milvus")',
                              output_fields=["id"], limit=5)
            text_match = {"status": "ok", "ids": [r["id"] for r in tm]}
        except Exception as exc:
            text_match = {"status": "error", "error": f"{type(exc).__name__}: {exc}"}
        report["steps"]["text_match"] = text_match
        log(f"[text_match] {str(text_match)[:200]}")

        # 6. explicit partitions and partition_key_field
        part_names_before = client.list_partitions(COLL_MAIN)
        client.create_partition(COLL_MAIN, "p_rare")
        client.create_partition(COLL_MAIN, "p_common")
        client.insert(COLL_MAIN, [r for r in rows if r["category"] == "rare"], partition_name="p_rare")
        client.insert(COLL_MAIN, [r for r in rows if r["category"] == "common"], partition_name="p_common")
        client.flush(COLL_MAIN)
        r_rare = client.search(COLL_MAIN, data=[q], anns_field="vec", limit=5, partition_names=["p_rare"])
        report["steps"]["partitions"] = {
            "before": part_names_before,
            "after": client.list_partitions(COLL_MAIN),
            "search_p_rare_ids": [h["id"] for h in r_rare[0]],
        }
        log(f"[partitions] {report['steps']['partitions']}")

        try:
            pk_schema = client.create_schema(auto_id=False, enable_dynamic_field=False,
                                             partition_key_field="category")
            pk_schema.add_field("id", DataType.INT64, is_primary=True)
            pk_schema.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
            pk_schema.add_field("category", DataType.VARCHAR, max_length=32)
            pk_idx = client.prepare_index_params()
            pk_idx.add_index(field_name="vec", index_type="AUTOINDEX", metric_type="L2")
            client.create_collection(COLL_PARTKEY, schema=pk_schema, index_params=pk_idx, num_partitions=4)
            report["steps"]["partition_key"] = {
                "status": "supported",
                "partitions": client.list_partitions(COLL_PARTKEY),
            }
            log(f"[partition_key] {report['steps']['partition_key']}")
        except Exception as exc:
            report["steps"]["partition_key"] = {"status": "error", "error": f"{type(exc).__name__}: {exc}"}
            log(f"[partition_key] ERR {str(exc)[:200]}")
    except Exception as exc:
        report["status"] = "error"
        report["fatal"] = f"{type(exc).__name__}: {exc}"
        log(f"[fatal] {report['fatal']}")
        traceback.print_exc(file=sys.stderr)
    finally:
        clean(COLL_MAIN)
        clean(COLL_PARTKEY)
        log("[done] demo_06_* collections dropped")
        write_text(EVIDENCE / "run.log", "\n".join(logs))
        write_json(EVIDENCE / "report.json", report)
        write_sha256sums(EVIDENCE)
    return 0 if report.get("status") == "done" else 1


if __name__ == "__main__":
    raise SystemExit(main())
