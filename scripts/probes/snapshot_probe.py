#!/usr/bin/env python3
"""T1.2 probe: Snapshot lifecycle on a temporary instance (Storage V3 enabled).

Steps: create collection -> insert 10 -> flush -> create_snapshot -> list /
describe -> mutate (insert + delete + flush) -> show current state ->
restore_snapshot into a new collection and query it (snapshot view read) ->
pin / unpin -> drop_snapshot -> drop collections.

Every step is captured; a failing step is recorded instead of aborting the
whole report so the capability matrix is complete.

Env: MILVUS_URI (default probe 29530), MILVUS_DB (default "" = default db).
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from pymilvus import DataType, MilvusClient  # noqa: E402

URI = os.getenv("MILVUS_URI", "http://127.0.0.1:29530")
DB = os.getenv("MILVUS_DB", "")
SRC = "demo_snap_probe"
DST = "demo_snap_restored"
SNAP = "snap_probe_1"
DIM = 8


def make_rows(ids: list[int]) -> list[dict]:
    return [{"id": i, "vec": [float((i + j) % 7) / 7 for j in range(DIM)], "label": f"row-{i}"} for i in ids]


def main() -> int:
    report: dict = {
        "uri": URI,
        "database": DB or "(default)",
        "steps": {},
        "status": "done",
    }
    client = MilvusClient(uri=URI, db_name=DB)
    try:
        report["server_version"] = client.get_server_version()
        for name in (DST, SRC):
            if client.has_collection(name):
                client.drop_collection(name)

        schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
        schema.add_field("id", DataType.INT64, is_primary=True)
        schema.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
        schema.add_field("label", DataType.VARCHAR, max_length=64)
        idx = client.prepare_index_params()
        idx.add_index(field_name="vec", index_type="AUTOINDEX", metric_type="COSINE")
        client.create_collection(SRC, schema=schema, index_params=idx)
        client.insert(SRC, make_rows(list(range(10))))
        client.flush(SRC)
        client.load_collection(SRC)
        report["steps"]["initial"] = {"ids": sorted(r["id"] for r in client.query(SRC, filter="id >= 0", output_fields=["id"], limit=100))}

        try:
            client.create_snapshot(snapshot_name=SNAP, collection_name=SRC, description="T1.2 probe")
            report["steps"]["create_snapshot"] = {"status": "ok"}
        except Exception as exc:
            report["steps"]["create_snapshot"] = {"status": "error", "error": f"{type(exc).__name__}: {exc}"}
            raise

        try:
            names = client.list_snapshots(collection_name=SRC)
            infos = []
            for name in names:
                info = client.describe_snapshot(snapshot_name=name, collection_name=SRC)
                infos.append({
                    "name": info.name,
                    "collection_name": info.collection_name,
                    "create_ts": info.create_ts,
                    "s3_location": info.s3_location,
                    "partition_names": list(info.partition_names),
                })
            report["steps"]["list_describe"] = {"status": "ok", "names": names, "details": infos}
        except Exception as exc:
            report["steps"]["list_describe"] = {"status": "error", "error": f"{type(exc).__name__}: {exc}"}

        # mutate after snapshot: add 5 rows, delete first 5
        client.insert(SRC, make_rows(list(range(10, 15))))
        client.delete(SRC, ids=[0, 1, 2, 3, 4])
        client.flush(SRC)
        report["steps"]["after_mutation"] = {
            "ids": sorted(r["id"] for r in client.query(SRC, filter="id >= 0", output_fields=["id"], limit=100)),
        }

        try:
            job_id = client.restore_snapshot(
                snapshot_name=SNAP,
                source_collection_name=SRC,
                target_collection_name=DST,
            )
            state = None
            for _ in range(30):
                state = client.get_restore_snapshot_state(job_id)
                state_dict = state if isinstance(state, dict) else getattr(state, "to_dict", lambda: str(state))()
                text = json.dumps(state_dict, default=str)
                if "Completed" in text or "completed" in text or "Success" in text:
                    break
                if "Failed" in text or "failed" in text:
                    break
                time.sleep(1)
            if client.has_collection(DST):
                client.load_collection(DST)
                restored_ids = sorted(r["id"] for r in client.query(DST, filter="id >= 0", output_fields=["id"], limit=100))
            else:
                restored_ids = None
            report["steps"]["restore"] = {
                "status": "ok",
                "job_id": job_id,
                "final_state": state_dict if "state_dict" in locals() else str(state),
                "restored_ids": restored_ids,
            }
        except Exception as exc:
            report["steps"]["restore"] = {"status": "error", "error": f"{type(exc).__name__}: {exc}"}

        try:
            pin_id = client.pin_snapshot_data(snapshot_name=SNAP, collection_name=SRC, ttl_seconds=120)
            report["steps"]["pin"] = {"status": "ok", "pin_id": pin_id}
            try:
                client.unpin_snapshot_data(pin_id)
                report["steps"]["unpin"] = {"status": "ok", "pin_id": pin_id}
            except Exception as exc:
                report["steps"]["unpin"] = {"status": "error", "error": f"{type(exc).__name__}: {exc}"}
        except Exception as exc:
            report["steps"]["pin"] = {"status": "error", "error": f"{type(exc).__name__}: {exc}"}

        try:
            client.drop_snapshot(snapshot_name=SNAP, collection_name=SRC)
            report["steps"]["drop_snapshot"] = {"status": "ok", "remaining": client.list_snapshots(collection_name=SRC)}
        except Exception as exc:
            report["steps"]["drop_snapshot"] = {"status": "error", "error": f"{type(exc).__name__}: {exc}"}

        for name in (DST, SRC):
            try:
                if client.has_collection(name):
                    client.drop_collection(name)
            except Exception:
                pass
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
