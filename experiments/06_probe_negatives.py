#!/usr/bin/env python3
"""Article 06 negative probes: record the three failure paths quoted in article 06.

Cases:
1. search on a collection with two dense vector fields without anns_field
2. BM25 function whose input field does not set enable_analyzer=True
3. BM25 sparse output indexed with metric_type=IP instead of BM25
"""

from __future__ import annotations

import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pymilvus import DataType, Function, FunctionType  # noqa: E402

from app import get_client, write_json, write_sha256sums, write_text  # noqa: E402

EVIDENCE = ROOT / "evidence" / "06"
COLL_MULTI = "demo_06_neg_multi"
COLL_BM25_NOANALYZER = "demo_06_neg_bm25_noanalyzer"
COLL_BM25_METRIC = "demo_06_neg_bm25_metric"
DIM = 8


def main() -> int:
    report: dict = {"status": "done", "cases": {}}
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
        for name in (COLL_MULTI, COLL_BM25_NOANALYZER, COLL_BM25_METRIC):
            clean(name)

        # 1) multiple dense vector fields, search without anns_field
        try:
            s = client.create_schema(auto_id=False, enable_dynamic_field=False)
            s.add_field("id", DataType.INT64, is_primary=True)
            s.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
            s.add_field("vec2", DataType.FLOAT_VECTOR, dim=DIM)
            idx = client.prepare_index_params()
            idx.add_index(field_name="vec", index_type="FLAT", metric_type="L2")
            idx.add_index(field_name="vec2", index_type="FLAT", metric_type="L2")
            client.create_collection(COLL_MULTI, schema=s, index_params=idx)
            client.insert(COLL_MULTI, [{"id": 0, "vec": [0.1] * DIM, "vec2": [0.2] * DIM}])
            client.flush(COLL_MULTI)
            client.load_collection(COLL_MULTI)
            res = client.search(COLL_MULTI, data=[[0.1] * DIM], limit=2, output_fields=[])
            report["cases"]["multi_vector_without_anns_field"] = {
                "status": "unexpected_ok", "hits": len(res[0]),
            }
            log("[multi] search without anns_field -> unexpected_ok")
        except Exception as exc:
            report["cases"]["multi_vector_without_anns_field"] = {
                "status": "error", "error": f"{type(exc).__name__}: {str(exc)[:400]}",
            }
            log(f"[multi] search without anns_field -> {str(exc)[:240]}")

        # 2) BM25 input field without enable_analyzer
        try:
            s = client.create_schema(auto_id=False, enable_dynamic_field=False)
            s.add_field("id", DataType.INT64, is_primary=True)
            s.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
            s.add_field("text", DataType.VARCHAR, max_length=256)
            s.add_field("sparse", DataType.SPARSE_FLOAT_VECTOR)
            s.add_function(Function(
                name="bm25", function_type=FunctionType.BM25,
                input_field_names=["text"], output_field_names=["sparse"],
            ))
            idx = client.prepare_index_params()
            idx.add_index(field_name="vec", index_type="FLAT", metric_type="L2")
            idx.add_index(field_name="sparse", index_type="SPARSE_INVERTED_INDEX", metric_type="BM25")
            client.create_collection(COLL_BM25_NOANALYZER, schema=s, index_params=idx)
            report["cases"]["bm25_input_without_analyzer"] = {"status": "unexpected_ok"}
            log("[bm25-noanalyzer] create_collection -> unexpected_ok")
        except Exception as exc:
            report["cases"]["bm25_input_without_analyzer"] = {
                "status": "error", "error": f"{type(exc).__name__}: {str(exc)[:400]}",
            }
            log(f"[bm25-noanalyzer] -> {str(exc)[:240]}")

        # 3) sparse BM25 output indexed with metric_type=IP
        try:
            s = client.create_schema(auto_id=False, enable_dynamic_field=False)
            s.add_field("id", DataType.INT64, is_primary=True)
            s.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
            s.add_field("text", DataType.VARCHAR, max_length=256, enable_analyzer=True)
            s.add_field("sparse", DataType.SPARSE_FLOAT_VECTOR)
            s.add_function(Function(
                name="bm25", function_type=FunctionType.BM25,
                input_field_names=["text"], output_field_names=["sparse"],
            ))
            idx = client.prepare_index_params()
            idx.add_index(field_name="vec", index_type="FLAT", metric_type="L2")
            idx.add_index(field_name="sparse", index_type="SPARSE_INVERTED_INDEX", metric_type="IP")
            client.create_collection(COLL_BM25_METRIC, schema=s, index_params=idx)
            report["cases"]["sparse_index_metric_not_bm25"] = {"status": "unexpected_ok"}
            log("[bm25-metric] create_collection -> unexpected_ok")
        except Exception as exc:
            report["cases"]["sparse_index_metric_not_bm25"] = {
                "status": "error", "error": f"{type(exc).__name__}: {str(exc)[:400]}",
            }
            log(f"[bm25-metric] -> {str(exc)[:240]}")
    except Exception as exc:
        report["status"] = "error"
        report["fatal"] = f"{type(exc).__name__}: {exc}"
        log(f"[fatal] {report['fatal']}")
        traceback.print_exc(file=sys.stderr)
    finally:
        for name in (COLL_MULTI, COLL_BM25_NOANALYZER, COLL_BM25_METRIC):
            clean(name)
        log("[done] demo_06_neg_* dropped")
        write_text(EVIDENCE / "negative-probes.log", "\n".join(logs))
        write_json(EVIDENCE / "negative-probes.json", report)
        write_sha256sums(EVIDENCE)
    return 0 if report.get("status") == "done" else 1


if __name__ == "__main__":
    raise SystemExit(main())
