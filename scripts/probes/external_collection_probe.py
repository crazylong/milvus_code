#!/usr/bin/env python3
"""T1.3 probe: External Collection over Parquet on the temporary instance MinIO.

Uses only the temporary probe instance MinIO (bucket demo-ext-parquet) inside
probe-storage (Storage V3 enabled). Generates two deterministic Parquet files
with pyarrow, uploads them via the MinIO container's bundled ``mc`` client,
creates an External Collection (format=parquet, extfs storage_type=remote so
Milvus uses its global MinIO credentials), refreshes, searches, tests explicit
refresh after adding a file, verifies read-only behaviour, then drops.

Env:
  MILVUS_URI          default http://127.0.0.1:29530
  MILVUS_DB           default "" (default db on probe instance)
  PROBE_MINIO_BUCKET  default demo-ext-parquet
  PROBE_MINIO_CONTAINER default probe-storage-minio
  PROBE_MINIO_ALIAS   default http://minioadmin:minioadmin@127.0.0.1:9000 (inside container)
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import pyarrow as pa  # noqa: E402
import pyarrow.parquet as pq  # noqa: E402
from pymilvus import DataType, MilvusClient  # noqa: E402

URI = os.getenv("MILVUS_URI", "http://127.0.0.1:29530")
DB = os.getenv("MILVUS_DB", "")
BUCKET = os.getenv("PROBE_MINIO_BUCKET", "demo-ext-parquet")
CONTAINER = os.getenv("PROBE_MINIO_CONTAINER", "probe-storage-minio")
MC_HOST = os.getenv("PROBE_MINIO_ALIAS", "http://minioadmin:minioadmin@127.0.0.1:9000")
COLL = "demo_ext_probe"
DATA_DIR = Path("/tmp/ext-probe-data")
DIM = 8

SCHEMA_EXT = {
    "format": "parquet",
    "extfs": {
        "cloud_provider": "minio",
        "endpoint_url": "http://minio:9000",
        "region": "us-east-1",
        "access_key_id": "minioadmin",
        "access_key_value": "minioadmin",
        "use_ssl": "false",
    },
}


def row(i: int) -> dict:
    return {
        "id": i,
        "vec": [round(float((i + j) % 7) / 7, 4) for j in range(DIM)],
        "title": f"external-row-{i}",
    }


def write_parquet(path: Path, ids: list[int]) -> None:
    rows = [row(i) for i in ids]
    table = pa.table(
        {
            "id": pa.array([r["id"] for r in rows], type=pa.int64()),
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


def wait_refresh(client: MilvusClient, job_id: int, timeout_s: int = 60):
    state = None
    for _ in range(timeout_s):
        state = client.get_refresh_external_collection_progress(job_id)
        text = str(state)
        if "Completed" in text or "Failed" in text or "failed" in text:
            break
        time.sleep(1)
    return state


def refresh(client: MilvusClient):
    try:
        job_id = client.refresh_external_collection(collection_name=COLL)
        return {"job_id": job_id, "state": str(wait_refresh(client, job_id))}
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {exc}"}


def main() -> int:
    report: dict = {"uri": URI, "bucket": BUCKET, "collection": COLL, "steps": {}, "status": "done"}
    f1 = DATA_DIR / "part-000.parquet"
    f2 = DATA_DIR / "part-001.parquet"
    write_parquet(f1, [1, 2, 3, 4, 5])
    write_parquet(f2, [6, 7])

    report["steps"]["upload_bucket"] = mc(["mb", "--ignore-existing", f"probe/{BUCKET}"])
    report["steps"]["upload_part0"] = upload(f1, "part-000.parquet")

    client = MilvusClient(uri=URI, db_name=DB)
    try:
        report["server_version"] = client.get_server_version()
        if client.has_collection(COLL):
            client.drop_collection(COLL)

        try:
            schema = MilvusClient.create_schema(
                external_source=f"s3://{BUCKET}/data/",
                external_spec=json.dumps(SCHEMA_EXT),
            )
            schema.add_field(field_name="id", datatype=DataType.INT64, external_field="id")
            schema.add_field(field_name="vec", datatype=DataType.FLOAT_VECTOR, dim=DIM, external_field="vec")
            schema.add_field(field_name="title", datatype=DataType.VARCHAR, max_length=128, external_field="title")
            # External collections auto-generate __virtual_pk__; user-defined
            # primary key fields are rejected (probed 2026-12-23).
            index_params = client.prepare_index_params()
            index_params.add_index(field_name="vec", index_type="AUTOINDEX", metric_type="COSINE")
            client.create_collection(COLL, schema=schema, index_params=index_params)
            report["steps"]["create_collection"] = {"status": "ok", "external_source": f"s3://{BUCKET}/data/"}
        except Exception as exc:
            report["steps"]["create_collection"] = {"status": "error", "error": f"{type(exc).__name__}: {exc}"}
            raise

        report["steps"]["refresh_initial"] = refresh(client)
        try:
            info = client.describe_collection(COLL)
            report["steps"]["describe"] = {
                "external_source": getattr(info, "get", lambda *_: info)("external_source", None) if isinstance(info, dict) else None,
                "keys": sorted(info.keys()) if isinstance(info, dict) else str(type(info)),
            }
        except Exception as exc:
            report["steps"]["describe"] = {"error": f"{type(exc).__name__}: {exc}"}

        try:
            client.load_collection(COLL)
            report["steps"]["load"] = "ok"
        except Exception as exc:
            report["steps"]["load"] = f"{type(exc).__name__}: {exc}"

        try:
            rows = client.query(COLL, filter="id >= 0", output_fields=["id", "title"], limit=100)
            report["steps"]["query_initial"] = {"count": len(rows), "ids": sorted(r.get("id") for r in rows)}
        except Exception as exc:
            report["steps"]["query_initial"] = {"error": f"{type(exc).__name__}: {exc}"}

        try:
            res = client.search(COLL, data=[[0.0] * DIM], limit=3, output_fields=["title"])
            report["steps"]["search_initial"] = [
                {"id": h["id"], "distance": round(h.get("distance", 0), 6), "title": h["entity"]["title"]} for h in res[0]
            ]
        except Exception as exc:
            report["steps"]["search_initial"] = {"error": f"{type(exc).__name__}: {exc}"}

        try:
            client.insert(COLL, [{"id": 99, "vec": [0.0] * DIM, "title": "should-fail"}])
            report["steps"]["readonly_insert"] = {"status": "UNEXPECTED_SUCCESS"}
        except Exception as exc:
            report["steps"]["readonly_insert"] = {"status": "rejected", "error": f"{type(exc).__name__}: {str(exc)[:300]}"}

        # add a second parquet file, then explicit refresh
        report["steps"]["upload_part1"] = upload(f2, "part-001.parquet")
        report["steps"]["refresh_after_update"] = refresh(client)
        try:
            if client.has_collection(COLL):
                try:
                    client.release_collection(COLL)
                except Exception:
                    pass
                client.load_collection(COLL)
            rows = client.query(COLL, filter="id >= 0", output_fields=["id"], limit=100)
            report["steps"]["query_after_refresh"] = {"count": len(rows), "ids": sorted(r.get("id") for r in rows)}
        except Exception as exc:
            report["steps"]["query_after_refresh"] = {"error": f"{type(exc).__name__}: {exc}"}

        try:
            if client.has_collection(COLL):
                client.drop_collection(COLL)
            report["steps"]["drop_collection"] = "ok"
        except Exception as exc:
            report["steps"]["drop_collection"] = f"{type(exc).__name__}: {exc}"
    except Exception as exc:
        report["status"] = "error"
        report["fatal"] = f"{type(exc).__name__}: {exc}"
    finally:
        if hasattr(client, "close"):
            client.close()
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True, default=str))
    return 0 if report.get("status") == "done" else 1


if __name__ == "__main__":
    raise SystemExit(main())
