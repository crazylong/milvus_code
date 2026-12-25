#!/usr/bin/env python3
"""Article 12 evidence script: Storage V3 and Snapshot (S3).

Run once per isolated temporary instance (both use port 29530, one at a time):

  PROBE_MODE=storage  # on probe-storage (Storage V3 enabled): user.yaml,
                      # MinIO object tree, TEXT roundtrip proof
  PROBE_MODE=snap     # on probe-snap (Storage V3 enabled): snapshot lifecycle
                      # create/list/describe/mutate/restore/pin/unpin/drop + GC note

Each run writes evidence/12/<mode>.json and <mode>.log. Run
`--merge` after both parts to produce report.json and SHA256SUMS.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pymilvus import DataType  # noqa: E402

from app import get_client, write_json, write_sha256sums, write_text  # noqa: E402

EVIDENCE = ROOT / "evidence" / "12"
URI = os.getenv("MILVUS_URI", "http://127.0.0.1:29530")
DB = os.getenv("MILVUS_DB", "")
MINIO_CONTAINER = os.getenv("PROBE_MINIO_CONTAINER", "probe-storage-minio")
MC_HOST = os.getenv("PROBE_MINIO_ALIAS", "http://minioadmin:minioadmin@127.0.0.1:9000")
DIM = 8
COLL_S = "demo_12_storage_v3"
COLL_SRC = "demo_12_snapshot_src"
COLL_DST = "demo_12_snapshot_restored"
SNAP = "snap_article_12"


def mc(args: list[str]) -> str:
    res = subprocess.run(
        ["docker", "exec", "-e", f"MC_HOST_probe={MC_HOST}", MINIO_CONTAINER, "mc", *args],
        capture_output=True, text=True,
    )
    return (res.stdout + res.stderr).strip()


def make_rows(ids: list[int]) -> list[dict]:
    return [{"id": i, "vec": [float((i + j) % 7) / 7 for j in range(DIM)], "label": f"row-{i}"} for i in ids]


def run_storage() -> dict:
    report: dict = {"mode": "storage", "uri": URI, "status": "done", "steps": {}}
    client = get_client(uri=URI, db_name=DB)
    try:
        report["server_version"] = client.get_server_version()
        user_yaml = Path("/opt/tmp/milvus-probe/storage/user.yaml")
        report["steps"]["user_yaml"] = user_yaml.read_text(encoding="utf-8").strip() if user_yaml.exists() else "(missing)"
        tree = mc(["ls", "--recursive", "probe/a-bucket"])
        tree_lines = tree.splitlines()
        report["steps"]["minio_tree"] = {
            "object_lines": len(tree_lines),
            "sample": tree_lines[:12],
            "has_manifest_prefix": any("manifest" in ln.lower() for ln in tree_lines),
        }
        if client.has_collection(COLL_S):
            client.drop_collection(COLL_S)
        schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
        schema.add_field("id", DataType.INT64, is_primary=True)
        schema.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
        schema.add_field("body", DataType.TEXT)
        idx = client.prepare_index_params()
        idx.add_index(field_name="vec", index_type="AUTOINDEX", metric_type="COSINE")
        client.create_collection(COLL_S, schema=schema, index_params=idx)
        body = "Storage V3 enabled " * 10
        client.insert(COLL_S, [{"id": 1, "vec": [0.1] * DIM, "body": body}])
        client.flush(COLL_S)
        client.load_collection(COLL_S)
        q = client.query(COLL_S, filter="id == 1", output_fields=["id", "body"])
        report["steps"]["text_proof"] = {
            "created_with_text": True,
            "roundtrip_equal": bool(q) and q[0]["body"] == body,
            "returned_chars": len(q[0]["body"]) if q else 0,
        }
        client.drop_collection(COLL_S)
    except Exception as exc:
        report["status"] = "error"
        report["fatal"] = f"{type(exc).__name__}: {exc}"
    finally:
        if hasattr(client, "close"):
            client.close()
    return report


def run_snap() -> dict:
    report: dict = {"mode": "snap", "uri": URI, "status": "done", "steps": {}}
    client = get_client(uri=URI, db_name=DB)
    try:
        report["server_version"] = client.get_server_version()
        for name in (COLL_DST, COLL_SRC):
            if client.has_collection(name):
                client.drop_collection(name)
        schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
        schema.add_field("id", DataType.INT64, is_primary=True)
        schema.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
        schema.add_field("label", DataType.VARCHAR, max_length=64)
        idx = client.prepare_index_params()
        idx.add_index(field_name="vec", index_type="AUTOINDEX", metric_type="COSINE")
        client.create_collection(COLL_SRC, schema=schema, index_params=idx)
        client.insert(COLL_SRC, make_rows(list(range(10))))
        client.flush(COLL_SRC)
        client.load_collection(COLL_SRC)
        report["steps"]["initial"] = {
            "ids": sorted(r["id"] for r in client.query(COLL_SRC, filter="id >= 0",
                                                        output_fields=["id"], limit=100))
        }
        client.create_snapshot(snapshot_name=SNAP, collection_name=COLL_SRC,
                               description="Article 12 snapshot lifecycle")
        names = client.list_snapshots(collection_name=COLL_SRC)
        details = []
        for name in names:
            info = client.describe_snapshot(snapshot_name=name, collection_name=COLL_SRC)
            details.append({
                "name": info.name, "collection_name": info.collection_name,
                "create_ts": info.create_ts, "s3_location": info.s3_location,
                "partition_names": list(info.partition_names),
            })
        report["steps"]["list_describe"] = {"names": names, "details": details}

        client.insert(COLL_SRC, make_rows(list(range(10, 15))))
        client.delete(COLL_SRC, ids=[0, 1, 2, 3, 4])
        client.flush(COLL_SRC)
        report["steps"]["after_mutation"] = {
            "ids": sorted(r["id"] for r in client.query(COLL_SRC, filter="id >= 0",
                                                        output_fields=["id"], limit=100))
        }

        job_id = client.restore_snapshot(
            snapshot_name=SNAP, source_collection_name=COLL_SRC,
            target_collection_name=COLL_DST,
        )
        state = None
        for _ in range(30):
            state = client.get_restore_snapshot_state(job_id)
            sd = state if isinstance(state, dict) else getattr(state, "to_dict", lambda: str(state))()
            text = json.dumps(sd, default=str)
            if "Completed" in text or "completed" in text or "Failed" in text or "failed" in text:
                state = sd
                break
            time.sleep(1)
        client.load_collection(COLL_DST)
        restored_ids = sorted(r["id"] for r in client.query(COLL_DST, filter="id >= 0",
                                                            output_fields=["id"], limit=100))
        report["steps"]["restore"] = {
            "job_id": job_id, "state": str(state)[:500], "restored_ids": restored_ids,
        }

        pin_id = client.pin_snapshot_data(snapshot_name=SNAP, collection_name=COLL_SRC, ttl_seconds=120)
        client.unpin_snapshot_data(pin_id)
        report["steps"]["pin_unpin"] = {"pin_id": pin_id, "status": "ok"}

        snap_tree_before = mc(["ls", "--recursive", "probe/a-bucket/files/snapshots"])
        client.drop_snapshot(snapshot_name=SNAP, collection_name=COLL_SRC)
        remaining = client.list_snapshots(collection_name=COLL_SRC)
        time.sleep(5)
        snap_tree_after = mc(["ls", "--recursive", "probe/a-bucket/files/snapshots"])
        report["steps"]["drop_and_gc_note"] = {
            "remaining_snapshots": remaining,
            "snapshot_object_lines_before_drop": len(snap_tree_before.splitlines()),
            "snapshot_object_lines_5s_after_drop": len(snap_tree_after.splitlines()),
            "note": "GC 为后台异步；仅记录 5 秒后的对象数，不推算回收延迟",
        }
        for name in (COLL_DST, COLL_SRC):
            if client.has_collection(name):
                client.drop_collection(name)
    except Exception as exc:
        report["status"] = "error"
        report["fatal"] = f"{type(exc).__name__}: {exc}"
    finally:
        if hasattr(client, "close"):
            client.close()
    return report


def merge() -> None:
    combined: dict = {"status": "done", "parts": {}}
    for mode in ("storage", "snap"):
        p = EVIDENCE / f"{mode}.json"
        combined["parts"][mode] = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"status": "missing"}
    if any(v.get("status") != "done" for v in combined["parts"].values()):
        combined["status"] = "error"
    write_json(EVIDENCE / "report.json", combined)
    write_sha256sums(EVIDENCE)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=("storage", "snap", "merge"), required=True)
    args = ap.parse_args()
    if args.mode == "merge":
        merge()
        print("[merge] done")
        return 0
    report = run_storage() if args.mode == "storage" else run_snap()
    write_json(EVIDENCE / f"{args.mode}.json", report)
    print(json.dumps(report, ensure_ascii=False, indent=2, default=str))
    return 0 if report.get("status") == "done" else 1


if __name__ == "__main__":
    raise SystemExit(main())
