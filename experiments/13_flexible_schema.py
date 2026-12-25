#!/usr/bin/env python3
"""Article 13 evidence script: online add_field / backfill / drop_field (S3).

Timeline on demo_blog/demo_13_schema_evolution:
1. create + insert 5 rows (old schema)
2. add_collection_field category (nullable VARCHAR) -> old rows read NULL
3. add_collection_field rank (INT64 with default) -> observe default behaviour
4. external backfill via upsert -> all old rows carry category="backfilled"
5. insert a new row with category="new"
6. drop_collection_field category -> filter/output/insert rejections, normal query intact
"""

from __future__ import annotations

import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pymilvus import DataType  # noqa: E402

from app import get_client, write_json, write_sha256sums, write_text  # noqa: E402

EVIDENCE = ROOT / "evidence" / "13"
COLL = "demo_13_schema_evolution"
DIM = 8


def main() -> int:
    report: dict = {"status": "done", "collection": COLL, "steps": {}}
    logs: list[str] = []
    client = get_client()

    def log(line: str) -> None:
        logs.append(line)
        print(line, flush=True)

    def fields() -> list[str]:
        return [f["name"] for f in client.describe_collection(COLL)["fields"]]

    def clean() -> None:
        try:
            if client.has_collection(COLL):
                client.drop_collection(COLL)
        except Exception:
            pass

    try:
        report["server_version"] = client.get_server_version()
        clean()
        schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
        schema.add_field("id", DataType.INT64, is_primary=True)
        schema.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
        schema.add_field("title", DataType.VARCHAR, max_length=32)
        idx = client.prepare_index_params()
        idx.add_index(field_name="vec", index_type="AUTOINDEX", metric_type="L2")
        client.create_collection(COLL, schema=schema, index_params=idx)
        rows = [
            {"id": k, "vec": [round(((k + j) % 7) / 7, 4) for j in range(DIM)], "title": f"doc-{k}"}
            for k in range(5)
        ]
        ins = client.insert(COLL, rows)
        client.flush(COLL)
        report["steps"]["initial"] = {
            "fields": fields(),
            "insert": {"insert_count": ins["insert_count"], "ids": list(ins["ids"])},
        }
        log(f"[initial] fields={fields()} rows={ins['insert_count']}")

        # 2. add nullable VARCHAR field
        client.add_collection_field(COLL, "category", DataType.VARCHAR, nullable=True, max_length=32)
        q_after_add = client.query(COLL, filter="id >= 0", output_fields=["id", "title", "category"])
        report["steps"]["after_add_field"] = {
            "fields": fields(),
            "query": q_after_add,
            "all_category_null": all(r["category"] is None for r in q_after_add),
        }
        log(f"[after_add_field] fields={fields()} all_null={report['steps']['after_add_field']['all_category_null']}")

        # 3. add INT64 field: first without nullable (error), then nullable + default
        try:
            client.add_collection_field(COLL, "rank", DataType.INT64, default_value=0)
            q_rank = client.query(COLL, filter="id >= 0", output_fields=["id", "rank"])
            report["steps"]["add_field_int"] = {"status": "ok", "fields": fields(), "query": q_rank}
            log(f"[add_field_int] {q_rank}")
        except Exception as exc:
            report["steps"]["add_field_int"] = {
                "status": "error_without_nullable",
                "error": f"{type(exc).__name__}: {exc}",
            }
            log(f"[add_field_int] ERR {str(exc)[:200]}")
            try:
                client.add_collection_field(COLL, "rank", DataType.INT64, nullable=True, default_value=0)
                q_rank = client.query(COLL, filter="id >= 0", output_fields=["id", "rank"])
                report["steps"]["add_field_int_nullable_default"] = {
                    "status": "ok", "fields": fields(), "query": q_rank,
                }
                log(f"[add_field_int_nullable_default] {q_rank}")
            except Exception as exc2:
                report["steps"]["add_field_int_nullable_default"] = {
                    "status": "error", "error": f"{type(exc2).__name__}: {exc2}",
                }
                log(f"[add_field_int_nullable_default] ERR {str(exc2)[:200]}")

        # 4. external backfill via upsert
        backfill_rows = [dict(r, category="backfilled") for r in rows]
        if "rank" in fields():
            for i, r in enumerate(backfill_rows):
                r["rank"] = 100 + i
        ups = client.upsert(COLL, backfill_rows)
        client.flush(COLL)
        q_backfill = client.query(COLL, filter="id >= 0", output_fields=["id", "category"])
        report["steps"]["backfill"] = {
            "method": "client upsert (external backfill)",
            "upsert": {"upsert_count": ups["upsert_count"], "ids": list(ups["ids"])},
            "query": q_backfill,
        }
        log(f"[backfill] upsert={ups} query={q_backfill}")

        # 5. insert a new row with the added field
        new_row = {"id": 5, "vec": [0.5] * DIM, "title": "doc-5", "category": "new"}
        if "rank" in fields():
            new_row["rank"] = 200
        client.insert(COLL, [new_row])
        client.flush(COLL)
        q_new = client.query(COLL, filter='category == "new"', output_fields=["id", "title", "category"])
        report["steps"]["new_insert"] = {"output_fields": fields(), "query": q_new}
        log(f"[new_insert] {q_new}")

        # 6. drop category and probe behaviour
        before_drop = client.query(COLL, filter='category == "backfilled"', output_fields=["id", "category"])
        client.drop_collection_field(COLL, "category")
        after_drop_fields = fields()
        q_normal = client.query(COLL, filter="id >= 0", output_fields=["id", "title"])
        probes = {}
        for label, fn in (
            ("filter_dropped", lambda: client.query(COLL, filter='category == "backfilled"', output_fields=["id"])),
            ("output_dropped", lambda: client.query(COLL, filter="id >= 0", output_fields=["id", "category"])),
            ("insert_dropped", lambda: client.insert(
                COLL, [{"id": 9, "vec": [0.1] * DIM, "title": "doc-9", "category": "x"}])),
        ):
            try:
                probes[label] = {"status": "unexpected_ok", "result": str(fn())[:200]}
            except Exception as exc:
                probes[label] = {"status": "rejected", "error": f"{type(exc).__name__}: {exc}"}
                log(f"[probe:{label}] {str(exc)[:160]}")
        report["steps"]["after_drop_field"] = {
            "before_drop_query": before_drop,
            "fields": after_drop_fields,
            "normal_query": q_normal,
            "probes": probes,
        }
        log(f"[after_drop_field] fields={after_drop_fields} normal_rows={len(q_normal)}")
    except Exception as exc:
        report["status"] = "error"
        report["fatal"] = f"{type(exc).__name__}: {exc}"
        log(f"[fatal] {report['fatal']}")
        traceback.print_exc(file=sys.stderr)
    finally:
        clean()
        log("[done] collection dropped")
        write_text(EVIDENCE / "run.log", "\n".join(logs))
        write_json(EVIDENCE / "report.json", report)
        write_sha256sums(EVIDENCE)
    return 0 if report.get("status") == "done" else 1


if __name__ == "__main__":
    raise SystemExit(main())
