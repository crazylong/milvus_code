#!/usr/bin/env python3
"""Article 01 H1 evidence script (plan T0.8, S0).

Runs the same operations against two servers (v3.0.4 probe instance and
v3.0.7 main instance) with the same pymilvus 3.0.5, and prints one JSON report
so behaviour differences are reproducible and hashable:

1. connect + server version + database list
2. basic collection: create schema/index -> insert 100 deterministic vectors ->
   flush -> search top-3 -> drop
3. new 3.0 feature: collection with a ``DataType.TEXT`` field -> insert ->
   query back -> drop (failure is recorded, not hidden)

Connection comes from ``MILVUS_URI`` / ``MILVUS_DB`` env vars (empty
``MILVUS_DB`` means the default database, used by the temporary probe).
"""

from __future__ import annotations

import importlib.metadata
import json
import os
import random
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pymilvus import DataType, MilvusClient  # noqa: E402

URI = os.getenv("MILVUS_URI", "http://127.0.0.1:19530")
DB = os.getenv("MILVUS_DB", "demo_blog")
BASIC_COLL = "demo_h1_probe"
TEXT_COLL = "demo_h1_text"
DIM = 128
ROWS = 100
SEED = 20261223


def _drop_if_exists(client: MilvusClient, name: str) -> None:
    if client.has_collection(name):
        client.drop_collection(name)


def run() -> dict:
    report: dict = {
        "uri": URI,
        "database": DB or "(default)",
        "pymilvus_version": importlib.metadata.version("pymilvus"),
        "python_version": sys.version.split()[0],
        "steps": {},
    }
    client = MilvusClient(uri=URI, db_name=DB)
    try:
        report["steps"]["connect"] = {
            "server_version": client.get_server_version(),
            "databases": sorted(client.list_databases()),
        }

        for name in (BASIC_COLL, TEXT_COLL):
            _drop_if_exists(client, name)

        schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
        schema.add_field("id", DataType.INT64, is_primary=True)
        schema.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
        schema.add_field("label", DataType.VARCHAR, max_length=64)
        index_params = client.prepare_index_params()
        index_params.add_index(field_name="vec", index_type="AUTOINDEX", metric_type="COSINE")
        client.create_collection(BASIC_COLL, schema=schema, index_params=index_params)

        rng = random.Random(SEED)
        rows = [
            {"id": i, "vec": [round(rng.random(), 6) for _ in range(DIM)], "label": f"doc-{i:03d}"}
            for i in range(ROWS)
        ]
        client.insert(BASIC_COLL, rows)
        client.flush(BASIC_COLL)
        result = client.search(BASIC_COLL, data=[rows[0]["vec"]], limit=3, output_fields=["label"])
        hits = [
            {"id": hit["id"], "distance": round(hit["distance"], 6), "label": hit["entity"]["label"]}
            for hit in result[0]
        ]
        report["steps"]["basic_crud"] = {"status": "ok", "inserted": len(rows), "top3": hits}
        client.drop_collection(BASIC_COLL)

        try:
            schema2 = client.create_schema(auto_id=False, enable_dynamic_field=False)
            schema2.add_field("id", DataType.INT64, is_primary=True)
            schema2.add_field("vec", DataType.FLOAT_VECTOR, dim=8)
            schema2.add_field("body", DataType.TEXT)
            index2 = client.prepare_index_params()
            index2.add_index(field_name="vec", index_type="AUTOINDEX", metric_type="COSINE")
            client.create_collection(TEXT_COLL, schema=schema2, index_params=index2)
            body = "Milvus 3.0 TEXT field " * 8
            client.insert(TEXT_COLL, [{"id": 1, "vec": [0.1] * 8, "body": body}])
            client.flush(TEXT_COLL)
            client.load_collection(TEXT_COLL)
            rows_q = client.query(TEXT_COLL, filter="id == 1", output_fields=["id", "body"])
            report["steps"]["text_field"] = {
                "status": "supported",
                "returned_chars": len(rows_q[0]["body"]) if rows_q else 0,
                "roundtrip_equal": bool(rows_q) and rows_q[0]["body"] == body,
            }
            client.drop_collection(TEXT_COLL)
        except Exception as exc:  # recorded intentionally: this is the H1 signal
            report["steps"]["text_field"] = {
                "status": "error",
                "error_type": type(exc).__name__,
                "message": str(exc)[:500],
            }
            try:
                _drop_if_exists(client, TEXT_COLL)
            except Exception:
                pass

        report["status"] = "done"
    except Exception as exc:
        report["status"] = "fatal"
        report["error"] = f"{type(exc).__name__}: {exc}"
        traceback.print_exc(file=sys.stderr)
    finally:
        if hasattr(client, "close"):
            client.close()
    return report


def main() -> int:
    report = run()
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if report.get("status") == "done" else 1


if __name__ == "__main__":
    raise SystemExit(main())
