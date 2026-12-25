#!/usr/bin/env python3
"""Article 04 evidence script: field types, dynamic field and $meta (S3).

Runs on the main instance in database demo_blog, using only demo_04_* demo
collections and dropping them at the end. Covers:
1. multi-type collection: JSON / ARRAY / GEOMETRY / SPARSE_FLOAT_VECTOR /
   TIMESTAMPTZ / nullable / default_value + filter expressions
2. dynamic field vs explicit field (undeclared key, $meta)
3. auto_id
4. TEXT boundary on main instance (Storage V3 disabled -> exact error)
"""

from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pymilvus import DataType  # noqa: E402

from app import get_client, get_settings, write_json, write_sha256sums, write_text  # noqa: E402

EVIDENCE = ROOT / "evidence" / "04"
COLL_MULTI = "demo_04_multi_types"
COLL_DYN = "demo_04_dynamic"
COLL_EXPL = "demo_04_explicit"
COLL_AUTO = "demo_04_auto_id"
COLL_TEXT = "demo_04_text_boundary"
COLL_SPARSE_NOIDX = "demo_04_sparse_noidx"
COLL_ARRAY_NOMAX = "demo_04_array_nomax"
VEC_DIM = 8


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
        report["database"] = get_settings().milvus_db
        for name in (COLL_MULTI, COLL_DYN, COLL_EXPL, COLL_AUTO, COLL_TEXT,
                     COLL_SPARSE_NOIDX, COLL_ARRAY_NOMAX):
            clean(name)
        log(f"[connect] server={report['server_version']} db={report['database']}")

        # --- 1. Multi-type collection ---
        schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
        schema.add_field("id", DataType.INT64, is_primary=True)
        schema.add_field("vec", DataType.FLOAT_VECTOR, dim=VEC_DIM)
        schema.add_field("title", DataType.VARCHAR, max_length=64, nullable=True, default_value="untitled")
        schema.add_field("flag", DataType.BOOL, default_value=True)
        schema.add_field("score", DataType.FLOAT, nullable=True)
        schema.add_field("attrs", DataType.JSON)
        schema.add_field("tags", DataType.ARRAY, element_type=DataType.VARCHAR,
                         max_capacity=10, max_length=32)
        schema.add_field("nums", DataType.ARRAY, element_type=DataType.INT64, max_capacity=10)
        schema.add_field("geo", DataType.GEOMETRY)
        schema.add_field("sparse", DataType.SPARSE_FLOAT_VECTOR)
        schema.add_field("ts", DataType.TIMESTAMPTZ)
        idx = client.prepare_index_params()
        idx.add_index(field_name="vec", index_type="AUTOINDEX", metric_type="COSINE")
        idx.add_index(field_name="sparse", index_type="SPARSE_INVERTED_INDEX", metric_type="IP")
        client.create_collection(COLL_MULTI, schema=schema, index_params=idx)
        rows = [
            {"id": 1, "vec": [0.1] * VEC_DIM, "attrs": {"color": "red", "size": 3},
             "tags": ["a", "b"], "nums": [1, 2, 3], "geo": "POINT (1 2)",
             "sparse": {1: 0.5, 5: 0.8}, "ts": "2026-12-23T10:00:00Z", "score": 1.5},
            {"id": 2, "vec": [0.2] * VEC_DIM, "attrs": {"color": "blue", "size": 7},
             "tags": ["c"], "nums": [4, 5], "geo": "POINT (3 4)",
             "sparse": {2: 0.7}, "ts": "2026-12-24T10:00:00Z"},
        ]
        ins = client.insert(COLL_MULTI, rows)
        client.flush(COLL_MULTI)
        client.load_collection(COLL_MULTI)
        all_rows = client.query(COLL_MULTI, filter="id > 0", output_fields=[
            "id", "title", "flag", "score", "attrs", "tags", "nums", "geo", "ts"])
        report["steps"]["multi_types"] = {
            "fields": ["id:INT64(pk)", "vec:FLOAT_VECTOR(8)", "title:VARCHAR(64,nullable,default='untitled')",
                       "flag:BOOL(default=True)", "score:FLOAT(nullable)", "attrs:JSON",
                       "tags:ARRAY(VARCHAR,max_capacity=10,max_length=32)", "nums:ARRAY(INT64,max_capacity=10)",
                       "geo:GEOMETRY", "sparse:SPARSE_FLOAT_VECTOR", "ts:TIMESTAMPTZ"],
            "insert_count": ins["insert_count"],
            "query_all": all_rows,
        }
        log(f"[multi_types] insert={ins['insert_count']} default_title={all_rows[0]['title']} "
            f"nullable_score_row2={all_rows[1]['score']}")

        filters = {}
        for expr in (
            'attrs["color"] == "red"',
            'attrs["size"] > 5',
            'array_contains(tags, "b")',
            'tags[0] == "a"',
            'array_contains(nums, 5)',
            'nums[0] == 1',
            'flag == true',
            'geo == "POINT (1 2)"',
            'ST_Equals(geo, "POINT (1 2)")',
            'ts == "2026-12-23T10:00:00Z"',
            'ts == 1766484000000',
            '"b" in tags',
        ):
            try:
                q = client.query(COLL_MULTI, filter=expr, output_fields=["id"])
                filters[expr] = {"status": "ok", "ids": sorted(r["id"] for r in q)}
                log(f"[filter] {expr} -> {filters[expr]['ids']}")
            except Exception as exc:
                filters[expr] = {"status": "error", "error": f"{type(exc).__name__}: {str(exc)[:400]}"}
                log(f"[filter] {expr} -> ERROR {str(exc)[:160]}")
        report["steps"]["filters"] = filters

        # --- 2. Dynamic field vs explicit field ---
        dyn_schema = client.create_schema(auto_id=False, enable_dynamic_field=True)
        dyn_schema.add_field("id", DataType.INT64, is_primary=True)
        dyn_schema.add_field("vec", DataType.FLOAT_VECTOR, dim=VEC_DIM)
        dyn_idx = client.prepare_index_params()
        dyn_idx.add_index(field_name="vec", index_type="AUTOINDEX", metric_type="COSINE")
        client.create_collection(COLL_DYN, schema=dyn_schema, index_params=dyn_idx)
        dyn_ins = client.insert(COLL_DYN, [
            {"id": 1, "vec": [0.1] * VEC_DIM, "color": "red", "extra_int": 42},
        ])
        client.flush(COLL_DYN)
        client.load_collection(COLL_DYN)
        dyn_q = client.query(COLL_DYN, filter='color == "red"', output_fields=["id", "color", "extra_int", "$meta"])
        dyn_meta_only = client.query(COLL_DYN, filter='color == "red"', output_fields=["id", "$meta"])
        log(f"[dynamic] insert={dyn_ins['insert_count']} query={dyn_q} meta_only={dyn_meta_only}")

        expl_schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
        expl_schema.add_field("id", DataType.INT64, is_primary=True)
        expl_schema.add_field("vec", DataType.FLOAT_VECTOR, dim=VEC_DIM)
        client.create_collection(COLL_EXPL, schema=expl_schema, index_params=dyn_idx)
        try:
            client.insert(COLL_EXPL, [{"id": 1, "vec": [0.1] * VEC_DIM, "color": "red"}])
            expl_result = {"status": "unexpected_ok"}
        except Exception as exc:
            expl_result = {"status": "rejected", "error": f"{type(exc).__name__}: {exc}"}
            log(f"[explicit] undeclared key rejected: {str(exc)[:200]}")
        report["steps"]["dynamic_vs_explicit"] = {
            "dynamic_insert_count": dyn_ins["insert_count"],
            "dynamic_query": dyn_q,
            "dynamic_query_meta_only": dyn_meta_only,
            "explicit_undeclared_key": expl_result,
        }

        # --- 3. auto_id ---
        auto_schema = client.create_schema(auto_id=True, enable_dynamic_field=False)
        auto_schema.add_field("id", DataType.INT64, is_primary=True)
        auto_schema.add_field("vec", DataType.FLOAT_VECTOR, dim=VEC_DIM)
        client.create_collection(COLL_AUTO, schema=auto_schema, index_params=dyn_idx)
        auto_ins = client.insert(COLL_AUTO, [{"vec": [0.1] * VEC_DIM}, {"vec": [0.2] * VEC_DIM}])
        client.flush(COLL_AUTO)
        auto_q = client.query(COLL_AUTO, filter="id >= 0", output_fields=["id"])
        report["steps"]["auto_id"] = {"insert": auto_ins, "query": auto_q}
        log(f"[auto_id] {auto_ins} -> {auto_q}")

        # --- 3b. negative probes: sparse without index / ARRAY without max_length ---
        neg: dict = {}
        try:
            s_noarr = client.create_schema(auto_id=False, enable_dynamic_field=False)
            s_noarr.add_field("id", DataType.INT64, is_primary=True)
            s_noarr.add_field("vec", DataType.FLOAT_VECTOR, dim=VEC_DIM)
            s_noarr.add_field("tags", DataType.ARRAY, element_type=DataType.VARCHAR, max_capacity=10)
            i_noarr = client.prepare_index_params()
            i_noarr.add_index(field_name="vec", index_type="AUTOINDEX", metric_type="COSINE")
            client.create_collection(COLL_ARRAY_NOMAX, schema=s_noarr, index_params=i_noarr)
            neg["array_without_max_length"] = {"status": "unexpected_ok"}
            log("[neg] ARRAY without max_length -> unexpected_ok")
        except Exception as exc:
            neg["array_without_max_length"] = {
                "status": "error", "error": f"{type(exc).__name__}: {str(exc)[:400]}",
            }
            log(f"[neg] ARRAY without max_length -> {str(exc)[:220]}")
        try:
            s_noidx = client.create_schema(auto_id=False, enable_dynamic_field=False)
            s_noidx.add_field("id", DataType.INT64, is_primary=True)
            s_noidx.add_field("vec", DataType.FLOAT_VECTOR, dim=VEC_DIM)
            s_noidx.add_field("sparse", DataType.SPARSE_FLOAT_VECTOR)
            i_noidx = client.prepare_index_params()
            i_noidx.add_index(field_name="vec", index_type="AUTOINDEX", metric_type="COSINE")
            client.create_collection(COLL_SPARSE_NOIDX, schema=s_noidx, index_params=i_noidx)
            client.insert(COLL_SPARSE_NOIDX, [{"id": 1, "vec": [0.1] * VEC_DIM,
                                               "sparse": {1: 0.5, 5: 0.8}}])
            client.flush(COLL_SPARSE_NOIDX)
            client.load_collection(COLL_SPARSE_NOIDX)
            neg["sparse_without_index"] = {"status": "unexpected_ok"}
            log("[neg] sparse without index load -> unexpected_ok")
        except Exception as exc:
            neg["sparse_without_index"] = {
                "status": "error", "error": f"{type(exc).__name__}: {str(exc)[:400]}",
            }
            log(f"[neg] sparse without index load -> {str(exc)[:220]}")
        report["steps"]["negative_probes"] = neg

        # --- 4. TEXT boundary on main instance (Storage V3 off) ---
        text_schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
        text_schema.add_field("id", DataType.INT64, is_primary=True)
        text_schema.add_field("vec", DataType.FLOAT_VECTOR, dim=VEC_DIM)
        text_schema.add_field("body", DataType.TEXT)
        try:
            client.create_collection(COLL_TEXT, schema=text_schema, index_params=dyn_idx)
            report["steps"]["text_boundary"] = {"status": "unexpected_ok"}
        except Exception as exc:
            report["steps"]["text_boundary"] = {
                "status": "requires_storage_v3",
                "error": f"{type(exc).__name__}: {exc}",
            }
            log(f"[text_boundary] {str(exc)[:220]}")
        clean(COLL_TEXT)
    except Exception as exc:
        report["status"] = "error"
        report["fatal"] = f"{type(exc).__name__}: {exc}"
        log(f"[fatal] {report['fatal']}")
        traceback.print_exc(file=sys.stderr)
    finally:
        for name in (COLL_MULTI, COLL_DYN, COLL_EXPL, COLL_AUTO, COLL_TEXT,
                     COLL_SPARSE_NOIDX, COLL_ARRAY_NOMAX):
            clean(name)
        log("[done] demo_04_* collections dropped")
        write_text(EVIDENCE / "run.log", "\n".join(logs))
        write_json(EVIDENCE / "report.json", report)
        write_sha256sums(EVIDENCE)
    return 0 if report.get("status") == "done" else 1


if __name__ == "__main__":
    raise SystemExit(main())
