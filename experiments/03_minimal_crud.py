#!/usr/bin/env python3
"""Article 03 evidence script: MilvusClient minimal end-to-end loop (T2.2).

Covers: schema/fields (primary key, VARCHAR, FLOAT_VECTOR, nullable),
AUTOINDEX + COSINE, insert 1000 deterministic rows, flush/load, query,
filtered ANN search, delete, and two deliberate error messages
(dimension mismatch on insert, metric mismatch on search).

Run on the remote server with ``/opt/envs/milvus/bin/python`` and
``MILVUS_URI`` / ``MILVUS_DB`` from ``.env``. All outputs are written to
``evidence/03/`` together with ``SHA256SUMS``.
"""

from __future__ import annotations

import importlib.metadata
import json
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pymilvus import DataType  # noqa: E402

from app import get_client, get_settings, make_docs, write_json, write_sha256sums, write_text  # noqa: E402

COLL = "demo_03_minimal_crud"
DIM = 128
ROWS = 1000
SEED = 20261223
BATCH = 200
EVIDENCE = ROOT / "evidence" / "03"


def now_ms() -> float:
    return round(time.perf_counter() * 1000, 2)


def run() -> dict:
    report: dict = {
        "collection": COLL,
        "dim": DIM,
        "rows": ROWS,
        "batch": BATCH,
        "seed": SEED,
        "pymilvus_version": importlib.metadata.version("pymilvus"),
        "python_version": sys.version.split()[0],
        "steps": {},
    }
    client = get_client()
    logs: list[str] = []

    def log(line: str) -> None:
        logs.append(line)
        print(line, flush=True)

    try:
        db_name = get_settings().milvus_db
        report["steps"]["connect"] = {
            "server_version": client.get_server_version(),
            "database": db_name,
        }
        log(f"[connect] server={report['steps']['connect']['server_version']} db={db_name}")

        if client.has_collection(COLL):
            client.drop_collection(COLL)

        schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
        schema.add_field("id", DataType.INT64, is_primary=True)
        schema.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
        schema.add_field("title", DataType.VARCHAR, max_length=64)
        schema.add_field("category", DataType.VARCHAR, max_length=32, nullable=True)
        schema.add_field("score", DataType.FLOAT, nullable=True)

        index_params = client.prepare_index_params()
        index_params.add_index(field_name="vec", index_type="AUTOINDEX", metric_type="COSINE")
        t0 = now_ms()
        client.create_collection(COLL, schema=schema, index_params=index_params)
        report["steps"]["create_schema"] = {
            "fields": ["id:INT64(pk)", "vec:FLOAT_VECTOR(128)", "title:VARCHAR(64)",
                       "category:VARCHAR(32,nullable)", "score:FLOAT(nullable)"],
            "index": "vec AUTOINDEX COSINE",
            "elapsed_ms": round(now_ms() - t0, 2),
        }
        log(f"[create] {report['steps']['create_schema']['fields']} index={report['steps']['create_schema']['index']}")

        docs = make_docs(ROWS, dim=DIM, seed=SEED)
        batches = []
        for start in range(0, ROWS, BATCH):
            chunk = docs[start:start + BATCH]
            t0 = now_ms()
            client.insert(COLL, chunk)
            batches.append({"from_id": start, "count": len(chunk), "elapsed_ms": round(now_ms() - t0, 2)})
        report["steps"]["insert"] = {"total": ROWS, "batches": batches}
        log(f"[insert] total={ROWS} batches={len(batches)}")

        t0 = now_ms()
        client.flush(COLL)
        flush_ms = round(now_ms() - t0, 2)
        t0 = now_ms()
        client.load_collection(COLL)
        load_ms = round(now_ms() - t0, 2)
        stats = client.get_collection_stats(COLL)
        state = client.get_load_state(COLL)
        report["steps"]["flush_load"] = {
            "flush_ms": flush_ms,
            "load_ms": load_ms,
            "stats": stats,
            "load_state": str(state),
        }
        log(f"[flush/load] flush={flush_ms}ms load={load_ms}ms stats={stats} state={state}")

        q1 = client.query(COLL, filter="id == 0", output_fields=["id", "title", "category", "score"])
        q2 = client.query(COLL, filter='category == "storage"', limit=3,
                          output_fields=["id", "title", "category", "score"])
        report["steps"]["query"] = {"by_pk": q1, "by_category_limit3": q2}
        log(f"[query] pk={q1}")
        log(f"[query] category=storage limit3={q2}")

        t0 = now_ms()
        res = client.search(COLL, data=[docs[0]["vec"]], limit=5,
                            output_fields=["title", "category", "score"])
        search_ms = round(now_ms() - t0, 2)
        top5 = [
            {"id": h["id"], "distance": round(h["distance"], 6),
             "title": h["entity"]["title"], "category": h["entity"]["category"]}
            for h in res[0]
        ]
        report["steps"]["search"] = {"elapsed_ms": search_ms, "top5": top5}
        log(f"[search] elapsed={search_ms}ms top1={top5[0]} top5_ids={[h['id'] for h in top5]}")

        res_f = client.search(COLL, data=[docs[0]["vec"]], limit=3,
                              filter='category == "storage"',
                              output_fields=["title", "category"])
        report["steps"]["filtered_search"] = [
            {"id": h["id"], "distance": round(h["distance"], 6), "category": h["entity"]["category"]}
            for h in res_f[0]
        ]
        log(f"[search+filter] {report['steps']['filtered_search']}")

        t0 = now_ms()
        client.delete(COLL, filter="id in [0, 1, 2]")
        delete_ms = round(now_ms() - t0, 2)
        client.flush(COLL)
        q_deleted = client.query(COLL, filter="id in [0, 1, 2]", output_fields=["id"])
        res_after = client.search(COLL, data=[docs[0]["vec"]], limit=3,
                                  output_fields=["title", "category"])
        top3_after = [
            {"id": h["id"], "distance": round(h["distance"], 6), "title": h["entity"]["title"]}
            for h in res_after[0]
        ]
        report["steps"]["delete"] = {
            "elapsed_ms": delete_ms,
            "filter": "id in [0, 1, 2]",
            "query_deleted_ids": q_deleted,
            "top3_after": top3_after,
        }
        log(f"[delete] elapsed={delete_ms}ms remaining={q_deleted} top3_after={top3_after}")

        errors = {}
        try:
            client.insert(COLL, [{"id": ROWS + 1, "vec": [0.1] * 64, "title": "bad-dim"}])
            errors["dimension_mismatch"] = {"status": "unexpected_ok"}
        except Exception as exc:
            errors["dimension_mismatch"] = {
                "status": "error",
                "error_type": type(exc).__name__,
                "message": str(exc),
            }
            log(f"[error:dimension_mismatch] {type(exc).__name__}: {str(exc)}")

        try:
            client.search(COLL, data=[docs[0]["vec"]], limit=1,
                          search_params={"metric_type": "L2"})
            errors["metric_mismatch"] = {"status": "unexpected_ok"}
        except Exception as exc:
            errors["metric_mismatch"] = {
                "status": "error",
                "error_type": type(exc).__name__,
                "message": str(exc),
            }
            log(f"[error:metric_mismatch] {type(exc).__name__}: {str(exc)}")

        # Control case: pymilvus 3.0.5 accepts `params` without applying the
        # metric override, whereas `search_params` is forwarded and rejected.
        t0 = now_ms()
        res_params = client.search(COLL, data=[docs[0]["vec"]], limit=1,
                                   params={"metric_type": "L2"})
        params_case = {
            "status": "ok",
            "elapsed_ms": round(now_ms() - t0, 2),
            "top1_distance": round(res_params[0][0]["distance"], 6) if res_params[0] else None,
            "note": "params 中的 metric_type 未触发服务端校验，仍按 COSINE 返回结果",
        }
        errors["params_ignored_control"] = params_case
        log(f"[error:params_ignored_control] {params_case}")

        report["steps"]["error_cases"] = errors
        client.drop_collection(COLL)
        report["status"] = "done"
        log(f"[done] collection dropped={COLL}")
    except Exception as exc:
        report["status"] = "fatal"
        report["error"] = f"{type(exc).__name__}: {exc}"
        log(f"[fatal] {report['error']}")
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
    return report


def main() -> int:
    report = run()
    return 0 if report.get("status") == "done" else 1


if __name__ == "__main__":
    raise SystemExit(main())
