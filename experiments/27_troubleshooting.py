#!/usr/bin/env python3
"""Article 27: troubleshooting minimal reproductions (topic key L4)."""

from __future__ import annotations

import json
import statistics
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pymilvus import DataType, MilvusClient  # noqa: E402

from app.data import DEFAULT_SEED, make_docs, make_vectors  # noqa: E402
from app.evidence import write_json, write_sha256sums, write_text  # noqa: E402

EVIDENCE = ROOT / "evidence" / "27"
URI = "http://127.0.0.1:19530"
ADMIN = "http://127.0.0.1:9091"
DB = "demo_blog"
N = 4000
DIM = 64
QUERIES = 30
BATCH = 500


def log(msg: str) -> None:
    print(msg, flush=True)


def now_ms() -> float:
    return time.perf_counter() * 1000.0


def metric(name: str) -> float:
    with urllib.request.urlopen(ADMIN + "/metrics", timeout=10) as resp:
        for line in resp.read().decode("utf-8", errors="replace").splitlines():
            if line.startswith(name + "{"):
                return float(line.rsplit(" ", 1)[1])
            if line.startswith(name + " "):
                return float(line.rsplit(" ", 1)[1])
    return -1.0


def rss_mb() -> float:
    return round(metric("process_resident_memory_bytes") / 1048576, 2)


def build_indexed(client, name, docs, index_params):
    if client.has_collection(name):
        client.drop_collection(name)
    schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
    schema.add_field("id", DataType.INT64, is_primary=True)
    schema.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
    schema.add_field("title", DataType.VARCHAR, max_length=64)
    schema.add_field("category", DataType.VARCHAR, max_length=32)
    idx = client.prepare_index_params()
    idx.add_index(field_name="vec", metric_type="L2", **index_params)
    client.create_collection(name, schema=schema, index_params=idx)
    for start in range(0, len(docs), BATCH):
        chunk = docs[start:start + BATCH]
        client.insert(name, [
            {"id": d["id"], "vec": d["vec"], "title": d["title"], "category": d["category"]}
            for d in chunk
        ])
    client.flush(name)
    client.load_collection(name)


def search_ids(client, name, queries, limit, search_params=None, partition_names=None):
    ids = []
    lats = []
    for q in queries:
        t0 = now_ms()
        sp = {"metric_type": "L2", "params": search_params} if search_params else None
        res = client.search(name, data=[q], limit=limit, search_params=sp, output_fields=[],
                            partition_names=partition_names)
        lats.append(round(now_ms() - t0, 2))
        ids.append([int(h["id"]) for h in res[0]])
    return ids, lats


def recall_at_k(pred, truth):
    hits = 0
    total = 0
    for p, t in zip(pred, truth):
        hits += len(set(p) & set(t))
        total += len(t)
    return round(hits / total, 4) if total else 0.0


def pct(values, p):
    s = sorted(values)
    idx = min(len(s) - 1, int(round((len(s) - 1) * p)))
    return s[idx]


def attempt(fn):
    try:
        res = fn()
        return {"status": "ok", "result": res}
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "error": f"{type(exc).__name__}: {str(exc)[:300]}"}


def main() -> int:
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    report: dict = {"setup": {"rows": N, "dim": DIM, "queries": QUERIES,
                              "seed": DEFAULT_SEED, "query_seed": DEFAULT_SEED + 7,
                              "metric": "L2", "topk": 10},
                    "recall": {}, "latency": {}, "visibility": {}, "memory": {}, "cleanup": {}}
    client = MilvusClient(uri=URI, db_name=DB)
    docs = make_docs(count=N, dim=DIM)
    queries = make_vectors(QUERIES, dim=DIM, seed=DEFAULT_SEED + 7)

    flat = "demo_27_flat"
    ivf = "demo_27_ivf"
    hnsw = "demo_27_hnsw"
    build_indexed(client, flat, docs, {"index_type": "FLAT"})
    truth, lats = search_ids(client, flat, queries, 10)
    report["recall"]["baseline"] = "FLAT exact top10"
    report["latency"]["FLAT"] = {"p50_ms": pct(lats, 0.5), "p95_ms": pct(lats, 0.95),
                                 "queries": len(lats)}

    build_indexed(client, ivf, docs, {"index_type": "IVF_FLAT", "params": {"nlist": 512}})
    report["recall"]["ivf_flat"] = {}
    for nprobe in (1, 4, 16):
        pred, lats = search_ids(client, ivf, queries, 10, {"nprobe": nprobe})
        report["recall"]["ivf_flat"][f"nprobe_{nprobe}"] = recall_at_k(pred, truth)
        report["latency"][f"IVF_FLAT_nprobe_{nprobe}"] = {
            "p50_ms": pct(lats, 0.5), "p95_ms": pct(lats, 0.95),
        }

    build_indexed(client, hnsw, docs, {"index_type": "HNSW", "params": {"M": 16, "efConstruction": 100}})
    report["recall"]["hnsw"] = {}
    for ef in (10, 32, 128):
        pred, lats = search_ids(client, hnsw, queries, 10, {"ef": ef})
        report["recall"]["hnsw"][f"ef_{ef}"] = recall_at_k(pred, truth)
        report["latency"][f"HNSW_ef_{ef}"] = {"p50_ms": pct(lats, 0.5), "p95_ms": pct(lats, 0.95)}
    log(f"[27] recall={report['recall']}")

    part = "demo_27_part"
    if client.has_collection(part):
        client.drop_collection(part)
    schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
    schema.add_field("id", DataType.INT64, is_primary=True)
    schema.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
    schema.add_field("category", DataType.VARCHAR, max_length=32)
    idx = client.prepare_index_params()
    idx.add_index(field_name="vec", index_type="FLAT", metric_type="L2")
    client.create_collection(part, schema=schema, index_params=idx)
    client.create_partition(part, "p_storage")
    client.create_partition(part, "p_other")
    storage_docs = [d for d in docs if d["category"] == "storage"]
    other_docs = [d for d in docs if d["category"] != "storage"]
    client.insert(part, [{"id": d["id"], "vec": d["vec"], "category": d["category"]}
                         for d in storage_docs], partition_name="p_storage")
    client.insert(part, [{"id": d["id"], "vec": d["vec"], "category": d["category"]}
                         for d in other_docs], partition_name="p_other")
    client.flush(part)
    client.load_collection(part)
    full, _ = search_ids(client, part, queries, 10)
    scoped, _ = search_ids(client, part, queries, 10, partition_names=["p_storage"])
    report["recall"]["partition_scope"] = {
        "collection": part,
        "p_storage_rows": len(storage_docs),
        "p_other_rows": len(other_docs),
        "recall_full": recall_at_k(full, full),
        "recall_partition_scoped": recall_at_k(scoped, full),
        "fix": "omit wrong partition_names or query all partitions",
    }
    log(f"[27] partition_scope={report['recall']['partition_scope']}")

    vis = "demo_27_vis"
    if client.has_collection(vis):
        client.drop_collection(vis)
    schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
    schema.add_field("id", DataType.INT64, is_primary=True)
    schema.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
    idx = client.prepare_index_params()
    idx.add_index(field_name="vec", index_type="FLAT", metric_type="L2")
    client.create_collection(vis, schema=schema, index_params=idx)
    small = make_docs(count=100, dim=DIM)
    client.insert(vis, [{"id": d["id"], "vec": d["vec"]} for d in small])
    client.flush(vis)
    client.load_collection(vis)
    q0 = small[0]["vec"]

    def count_vis():
        rows = client.query(vis, filter="id >= 0", output_fields=["count(*)"])
        return int(rows[0]["count(*)"])

    before = count_vis()
    client.delete(vis, ids=[0, 1])
    immediate = count_vis()
    client.flush(vis)
    after_flush = count_vis()
    client.release_collection(vis)
    released = attempt(lambda: client.search(vis, data=[q0], limit=1))
    client.load_collection(vis)
    reloaded = attempt(lambda: [int(h["id"]) for h in client.search(vis, data=[q0], limit=1)[0]])
    report["visibility"] = {
        "count_before_delete": before,
        "count_immediate": immediate,
        "count_after_flush": after_flush,
        "search_after_release": released,
        "search_after_reload": reloaded,
    }
    log(f"[27] visibility={report['visibility']}")

    mem = "demo_27_mem"
    if client.has_collection(mem):
        client.drop_collection(mem)
    big = make_docs(count=20000, dim=128)
    rss_before = rss_mb()
    schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
    schema.add_field("id", DataType.INT64, is_primary=True)
    schema.add_field("vec", DataType.FLOAT_VECTOR, dim=128)
    idx = client.prepare_index_params()
    idx.add_index(field_name="vec", index_type="FLAT", metric_type="L2")
    client.create_collection(mem, schema=schema, index_params=idx)
    for start in range(0, len(big), 5000):
        chunk = big[start:start + 5000]
        client.insert(mem, [{"id": d["id"], "vec": d["vec"]} for d in chunk])
    client.flush(mem)
    client.load_collection(mem)
    rss_after = rss_mb()
    client.drop_collection(mem)
    time.sleep(2)
    rss_after_drop = rss_mb()
    report["memory"] = {
        "rows": 20000,
        "dim": 128,
        "rss_before_mb": rss_before,
        "rss_after_insert_mb": rss_after,
        "rss_after_drop_mb": rss_after_drop,
        "delta_mb": round(rss_after - rss_before, 2),
        "note": "single observation on a shared instance; RSS fluctuates, treat as coarse signal",
    }

    for name in (flat, ivf, hnsw, part, vis):
        if client.has_collection(name):
            client.drop_collection(name)
    report["cleanup"] = {
        "collections_left": [c for c in client.list_collections() if c.startswith("demo_27_")]
    }
    write_json(EVIDENCE / "report.json", report)
    write_summary(report)
    log("[27] done")
    return 0


def write_summary(report: dict) -> None:
    rec = report["recall"]
    lat = report["latency"]
    vis = report["visibility"]
    mem = report["memory"]
    lines = []
    lines.append("# 27 evidence: four symptoms")
    lines.append("")
    lines.append("## recall@10 (baseline FLAT exact)")
    for k, v in rec.get("ivf_flat", {}).items():
        lines.append("- IVF_FLAT " + k + ": " + str(v))
    for k, v in rec.get("hnsw", {}).items():
        lines.append("- HNSW " + k + ": " + str(v))
    ps = rec.get("partition_scope", {})
    if ps:
        lines.append("- partition scoped (p_storage rows " + str(ps["p_storage_rows"])
                     + ", p_other rows " + str(ps["p_other_rows"]) + "): recall "
                     + str(ps["recall_partition_scoped"]) + " vs full " + str(ps["recall_full"]))
    lines.append("")
    lines.append("## latency (30 queries)")
    for k, v in lat.items():
        lines.append("- " + k + ": P50 " + str(v["p50_ms"]) + " ms, P95 " + str(v["p95_ms"]) + " ms")
    lines.append("")
    lines.append("## visibility")
    lines.append("- count before / immediate / after flush: "
                 + str(vis["count_before_delete"]) + " / " + str(vis["count_immediate"])
                 + " / " + str(vis["count_after_flush"]))
    lines.append("- search after release: " + str(vis["search_after_release"])[:200])
    lines.append("- search after reload: " + str(vis["search_after_reload"])[:200])
    lines.append("")
    lines.append("## memory (single observation on shared instance)")
    lines.append("- RSS MB before / after insert / after drop: "
                 + str(mem["rss_before_mb"]) + " / " + str(mem["rss_after_insert_mb"])
                 + " / " + str(mem["rss_after_drop_mb"]) + ", delta " + str(mem["delta_mb"]))
    lines.append("- leftovers: " + str(report["cleanup"]["collections_left"]))
    write_text(EVIDENCE / "summary.md", "\n".join(lines))


if __name__ == "__main__":
    raise SystemExit(main())


