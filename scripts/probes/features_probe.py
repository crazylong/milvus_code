#!/usr/bin/env python3
"""T1.4 probe (part 1): schema evolution, ordering and aggregation on the
main instance inside the dedicated ``demo_blog`` database.

Every feature is attempted independently and failures are recorded with the
raw server message instead of aborting. TEXT field behaviour is covered in
``evidence/s1-probes/storage-v3`` (requires Storage V3).

Env: MILVUS_URI (default 19530), MILVUS_DB (default demo_blog)
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from pymilvus import DataType, MilvusClient  # noqa: E402
from pymilvus.client.search_aggregation import SearchAggregation  # noqa: E402

URI = os.getenv("MILVUS_URI", "http://127.0.0.1:19530")
DB = os.getenv("MILVUS_DB", "demo_blog")
COLL = "demo_features_probe"
DIM = 8


def rows() -> list[dict]:
    out = []
    cats = ["A", "B", "C"]
    for i in range(20):
        out.append(
            {
                "id": i,
                "vec": [round((i + j) % 7 / 7, 4) for j in range(DIM)],
                "category": cats[i % 3],
                "score": float(20 - i),
            }
        )
    return out


def attempt(fn):
    try:
        value = fn()
        return {"status": "ok", "result": value}
    except Exception as exc:
        return {"status": "error", "error_type": type(exc).__name__, "message": str(exc)[:400]}


def shorten(v, n=1000):
    s = json.dumps(v, ensure_ascii=False, default=str)
    return s if len(s) <= n else s[:n] + "...(truncated)"


def main() -> int:
    report: dict = {"uri": URI, "database": DB, "collection": COLL, "steps": {}}
    client = MilvusClient(uri=URI, db_name=DB)
    try:
        report["server_version"] = client.get_server_version()
        if client.has_collection(COLL):
            client.drop_collection(COLL)

        schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
        schema.add_field("id", DataType.INT64, is_primary=True)
        schema.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
        schema.add_field("category", DataType.VARCHAR, max_length=16)
        schema.add_field("score", DataType.FLOAT)
        idx = client.prepare_index_params()
        idx.add_index(field_name="vec", index_type="AUTOINDEX", metric_type="COSINE")
        client.create_collection(COLL, schema=schema, index_params=idx)
        client.insert(COLL, rows())
        client.flush(COLL)
        client.load_collection(COLL)

        report["steps"]["add_field_extra"] = attempt(
            lambda: client.add_collection_field(
                collection_name=COLL,
                field_name="extra",
                data_type=DataType.VARCHAR,
                max_length=64,
                nullable=True,
            )
        )
        report["steps"]["old_row_after_add"] = attempt(
            lambda: client.query(COLL, filter="id == 0", output_fields=["id", "extra"])
        )
        report["steps"]["insert_with_extra"] = attempt(
            lambda: client.insert(
                COLL,
                [{"id": 100, "vec": [0.1] * DIM, "category": "A", "score": 1.0, "extra": "filled"}],
            )
        )
        attempt(lambda: client.flush(COLL))
        attempt(lambda: client.load_collection(COLL))
        report["steps"]["query_new_extra"] = attempt(
            lambda: client.query(COLL, filter="id == 100", output_fields=["id", "extra"])
        )
        report["steps"]["drop_field_extra"] = attempt(
            lambda: client.drop_collection_field(collection_name=COLL, field_name="extra")
        )
        report["steps"]["query_after_drop"] = attempt(
            lambda: client.query(COLL, filter="id == 100", output_fields=["id", "extra"])
        )

        vec = [0.0] * DIM
        report["steps"]["search_order_by"] = attempt(
            lambda: shorten(
                client.search(
                    COLL,
                    data=[vec],
                    limit=5,
                    output_fields=["id", "score", "category"],
                    order_by="score desc",
                )
            )
        )
        report["steps"]["query_order_by"] = attempt(
            lambda: client.query(COLL, filter="id >= 0", output_fields=["id", "score"], order_by="score", limit=5)
        )

        agg = SearchAggregation(
            fields=["category"],
            size=10,
            metrics={"cnt": {"count": "*"}, "avg_score": {"avg": "score"}},
            order=[{"cnt": "desc"}],
        )
        report["steps"]["search_with_aggregation"] = attempt(
            lambda: shorten(client.search(COLL, data=[vec], limit=10, search_aggregation=agg))
        )
        report["steps"]["query_group_by"] = attempt(
            lambda: client.query(COLL, filter="id >= 0", output_fields=["category", "count(*)"], group_by_field="category")
        )
        report["steps"]["query_count_star"] = attempt(
            lambda: client.query(COLL, filter="id >= 0", output_fields=["count(*)"])
        )
        report["steps"]["cleanup"] = attempt(lambda: client.drop_collection(COLL))
        report["status"] = "done"
    except Exception as exc:
        report["status"] = "error"
        report["fatal"] = f"{type(exc).__name__}: {exc}"
    finally:
        if hasattr(client, "close"):
            client.close()
    print(json.dumps(report, ensure_ascii=False, indent=2, default=str))
    return 0 if report.get("status") == "done" else 1


if __name__ == "__main__":
    raise SystemExit(main())
