#!/usr/bin/env python3
"""T1.1 probe: Storage V3 availability and basic collection behaviour on a
temporary instance. Prints a JSON summary; no writes to the main instance.

Env: MILVUS_URI (default http://127.0.0.1:29530), MILVUS_DB (default "" -> default db)
"""

from __future__ import annotations

import json
import os
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from pymilvus import DataType, MilvusClient  # noqa: E402

URI = os.getenv("MILVUS_URI", "http://127.0.0.1:29530")
DB = os.getenv("MILVUS_DB", "")
COLL = "demo_storage_probe"


def main() -> int:
    report: dict = {"uri": URI, "database": DB or "(default)", "collection": COLL}
    client = MilvusClient(uri=URI, db_name=DB)
    try:
        report["server_version"] = client.get_server_version()
        if client.has_collection(COLL):
            client.drop_collection(COLL)
        schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
        schema.add_field("id", DataType.INT64, is_primary=True)
        schema.add_field("vec", DataType.FLOAT_VECTOR, dim=16)
        schema.add_field("label", DataType.VARCHAR, max_length=64)
        idx = client.prepare_index_params()
        idx.add_index(field_name="vec", index_type="AUTOINDEX", metric_type="COSINE")
        client.create_collection(COLL, schema=schema, index_params=idx)
        rng = random.Random(11)
        rows = [
            {"id": i, "vec": [round(rng.random(), 6) for _ in range(16)], "label": f"storage-{i:03d}"}
            for i in range(50)
        ]
        client.insert(COLL, rows)
        client.flush(COLL)
        res = client.search(COLL, data=[rows[0]["vec"]], limit=2, output_fields=["label"])
        report["search_top2"] = [
            {"id": h["id"], "distance": round(h["distance"], 6), "label": h["entity"]["label"]}
            for h in res[0]
        ]
        report["stats"] = client.get_collection_stats(COLL)
        report["status"] = "ok"
    except Exception as exc:
        report["status"] = "error"
        report["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        if hasattr(client, "close"):
            client.close()
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if report.get("status") == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
