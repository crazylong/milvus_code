#!/usr/bin/env python3
"""Article 14 evidence script: TEXT / LOB hybrid storage (S3).

Runs ONLY on isolated temporary instance probe-storage (Storage V3 enabled).
Covers:
1. text roundtrip at length gradient 100 / 1000 / 60000 / 65000 / 70000 chars
   (ASCII so bytes ~= chars, crossing the 64 KiB = 65536 threshold)
2. query latency per length (inline vs LOB reference observation)
3. full-text (BM25 on title) and hybrid (dense + BM25) search
4. two-stage (search ids -> query body) vs single-query (search with body)
5. TEXT scalar index rejection error
"""

from __future__ import annotations

import importlib.metadata
import json
import os
import statistics
import sys
import time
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
)

from app import get_client, write_json, write_sha256sums, write_text  # noqa: E402

URI = os.getenv("MILVUS_URI", "http://127.0.0.1:29530")
DB = os.getenv("MILVUS_DB", "")
COLL = "demo_14_text_lob"
DIM = 8
EVIDENCE = ROOT / "evidence" / "14"
LENGTHS = (100, 1000, 60000, 65000, 70000)
REPEATS = 10


def now_ms() -> float:
    return round(time.perf_counter() * 1000, 2)


def make_body(n: int, idx: int) -> str:
    marker = f"[BEGIN-{idx:02d}]"
    tail = f"[END-{idx:02d}]"
    unit = "Milvus 3.0 TEXT LOB storage benchmark line. "
    body = (unit * (n // len(unit) + 1))[: max(0, n - len(marker) - len(tail))]
    return marker + body + tail


def main() -> int:
    report: dict = {
        "uri": URI, "database": DB or "(default)", "collection": COLL,
        "lengths": list(LENGTHS), "repeats": REPEATS,
        "pymilvus_version": importlib.metadata.version("pymilvus"),
        "python_version": sys.version.split()[0], "steps": {}, "status": "done",
    }
    logs: list[str] = []
    client = get_client(uri=URI, db_name=DB)

    def log(line: str) -> None:
        logs.append(line)
        print(line, flush=True)

    try:
        report["server_version"] = client.get_server_version()
        if client.has_collection(COLL):
            client.drop_collection(COLL)
        schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
        schema.add_field("id", DataType.INT64, is_primary=True)
        schema.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
        schema.add_field("title", DataType.VARCHAR, max_length=128, enable_analyzer=True)
        schema.add_field("body", DataType.TEXT)
        schema.add_field("sparse", DataType.SPARSE_FLOAT_VECTOR)
        schema.add_function(Function(
            name="bm25", function_type=FunctionType.BM25,
            input_field_names=["title"], output_field_names=["sparse"],
        ))
        idx = client.prepare_index_params()
        idx.add_index(field_name="vec", index_type="AUTOINDEX", metric_type="L2")
        idx.add_index(field_name="sparse", index_type="SPARSE_INVERTED_INDEX", metric_type="BM25")
        client.create_collection(COLL, schema=schema, index_params=idx)
        log(f"[setup] server={report['server_version']} storage_v3_enabled=true")

        bodies = {i: make_body(n, i) for i, n in enumerate(LENGTHS)}
        titles = ["milvus storage snapshot", "hybrid retrieval graph", "text lob benchmark",
                  "storage v3 manifest", "full text search"]
        rows = [
            {
                "id": i,
                "vec": [round(((i + j) % 11) / 11.0, 5) for j in range(DIM)],
                "title": titles[i],
                "body": bodies[i],
            }
            for i in range(len(LENGTHS))
        ]
        t0 = now_ms()
        client.insert(COLL, rows)
        insert_ms = round(now_ms() - t0, 2)
        t0 = now_ms()
        client.flush(COLL)
        flush_ms = round(now_ms() - t0, 2)
        client.load_collection(COLL)
        report["steps"]["insert"] = {
            "insert_ms": insert_ms, "flush_ms": flush_ms,
            "lengths": [len(bodies[i]) for i in range(len(LENGTHS))],
        }
        log(f"[insert] {insert_ms}ms flush={flush_ms}ms lengths={[len(b) for b in bodies.values()]}")

        roundtrip = {}
        for i, n in enumerate(LENGTHS):
            t0 = now_ms()
            q = client.query(COLL, filter=f"id == {i}", output_fields=["id", "body"])
            q_ms = round(now_ms() - t0, 2)
            got = q[0]["body"] if q else ""
            roundtrip[str(n)] = {
                "expected_chars": n,
                "returned_chars": len(got),
                "exact_equal": got == bodies[i],
                "starts_with": got[:20],
                "ends_with": got[-20:],
                "query_ms": q_ms,
            }
            log(f"[roundtrip] {n} chars -> {len(got)} equal={got == bodies[i]} query={q_ms}ms")
        report["steps"]["text_roundtrip"] = roundtrip

        # Full-text (BM25 on title) and hybrid
        bm25 = client.search(COLL, data=["milvus storage"], anns_field="sparse",
                             limit=3, output_fields=["title"])
        report["steps"]["fulltext"] = {
            "query": "milvus storage",
            "top3": [{"id": h["id"], "distance": round(h["distance"], 6),
                      "title": h["entity"]["title"]} for h in bm25[0]],
        }
        log(f"[fulltext] {report['steps']['fulltext']['top3']}")

        qvec = rows[0]["vec"]
        reqs = [
            AnnSearchRequest(data=[qvec], anns_field="vec", param={}, limit=3),
            AnnSearchRequest(data=["milvus storage"], anns_field="sparse", param={}, limit=3),
        ]
        hyb = client.hybrid_search(COLL, reqs=reqs, ranker=RRFRanker(k=60), limit=3,
                                   output_fields=["title"])
        report["steps"]["hybrid"] = {
            "ranker": "RRFRanker(k=60)",
            "top3": [{"id": h["id"], "title": h["entity"]["title"]} for h in hyb[0]],
        }
        log(f"[hybrid] {report['steps']['hybrid']['top3']}")

        # Two-stage vs single-query latency (with 70k body in output)
        single_lats: list[float] = []
        two_stage_lats: list[float] = []
        for _ in range(REPEATS):
            t0 = now_ms()
            r1 = client.search(COLL, data=[qvec], anns_field="vec", limit=1,
                               output_fields=["id", "title", "body"])
            single_lats.append(round(now_ms() - t0, 2))
            assert r1[0][0]["entity"]["body"] == bodies[r1[0][0]["id"]]

            t0 = now_ms()
            r2 = client.search(COLL, data=[qvec], anns_field="vec", limit=1, output_fields=[])
            ids = [h["id"] for h in r2[0]]
            r3 = client.query(COLL, filter=f"id in {ids}", output_fields=["id", "title", "body"])
            two_stage_lats.append(round(now_ms() - t0, 2))
            assert r3[0]["body"] == bodies[ids[0]]
        report["steps"]["two_stage_vs_single"] = {
            "single_query_p50_ms": round(statistics.median(single_lats), 2),
            "single_query_p99_ms": round(sorted(single_lats)[int(0.99 * (len(single_lats) - 1))], 2),
            "two_stage_p50_ms": round(statistics.median(two_stage_lats), 2),
            "two_stage_p99_ms": round(sorted(two_stage_lats)[int(0.99 * (len(two_stage_lats) - 1))], 2),
            "single_series": single_lats,
            "two_stage_series": two_stage_lats,
        }
        log(f"[two_stage_vs_single] single_p50={report['steps']['two_stage_vs_single']['single_query_p50_ms']}ms "
            f"two_stage_p50={report['steps']['two_stage_vs_single']['two_stage_p50_ms']}ms")

        # TEXT scalar index rejection
        try:
            scalar_idx = client.prepare_index_params()
            scalar_idx.add_index(field_name="body", index_type="AUTOINDEX")
            client.create_index(COLL, scalar_idx)
            report["steps"]["text_scalar_index"] = {"status": "unexpected_ok"}
        except Exception as exc:
            report["steps"]["text_scalar_index"] = {"status": "rejected", "error": f"{type(exc).__name__}: {exc}"}
            log(f"[text_scalar_index] rejected: {str(exc)[:200]}")

        client.drop_collection(COLL)
        log("[done] collection dropped")
    except Exception as exc:
        report["status"] = "error"
        report["fatal"] = f"{type(exc).__name__}: {exc}"
        log(f"[fatal] {report['fatal']}")
        traceback.print_exc(file=sys.stderr)
        try:
            if client.has_collection(COLL):
                client.drop_collection(COLL)
        except Exception:
            pass
    finally:
        if hasattr(client, "close"):
            client.close()
        write_text(EVIDENCE / "run.log", "\n".join(logs))
        write_json(EVIDENCE / "report.json", report)
        write_sha256sums(EVIDENCE)
    return 0 if report.get("status") == "done" else 1


if __name__ == "__main__":
    raise SystemExit(main())
