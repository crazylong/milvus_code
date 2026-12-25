#!/usr/bin/env python3
"""Article 10 evidence script: delete -> flush -> compaction -> release timeline (S4).

Runs on the isolated ``probe-cfg`` instance (v3.0.7, default storage settings) to
keep MinIO object listing available without touching the protected main instance
credentials. Drops its own collection at the end. Collects:
- insert / delete / immediate search+query / flush / compact / state poll / release / load
- ``get_collection_stats`` and ``get_load_state`` at each stage
- MinIO object counts scoped to the collection ID (insert_log / delta / stats_log)
- RSS samples before/after release
- Time Travel kwargs probe (records that SDK silently ignores them)
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import requests  # noqa: E402
from pymilvus import DataType  # noqa: E402

from app import get_client, make_docs, write_json, write_sha256sums, write_text  # noqa: E402

EVIDENCE = ROOT / "evidence" / "10"
URI = os.getenv("MILVUS_URI", "http://127.0.0.1:29530")
DB = os.getenv("MILVUS_DB", "")
HEALTH = os.getenv("MILVUS_HEALTH", "http://127.0.0.1:29091")
MINIO_CONTAINER = os.getenv("PROBE_MINIO_CONTAINER", "probe-cfg-minio")
MC_HOST = os.getenv("PROBE_MINIO_ALIAS", "http://minioadmin:minioadmin@127.0.0.1:9000")
COLL = "demo_10_delete_compaction"
DIM = 128
SEED = 20261223
TOTAL = 600
DELETE_MAX = 200


def run_cmd(cmd: list[str]) -> str:
    res = subprocess.run(cmd, capture_output=True, text=True)
    return (res.stdout + res.stderr).strip()


def rss() -> int | None:
    txt = requests.get(HEALTH.rstrip("/") + "/metrics", timeout=10).text
    for ln in txt.splitlines():
        if ln.startswith("process_resident_memory_bytes "):
            return int(float(ln.split()[1]))
    return None


def minio_objects(coll_id: int) -> dict:
    cmd = ["docker", "exec", "-e", f"MC_HOST_probe={MC_HOST}", MINIO_CONTAINER,
           "mc", "ls", "--recursive", "probe/a-bucket/files/"]
    out = run_cmd(cmd)
    hits = [ln for ln in out.splitlines() if str(coll_id) in ln]
    return {
        "total_matching_lines": len(hits),
        "insert_log": sum(1 for ln in hits if "insert_log" in ln),
        "stats_log": sum(1 for ln in hits if "stats_log" in ln),
        "delta_or_deleted": sum(1 for ln in hits if any(k in ln.lower() for k in ("delta", "deleted"))),
        "sample": hits[:6],
    }


def main() -> int:
    report: dict = {"steps": {}, "status": "done", "instance": URI, "minio_container": MINIO_CONTAINER}
    logs: list[str] = []

    def log(line: str) -> None:
        logs.append(line)
        print(line, flush=True)

    client = get_client(URI, db_name=DB)
    try:
        if client.has_collection(COLL):
            client.drop_collection(COLL)
        docs = make_docs(TOTAL, dim=DIM, seed=SEED)
        s = client.create_schema(auto_id=False, enable_dynamic_field=False)
        s.add_field("id", DataType.INT64, is_primary=True)
        s.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
        s.add_field("title", DataType.VARCHAR, max_length=64)
        s.add_field("category", DataType.VARCHAR, max_length=32)
        s.add_field("score", DataType.FLOAT)
        i = client.prepare_index_params()
        i.add_index(field_name="vec", index_type="AUTOINDEX", metric_type="COSINE")
        t0 = time.perf_counter()
        client.create_collection(COLL, schema=s, index_params=i)
        create_ms = (time.perf_counter() - t0) * 1000
        coll_id = client.describe_collection(COLL).get("collection_id")
        report["steps"]["create"] = {"elapsed_ms": round(create_ms, 2), "collection_id": coll_id}
        log(f"[create] {create_ms:.2f} ms id={coll_id}")

        t0 = time.perf_counter()
        client.insert(COLL, docs)
        insert_ms = (time.perf_counter() - t0) * 1000
        client.flush(COLL)
        client.load_collection(COLL)
        report["steps"]["insert"] = {
            "elapsed_ms": round(insert_ms, 2), "rows": TOTAL,
            "stats": client.get_collection_stats(COLL),
            "load_state": str(client.get_load_state(COLL)),
            "minio": minio_objects(coll_id), "rss_bytes": rss(),
        }
        log(f"[insert] {insert_ms:.2f} ms stats={report['steps']['insert']['stats']} "
            f"minio={report['steps']['insert']['minio']['total_matching_lines']}")

        # Use the exact vector of id=0 so that a stale (deleted) hit is observable in Top5.
        q = docs[0]["vec"]
        d = client.delete(COLL, ids=list(range(DELETE_MAX)))
        q_del = client.query(COLL, filter="id >= 0", output_fields=["id"], limit=1000)
        s_del = client.search(COLL, data=[q], limit=5, output_fields=[])
        report["steps"]["delete_immediate"] = {
            "delete_result": d,
            "query_count": len(q_del),
            "query_min_id": min(r["id"] for r in q_del),
            "search_ids": [h["id"] for h in s_del[0]],
            "search_deleted_hits": sum(1 for h in s_del[0] if h["id"] < DELETE_MAX),
            "stats": client.get_collection_stats(COLL),
            "minio": minio_objects(coll_id), "rss_bytes": rss(),
        }
        log(f"[delete_immediate] {d} query={len(q_del)} search={report['steps']['delete_immediate']['search_ids']} "
            f"stale={report['steps']['delete_immediate']['search_deleted_hits']}")

        client.flush(COLL)
        q_after_flush = client.query(COLL, filter="id >= 0", output_fields=["id"], limit=1000)
        s_after_flush = client.search(COLL, data=[q], limit=5, output_fields=[])
        report["steps"]["after_flush"] = {
            "query_count": len(q_after_flush),
            "query_min_id": min(r["id"] for r in q_after_flush),
            "search_ids": [h["id"] for h in s_after_flush[0]],
            "search_deleted_hits": sum(1 for h in s_after_flush[0] if h["id"] < DELETE_MAX),
            "stats": client.get_collection_stats(COLL),
            "minio": minio_objects(coll_id), "rss_bytes": rss(),
        }
        log(f"[after_flush] query={len(q_after_flush)} search={report['steps']['after_flush']['search_ids']} "
            f"minio={report['steps']['after_flush']['minio']['total_matching_lines']}")

        t0 = time.perf_counter()
        job_id = client.compact(COLL)
        compact_ms = (time.perf_counter() - t0) * 1000
        states = []
        for _ in range(40):
            st = client.get_compaction_state(job_id)
            states.append(st)
            if st.lower() in ("completed", "failed"):
                break
            time.sleep(1)
        q_after_compact = client.query(COLL, filter="id >= 0", output_fields=["id"], limit=1000)
        s_after_compact = client.search(COLL, data=[q], limit=5, output_fields=[])
        report["steps"]["after_compact"] = {
            "job_id": job_id, "submit_ms": round(compact_ms, 2),
            "state_poll": states, "final_state": states[-1] if states else None,
            "query_count": len(q_after_compact),
            "search_ids": [h["id"] for h in s_after_compact[0]],
            "search_deleted_hits": sum(1 for h in s_after_compact[0] if h["id"] < DELETE_MAX),
            "stats": client.get_collection_stats(COLL),
            "minio": minio_objects(coll_id), "rss_bytes": rss(),
        }
        log(f"[after_compact] job={job_id} state={states[-1]} query={len(q_after_compact)} "
            f"minio={report['steps']['after_compact']['minio']['total_matching_lines']}")

        rss_before = rss()
        client.release_collection(COLL)
        time.sleep(2)
        rss_released = rss()
        state_released = str(client.get_load_state(COLL))
        try:
            q_released = client.query(COLL, filter="id >= 0", output_fields=["id"], limit=10)
            release_query = {"status": "ok", "count": len(q_released)}
        except Exception as exc:
            release_query = {"status": "error", "error": f"{type(exc).__name__}: {exc}"}
        report["steps"]["release"] = {
            "rss_before_bytes": rss_before, "rss_after_bytes": rss_released,
            "load_state": state_released, "query": release_query,
        }
        log(f"[release] rss {rss_before} -> {rss_released} state={state_released} query={release_query['status']}")

        client.load_collection(COLL)
        s_reloaded = client.search(COLL, data=[q], limit=5, output_fields=[])
        report["steps"]["reload"] = {
            "search_ids": [h["id"] for h in s_reloaded[0]],
            "load_state": str(client.get_load_state(COLL)), "rss_bytes": rss(),
        }
        log(f"[reload] search={report['steps']['reload']['search_ids']}")

        tt_results = {}
        for label, kw in (
            ("query_time_travel_dict", {"time_travel": {"time": 460000000000000000}}),
            ("search_time_travel_dict", {"time_travel": {"time": 460000000000000000}}),
        ):
            try:
                if label.startswith("query"):
                    r = client.query(COLL, filter="id >= 0", output_fields=["id"], limit=5, **kw)
                    ids = [x["id"] for x in r]
                else:
                    r = client.search(COLL, data=[q], limit=5, output_fields=[], **kw)
                    ids = [h["id"] for h in r[0]]
                tt_results[label] = {"status": "ok_but_kwarg_ignored", "ids": ids}
            except Exception as exc:
                tt_results[label] = {"status": "error", "error": f"{type(exc).__name__}: {exc}"}
            log(f"[{label}] {tt_results[label]}")
        report["steps"]["time_travel_probe"] = tt_results

        # Minimal 10-row control: reproduce the classic "deleted vector still searchable"
        # before delta log is flushed, using the exact vector of id=0.
        ctrl = "demo_10_visibility_control"
        if client.has_collection(ctrl):
            client.drop_collection(ctrl)
        cdocs = make_docs(10, dim=DIM, seed=SEED)
        cs = client.create_schema(auto_id=False, enable_dynamic_field=False)
        cs.add_field("id", DataType.INT64, is_primary=True)
        cs.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
        cs.add_field("title", DataType.VARCHAR, max_length=64)
        cs.add_field("category", DataType.VARCHAR, max_length=32)
        cs.add_field("score", DataType.FLOAT)
        ci = client.prepare_index_params()
        ci.add_index(field_name="vec", index_type="AUTOINDEX", metric_type="COSINE")
        client.create_collection(ctrl, schema=cs, index_params=ci)
        client.insert(ctrl, cdocs)
        client.flush(ctrl)
        client.load_collection(ctrl)
        cq = cdocs[0]["vec"]
        control: dict = {}
        for stage in ("before_delete", "after_delete_immediate", "after_flush"):
            if stage == "after_delete_immediate":
                client.delete(ctrl, ids=[0])
            elif stage == "after_flush":
                client.flush(ctrl)
            r = client.search(ctrl, data=[cq], limit=3, output_fields=[])
            q = client.query(ctrl, filter="id >= 0", output_fields=["id"], limit=10)
            control[stage] = {
                "search_top3": [(h["id"], round(h["distance"], 4)) for h in r[0]],
                "query_ids": sorted(x["id"] for x in q),
            }
            log(f"[control:{stage}] {control[stage]}")
        report["steps"]["control_visibility"] = control
        client.drop_collection(ctrl)
    except Exception as exc:
        report["status"] = "error"
        report["fatal"] = f"{type(exc).__name__}: {exc}"
        log(f"[fatal] {report['fatal']}")
    finally:
        try:
            if client.has_collection(COLL):
                client.drop_collection(COLL)
        except Exception:
            pass
        client.close()
        lines = ["# 删除 → 可见性 → flush → compaction → release 时间线（probe-cfg）", "",
                 "| 阶段 | query 行数 | query 最小 id | search Top5（以 id=0 向量查询） | 已删命中 | stats.row_count | MinIO 对象行 | RSS(bytes) |",
                 "| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: |"]
        for key, label in (("insert", "insert+flush+load"), ("delete_immediate", "delete 立即"),
                           ("after_flush", "flush 后"), ("after_compact", "compact 后")):
            st = report["steps"].get(key, {})
            lines.append(f"| {label} | {st.get('query_count', '-')} | {st.get('query_min_id', '-')} | "
                         f"{st.get('search_ids', [])[:5]} | {st.get('search_deleted_hits', '-')} | "
                         f"{st.get('stats', {}).get('row_count', '-')} | "
                         f"{st.get('minio', {}).get('total_matching_lines', '-')} | {st.get('rss_bytes', '-')} |")
        ctrl = report["steps"].get("control_visibility")
        if ctrl:
            lines += ["", "## 10 行最小对照（以 id=0 的向量查询，Top3）", "",
                      "| 阶段 | search Top3 (id, distance) | query ids |",
                      "| --- | --- | --- |"]
            for stage, v in ctrl.items():
                lines.append(f"| {stage} | `{v['search_top3']}` | `{v['query_ids']}` |")
        write_text(EVIDENCE / "timeline.md", "\n".join(lines))
        write_text(EVIDENCE / "run.log", "\n".join(logs))
        write_json(EVIDENCE / "report.json", report)
        write_sha256sums(EVIDENCE)
    return 0 if report.get("status") == "done" else 1


if __name__ == "__main__":
    raise SystemExit(main())
