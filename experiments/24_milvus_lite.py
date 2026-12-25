#!/usr/bin/env python3
"""Article 24: Milvus Lite local prototype (topic key L1).

Run with /opt/envs/milvus-lite/bin/python.
"""

from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pymilvus  # noqa: E402
from pymilvus import DataType, Function, FunctionType, MilvusClient  # noqa: E402

from app.data import make_docs  # noqa: E402
from app.evidence import write_json, write_sha256sums, write_text  # noqa: E402

EVIDENCE = ROOT / "evidence" / "24"
DIM = 16
N = 200
LITE_DIR = Path("/tmp/milvus-blog-24")
LITE_DB = LITE_DIR / "milvus_lite.db"
LOCAL_COLL = "demo_24_local"
REMOTE_URI = "http://127.0.0.1:19530"
REMOTE_DB = "demo_blog"
REMOTE_COLL = "demo_24_lite_parity"
QUERY_ID = 7


def now_ms() -> float:
    return time.perf_counter() * 1000.0


def log(msg: str) -> None:
    print(msg, flush=True)


def attempt(fn) -> dict:
    try:
        res = fn()
        if res is None:
            res = "(ok)"
        return {"status": "ok", "result": res}
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "error": f"{type(exc).__name__}: {str(exc)[:400]}"}


def ids_of(client: MilvusClient, coll: str, filt: str = "id >= 0", limit: int = 1000) -> list:
    rows = client.query(coll, filter=filt, output_fields=["id"], limit=limit)
    return sorted(int(r["id"]) for r in rows)


def count_of(client: MilvusClient, coll: str) -> int:
    rows = client.query(coll, filter="id >= 0", output_fields=["count(*)"])
    return int(rows[0]["count(*)"])


def build_schema(client: MilvusClient):
    s = client.create_schema(auto_id=False, enable_dynamic_field=False)
    s.add_field("id", DataType.INT64, is_primary=True)
    s.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
    s.add_field("title", DataType.VARCHAR, max_length=64)
    s.add_field("category", DataType.VARCHAR, max_length=32)
    s.add_field("score", DataType.FLOAT)
    return s


def run_flow(client: MilvusClient, coll: str, docs: list, query_vec: list) -> dict:
    """Create/insert/search/delete flow shared by Lite and the server."""

    out: dict = {"collection": coll, "steps": {}}
    if client.has_collection(coll):
        client.drop_collection(coll)

    t0 = now_ms()
    idx = client.prepare_index_params()
    idx.add_index(field_name="vec", index_type="FLAT", metric_type="L2")
    client.create_collection(coll, schema=build_schema(client), index_params=idx)
    out["steps"]["create_ms"] = round(now_ms() - t0, 2)

    t0 = now_ms()
    client.insert(coll, docs)
    out["steps"]["insert_ms"] = round(now_ms() - t0, 2)
    out["steps"]["inserted"] = len(docs)
    out["steps"]["flush"] = attempt(lambda: client.flush(coll))
    out["steps"]["count_before_delete"] = attempt(lambda: count_of(client, coll))

    t0 = now_ms()
    res = client.search(coll, data=[query_vec], anns_field="vec", limit=5,
                        output_fields=["title", "category"])
    out["steps"]["search_ms"] = round(now_ms() - t0, 2)
    out["steps"]["search_top5"] = [
        {"id": int(h["id"]), "distance": round(float(h["distance"]), 6),
         "title": h["entity"]["title"], "category": h["entity"]["category"]}
        for h in res[0]
    ]

    res_f = client.search(coll, data=[query_vec], anns_field="vec", limit=3,
                          filter='category == "storage"', output_fields=["category"])
    out["steps"]["filtered_top3"] = [
        {"id": int(h["id"]), "distance": round(float(h["distance"]), 6),
         "category": h["entity"]["category"]}
        for h in res_f[0]
    ]

    out["steps"]["query_ids_lt5"] = attempt(lambda: ids_of(client, coll, "id < 5"))
    out["steps"]["describe"] = attempt(
        lambda: [f["name"] for f in client.describe_collection(coll)["fields"]]
    )

    t0 = now_ms()
    out["steps"]["delete"] = attempt(lambda: client.delete(coll, ids=[0, 1]))
    out["steps"]["delete_ms"] = round(now_ms() - t0, 2)
    out["steps"]["count_after_delete_immediate"] = attempt(lambda: count_of(client, coll))
    out["steps"]["ids_after_delete_immediate"] = attempt(
        lambda: ids_of(client, coll, "id in [0, 1, 2]")
    )
    out["steps"]["flush_after_delete"] = attempt(lambda: client.flush(coll))
    out["steps"]["count_after_delete_flush"] = attempt(lambda: count_of(client, coll))
    out["steps"]["ids_after_delete_flush"] = attempt(
        lambda: ids_of(client, coll, "id in [0, 1, 2]")
    )
    res_after = client.search(coll, data=[query_vec], anns_field="vec", limit=5,
                              output_fields=["title"])
    out["steps"]["search_top5_after_delete"] = [
        {"id": int(h["id"]), "distance": round(float(h["distance"]), 6),
         "title": h["entity"]["title"]}
        for h in res_after[0]
    ]
    return out


def probe_features(client: MilvusClient, base_coll: str) -> dict:
    probes: dict = {}

    def text_field():
        c = "demo_24_p_text"
        if client.has_collection(c):
            client.drop_collection(c)
        s = client.create_schema(auto_id=False, enable_dynamic_field=False)
        s.add_field("id", DataType.INT64, is_primary=True)
        s.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
        s.add_field("body", DataType.TEXT)
        idx = client.prepare_index_params()
        idx.add_index(field_name="vec", index_type="FLAT", metric_type="L2")
        client.create_collection(c, schema=s, index_params=idx)
        client.insert(c, [{"id": 0, "vec": [0.1] * DIM, "body": "hello text field"}])
        got = client.query(c, filter="id == 0", output_fields=["body"])
        fields = [f["name"] for f in client.describe_collection(c)["fields"]]
        client.drop_collection(c)
        return {"fields": fields, "query": got}

    probes["text_field"] = attempt(text_field)

    def bm25():
        c = "demo_24_p_bm25"
        if client.has_collection(c):
            client.drop_collection(c)
        s = client.create_schema(auto_id=False, enable_dynamic_field=False)
        s.add_field("id", DataType.INT64, is_primary=True)
        s.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
        s.add_field("body", DataType.TEXT)
        s.add_field("sparse", DataType.SPARSE_FLOAT_VECTOR)
        s.add_function(Function(
            name="bm25", function_type=FunctionType.BM25,
            input_field_names=["body"], output_field_names=["sparse"],
        ))
        idx = client.prepare_index_params()
        idx.add_index(field_name="vec", index_type="FLAT", metric_type="L2")
        idx.add_index(field_name="sparse", index_type="SPARSE_INVERTED_INDEX", metric_type="BM25")
        client.create_collection(c, schema=s, index_params=idx)
        client.insert(c, [{"id": 0, "vec": [0.1] * DIM, "body": "milvus storage bm25"},
                          {"id": 1, "vec": [0.2] * DIM, "body": "other text"}])
        client.flush(c)
        res = client.search(c, data=["milvus storage"], anns_field="sparse", limit=2,
                            output_fields=["body"])
        ids = [int(h["id"]) for h in res[0]]
        client.drop_collection(c)
        return {"bm25_ids": ids}

    probes["bm25_function"] = attempt(bm25)

    def snapshot():
        name = "snap_24_lite"
        client.create_snapshot(snapshot_name=name, collection_name=base_coll,
                               description="lite snapshot probe")
        listed = [str(x) for x in client.list_snapshots(collection_name=base_coll)]
        client.drop_snapshot(snapshot_name=name, collection_name=base_coll)
        return {"listed": listed}

    probes["snapshot_api"] = attempt(snapshot)

    def add_field():
        c = "demo_24_p_addf"
        if client.has_collection(c):
            client.drop_collection(c)
        s = client.create_schema(auto_id=False, enable_dynamic_field=False)
        s.add_field("id", DataType.INT64, is_primary=True)
        s.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
        s.add_field("title", DataType.VARCHAR, max_length=32)
        idx = client.prepare_index_params()
        idx.add_index(field_name="vec", index_type="FLAT", metric_type="L2")
        client.create_collection(c, schema=s, index_params=idx)
        client.insert(c, [{"id": 0, "vec": [0.1] * DIM, "title": "a"}])
        try:
            client.add_collection_field(c, "extra", DataType.VARCHAR, nullable=True, max_length=32)
            return {"fields_after": [f["name"] for f in client.describe_collection(c)["fields"]]}
        finally:
            if client.has_collection(c):
                client.drop_collection(c)

    probes["add_collection_field"] = attempt(add_field)

    def external():
        c = "demo_24_p_ext"
        if client.has_collection(c):
            client.drop_collection(c)
        spec = {"format": "parquet",
                "columns": [{"name": "vec", "type": "float_vector", "dim": DIM}]}
        s = MilvusClient.create_schema(
            external_source="s3://demo-ext-parquet/data/",
            external_spec=json.dumps(spec),
        )
        s.add_field(field_name="vec", datatype=DataType.FLOAT_VECTOR, dim=DIM, external_field="vec")
        idx = client.prepare_index_params()
        idx.add_index(field_name="vec", index_type="AUTOINDEX", metric_type="L2")
        client.create_collection(c, schema=s, index_params=idx)
        client.drop_collection(c)
        return {"created": True}

    probes["external_collection"] = attempt(external)

    def strong():
        c = "demo_24_p_strong"
        if client.has_collection(c):
            client.drop_collection(c)
        s = client.create_schema(auto_id=False, enable_dynamic_field=False)
        s.add_field("id", DataType.INT64, is_primary=True)
        s.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
        idx = client.prepare_index_params()
        idx.add_index(field_name="vec", index_type="FLAT", metric_type="L2")
        client.create_collection(c, schema=s, index_params=idx, consistency_level="Strong")
        client.insert(c, [{"id": 0, "vec": [0.1] * DIM}])
        got = client.query(c, filter="id == 0", output_fields=["id"])
        client.drop_collection(c)
        return {"query": got}

    probes["consistency_strong"] = attempt(strong)
    return probes


def main() -> int:
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    report: dict = {"versions": {}, "steps": {}}
    try:
        import milvus_lite
        report["versions"]["milvus_lite"] = getattr(milvus_lite, "__version__", "unknown")
    except Exception as exc:  # noqa: BLE001
        report["versions"]["milvus_lite"] = f"error: {exc}"
    report["versions"]["pymilvus"] = pymilvus.__version__

    if LITE_DIR.exists():
        shutil.rmtree(LITE_DIR)
    LITE_DIR.mkdir(parents=True, exist_ok=True)

    docs = make_docs(count=N, dim=DIM)
    lite = MilvusClient(str(LITE_DB))
    report["steps"]["lite"] = {}
    report["steps"]["lite"]["server_version"] = attempt(lambda: lite.get_server_version())
    report["steps"]["lite"]["flow"] = run_flow(lite, LOCAL_COLL, docs, docs[QUERY_ID]["vec"])
    report["steps"]["lite"]["feature_probes"] = probe_features(lite, LOCAL_COLL)
    lite.close()

    remote = MilvusClient(uri=REMOTE_URI, db_name=REMOTE_DB)
    report["steps"]["remote"] = {}
    report["steps"]["remote"]["server_version"] = attempt(lambda: remote.get_server_version())
    report["steps"]["remote"]["flow"] = run_flow(remote, REMOTE_COLL, docs, docs[QUERY_ID]["vec"])

    lf = report["steps"]["lite"]["flow"]["steps"]
    rf = report["steps"]["remote"]["flow"]["steps"]
    lite_ids = [h["id"] for h in lf["search_top5"]]
    remote_ids = [h["id"] for h in rf["search_top5"]]
    report["parity"] = {
        "lite_top5_ids": lite_ids,
        "remote_top5_ids": remote_ids,
        "top5_ids_equal": lite_ids == remote_ids,
        "distance_max_abs_diff": max(
            abs(a["distance"] - b["distance"]) for a, b in zip(lf["search_top5"], rf["search_top5"])
        ),
        "filtered_ids_lite": [h["id"] for h in lf["filtered_top3"]],
        "filtered_ids_remote": [h["id"] for h in rf["filtered_top3"]],
        "filtered_ids_equal": [h["id"] for h in lf["filtered_top3"]]
        == [h["id"] for h in rf["filtered_top3"]],
    }

    shutil.rmtree(LITE_DIR, ignore_errors=True)
    report["cleanup"] = {"lite_dir_removed": not LITE_DIR.exists()}
    try:
        if remote.has_collection(REMOTE_COLL):
            remote.drop_collection(REMOTE_COLL)
        report["cleanup"]["remote_collection_dropped"] = True
    except Exception as exc:  # noqa: BLE001
        report["cleanup"]["remote_collection_dropped"] = f"error: {exc}"

    write_json(EVIDENCE / "report.json", report)

    lines = [
        "# 24 篇证据摘要：Milvus Lite 本地原型与迁移 Standalone",
        "",
        f"- milvus-lite：`{report['versions'].get('milvus_lite')}`；pymilvus：`{report['versions'].get('pymilvus')}`",
        f"- Lite server_version：`{report['steps']['lite'].get('server_version')}`；主实例：`{report['steps']['remote'].get('server_version')}`",
        f"- Lite flow：插入 `{lf['inserted']}` 行，删除前 `{lf['count_before_delete']}`，删除后立即 `{lf.get('count_after_delete_immediate')}`，flush 后 `{lf.get('count_after_delete_flush')}`",
        f"- 主实例 flow：插入 `{rf['inserted']}` 行，删除前 `{rf['count_before_delete']}`，删除后立即 `{rf.get('count_after_delete_immediate')}`，flush 后 `{rf.get('count_after_delete_flush')}`",
        "",
        "## 端到端对照",
        "",
        "| 项 | Lite | 主实例 | 一致 |",
        "| --- | --- | --- | --- |",
        f"| Top5 ID | `{lite_ids}` | `{remote_ids}` | `{report['parity']['top5_ids_equal']}` |",
        f"| Top5 距离最大差 | {report['parity']['distance_max_abs_diff']} | - | - |",
        f"| 过滤 Top3 ID | `{report['parity']['filtered_ids_lite']}` | `{report['parity']['filtered_ids_remote']}` | `{report['parity']['filtered_ids_equal']}` |",
        "",
        "## 3.0 特性探针（Lite）",
        "",
        "| 特性 | 结果 | 说明 |",
        "| --- | --- | --- |",
    ]
    for name, val in report["steps"]["lite"]["feature_probes"].items():
        if val.get("status") == "ok":
            lines.append(f"| `{name}` | ok | `{str(val.get('result'))[:160]}` |")
        else:
            lines.append(f"| `{name}` | error | `{str(val.get('error'))[:220]}` |")
    write_text(EVIDENCE / "summary.md", "\n".join(lines))
    write_sha256sums(EVIDENCE)
    log(f"[24] parity={json.dumps(report['parity'], ensure_ascii=False)}")
    for name, val in report["steps"]["lite"]["feature_probes"].items():
        log(f"[24] probe {name}: {val.get('status')} {str(val.get('error') or val.get('result'))[:140]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
