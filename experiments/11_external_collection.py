#!/usr/bin/env python3
"""Article 11 evidence script: External Collection over MinIO Parquet (T2.4).

Runs ONLY on the isolated temporary instance ``probe-storage`` (Storage V3
enabled, ``/opt/tmp/milvus-probe/storage``) and its own MinIO bucket
``demo-ext-parquet``. Never touches the main instance or its MinIO.

Flow:
1. Write deterministic Parquet files with pyarrow and upload to MinIO via ``mc``.
2. Create an External Collection with ``external_source`` + ``external_spec``.
3. ``refresh_external_collection`` -> poll ``RefreshCompleted`` -> release/load
   -> query/search (5 rows from part-000).
4. Upload part-001 -> refresh -> release/load -> query/search (7 rows).
5. Verify read-only insert rejection and ``describe_collection`` metadata.
6. Build a normal collection with the same 7 rows for a create+insert+flush
   comparison, then drop both collections.

Env (defaults target the probe instance):
  MILVUS_URI              http://127.0.0.1:29530
  MILVUS_DB               "" (default database on the probe instance)
  PROBE_TAG               probe-storage
  PROBE_MINIO_CONTAINER   probe-storage-minio
  PROBE_MINIO_BUCKET      demo-ext-parquet
  PROBE_MINIO_AK / SK     minioadmin (probe-only defaults)
"""

from __future__ import annotations

import importlib.metadata
import json
import os
import subprocess
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pyarrow as pa  # noqa: E402
import pyarrow.parquet as pq  # noqa: E402
from pymilvus import DataType, MilvusClient  # noqa: E402

from app import make_parquet_rows, write_json, write_sha256sums, write_text  # noqa: E402

URI = os.getenv("MILVUS_URI", "http://127.0.0.1:29530")
DB = os.getenv("MILVUS_DB", "")
PROBE_TAG = os.getenv("PROBE_TAG", "probe-storage")
BUCKET = os.getenv("PROBE_MINIO_BUCKET", "demo-ext-parquet")
CONTAINER = os.getenv("PROBE_MINIO_CONTAINER", "probe-storage-minio")
MC_HOST = os.getenv(
    "PROBE_MINIO_ALIAS",
    f"http://{os.getenv('PROBE_MINIO_AK', 'minioadmin')}:"
    f"{os.getenv('PROBE_MINIO_SK', 'minioadmin')}@127.0.0.1:9000",
)
COLL = "demo_11_external_parquet"
NORMAL_COLL = "demo_11_normal_parquet"
DATA_DIR = Path("/tmp/ext-article-data")
DIM = 128
SEED = 20261223
EVIDENCE = ROOT / "evidence" / "11"

EXTERNAL_SPEC = {
    "format": "parquet",
    "extfs": {
        "cloud_provider": "minio",
        "endpoint_url": "http://minio:9000",
        "region": "us-east-1",
        "access_key_id": os.getenv("PROBE_MINIO_AK", "minioadmin"),
        "access_key_value": os.getenv("PROBE_MINIO_SK", "minioadmin"),
        "use_ssl": "false",
    },
}


def now_ms() -> float:
    return round(time.perf_counter() * 1000, 2)


ALL_ROWS = make_parquet_rows(7, dim=DIM, seed=SEED)


def write_parquet(path: Path, offset: int, count: int) -> None:
    rows = ALL_ROWS[offset:offset + count]
    table = pa.table(
        {
            "id": pa.array([offset + i + 1 for i in range(count)], type=pa.int64()),
            "vec": pa.array([r["vec"] for r in rows], type=pa.list_(pa.float32(), DIM)),
            "title": pa.array([r["title"] for r in rows], type=pa.string()),
        }
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, path)


def mc(args: list[str], check: bool = True) -> str:
    cmd = ["docker", "exec", "-e", f"MC_HOST_probe={MC_HOST}", CONTAINER, "mc", *args]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if check and res.returncode != 0:
        raise RuntimeError(f"mc {' '.join(args)} failed rc={res.returncode}: {res.stderr.strip()[:400]}")
    return (res.stdout + res.stderr).strip()


def upload(local: Path, remote_name: str) -> str:
    subprocess.run(["docker", "cp", str(local), f"{CONTAINER}:/tmp/{remote_name}"], check=True)
    return mc(["cp", f"/tmp/{remote_name}", f"probe/{BUCKET}/data/{remote_name}"])


def wait_refresh(client: MilvusClient, job_id: int, timeout_s: int = 60) -> dict:
    state = None
    for _ in range(timeout_s):
        state = client.get_refresh_external_collection_progress(job_id)
        text = str(state)
        if "Completed" in text or "Failed" in text or "failed" in text:
            return {"job_id": job_id, "state": text[:400]}
        time.sleep(1)
    return {"job_id": job_id, "state": f"TIMEOUT: {state}"}


def reload_and_read(client: MilvusClient, tag: str, report: dict, log) -> dict:
    """refresh -> wait -> release -> load -> query/search (the verified order)."""

    t0 = now_ms()
    client.release_collection(COLL)
    client.load_collection(COLL)
    reload_ms = round(now_ms() - t0, 2)
    q = client.query(COLL, filter="id >= 0", output_fields=["id", "title"], limit=100)
    ids = sorted(r["id"] for r in q)
    target = ALL_ROWS[2]  # id=3, unique vector
    res = client.search(COLL, data=[target["vec"]], limit=3, output_fields=["id", "title"])
    hits = [
        {"id": h["id"], "distance": round(h.get("distance", 0), 6),
         "title": h["entity"].get("title")}
        for h in res[0]
    ]
    out = {
        "reload_ms": reload_ms,
        "query_count": len(q),
        "ids": ids,
        "search_top3": hits,
    }
    report["steps"][tag] = out
    log(f"[{tag}] reload={reload_ms}ms count={len(q)} ids={ids} top1={hits[0] if hits else None}")
    return out


def run() -> dict:
    report: dict = {
        "uri": URI,
        "database": DB or "(default)",
        "probe_tag": PROBE_TAG,
        "bucket": BUCKET,
        "collection": COLL,
        "dim": DIM,
        "seed": SEED,
        "pymilvus_version": importlib.metadata.version("pymilvus"),
        "python_version": sys.version.split()[0],
        "steps": {},
        "status": "done",
    }
    logs: list[str] = []

    def log(line: str) -> None:
        logs.append(line)
        print(line, flush=True)

    f1 = DATA_DIR / "part-000.parquet"
    f2 = DATA_DIR / "part-001.parquet"
    write_parquet(f1, 0, 5)   # ids 1..5
    write_parquet(f2, 5, 2)   # ids 6..7

    client = MilvusClient(uri=URI, db_name=DB)
    try:
        report["server_version"] = client.get_server_version()
        log(f"[connect] probe={PROBE_TAG} server={client.get_server_version()} uri={URI}")

        mc(["rm", "--recursive", "--force", f"probe/{BUCKET}/data"], check=False)
        report["steps"]["bucket"] = {
            "create": mc(["mb", "--ignore-existing", f"probe/{BUCKET}"]),
            "part000": upload(f1, "part-000.parquet"),
        }
        log("[upload] part-000.parquet (ids 1..5)")

        for name in (COLL, NORMAL_COLL):
            if client.has_collection(name):
                client.drop_collection(name)

        schema = MilvusClient.create_schema(
            external_source=f"s3://{BUCKET}/data/",
            external_spec=json.dumps(EXTERNAL_SPEC),
        )
        # External collections auto-create __virtual_pk__; the Parquet "id"
        # column is mapped as a normal external_field, NOT a primary key.
        schema.add_field(field_name="id", datatype=DataType.INT64, external_field="id")
        schema.add_field(field_name="vec", datatype=DataType.FLOAT_VECTOR, dim=DIM, external_field="vec")
        schema.add_field(field_name="title", datatype=DataType.VARCHAR, max_length=128, external_field="title")
        idx = client.prepare_index_params()
        idx.add_index(field_name="vec", index_type="AUTOINDEX", metric_type="COSINE")
        t0 = now_ms()
        client.create_collection(COLL, schema=schema, index_params=idx)
        report["steps"]["create_external"] = {
            "elapsed_ms": round(now_ms() - t0, 2),
            "external_source": f"s3://{BUCKET}/data/",
            "index": "vec AUTOINDEX COSINE",
        }
        log(f"[create_external] elapsed={report['steps']['create_external']['elapsed_ms']}ms")

        t0 = now_ms()
        report["steps"]["refresh_1"] = wait_refresh(client, client.refresh_external_collection(COLL))
        report["steps"]["refresh_1"]["elapsed_ms"] = round(now_ms() - t0, 2)
        log(f"[refresh_1] {report['steps']['refresh_1']['state'][:120]}")

        first = reload_and_read(client, "read_after_refresh_1", report, log)

        # Demonstrate that refresh without release/load leaves the old view.
        client.load_collection(COLL)
        stale_q = client.query(COLL, filter="id >= 0", output_fields=["id"], limit=100)
        client.release_collection(COLL)
        report["steps"]["refresh_only_no_reload"] = {"query_count": len(stale_q)}

        report["steps"]["upload_part1"] = upload(f2, "part-001.parquet")
        t0 = now_ms()
        report["steps"]["refresh_2"] = wait_refresh(client, client.refresh_external_collection(COLL))
        report["steps"]["refresh_2"]["elapsed_ms"] = round(now_ms() - t0, 2)
        log(f"[refresh_2] {report['steps']['refresh_2']['state'][:120]}")
        second = reload_and_read(client, "read_after_refresh_2", report, log)

        desc = client.describe_collection(COLL)
        report["steps"]["describe"] = {
            "external_source": desc.get("external_source"),
            "external_spec": desc.get("external_spec"),
            "auto_id": desc.get("auto_id"),
            "fields": [f["name"] for f in desc.get("fields", [])],
            "consistency_level_name": desc.get("consistency_level_name"),
        }
        log(f"[describe] fields={report['steps']['describe']['fields']} auto_id={desc.get('auto_id')}")

        try:
            client.insert(COLL, [{"id": 99, "vec": [0.0] * DIM, "title": "should-fail"}])
            report["steps"]["readonly_insert"] = {"status": "UNEXPECTED_SUCCESS"}
        except Exception as exc:
            report["steps"]["readonly_insert"] = {"status": "rejected", "error": f"{type(exc).__name__}: {exc}"}
            log(f"[readonly_insert] rejected: {str(exc)[:200]}")

        report["steps"]["minio_usage"] = mc(["du", f"probe/{BUCKET}/data"], check=False)

        # Normal-collection comparison on the same 7 rows.
        nschema = client.create_schema(auto_id=False, enable_dynamic_field=False)
        nschema.add_field("id", DataType.INT64, is_primary=True)
        nschema.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
        nschema.add_field("title", DataType.VARCHAR, max_length=128)
        nidx = client.prepare_index_params()
        nidx.add_index(field_name="vec", index_type="AUTOINDEX", metric_type="COSINE")
        t0 = now_ms()
        client.create_collection(NORMAL_COLL, schema=nschema, index_params=nidx)
        t_create = round(now_ms() - t0, 2)
        rows = [{"id": i + 1, "vec": r["vec"], "title": r["title"]} for i, r in enumerate(ALL_ROWS)]
        t0 = now_ms()
        client.insert(NORMAL_COLL, rows)
        t_insert = round(now_ms() - t0, 2)
        t0 = now_ms()
        client.flush(NORMAL_COLL)
        t_flush = round(now_ms() - t0, 2)
        client.load_collection(NORMAL_COLL)
        nq = client.query(NORMAL_COLL, filter="id >= 0", output_fields=["id"], limit=100)
        report["steps"]["normal_collection_compare"] = {
            "create_ms": t_create,
            "insert_ms": t_insert,
            "flush_ms": t_flush,
            "total_ms": round(t_create + t_insert + t_flush, 2),
            "query_count": len(nq),
            "external_create_ms": report["steps"]["create_external"]["elapsed_ms"],
            "external_refresh_1_ms": report["steps"]["refresh_1"]["elapsed_ms"],
            "external_refresh_2_ms": report["steps"]["refresh_2"]["elapsed_ms"],
        }
        log(f"[normal_compare] create={t_create}ms insert={t_insert}ms flush={t_flush}ms count={len(nq)}")

        report["summary"] = {
            "first_read_rows": first["query_count"],
            "second_read_rows": second["query_count"],
            "refresh_only_no_reload_rows": len(stale_q),
            "readonly": report["steps"]["readonly_insert"]["status"],
            "note": "refresh 完成后必须 release_collection + load_collection 才能让 QueryNode 看到新 segment。",
        }
        client.drop_collection(COLL)
        client.drop_collection(NORMAL_COLL)
        log("[done] collections dropped")
    except Exception as exc:
        report["status"] = "error"
        report["fatal"] = f"{type(exc).__name__}: {exc}"
        log(f"[fatal] {report['fatal']}")
        traceback.print_exc(file=sys.stderr)
        for name in (COLL, NORMAL_COLL):
            try:
                if client.has_collection(name):
                    client.drop_collection(name)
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
