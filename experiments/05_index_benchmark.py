#!/usr/bin/env python3
"""Article 05 evidence script: index recall/latency/build benchmark (S3).

Fixed seed 20261223, dim 128, sizes 10k/50k/100k, 50 fixed query vectors.
For each size and index (FLAT, IVF_FLAT, HNSW, AUTOINDEX):
- insert/flush/load elapsed ms
- P50/P99 search latency over 50 queries (limit=10)
- recall@10 against FLAT exact top-10 ID sets on the same dataset
- server process RSS sampled from /metrics (standalone-wide, not index-only)

All outputs go to evidence/05/ with SHA256SUMS; demo_05_* collections are
dropped after every run.
"""

from __future__ import annotations

import json
import statistics
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import requests  # noqa: E402
from pymilvus import DataType  # noqa: E402

from app import get_client, make_vectors, write_json, write_sha256sums, write_text  # noqa: E402

EVIDENCE = ROOT / "evidence" / "05"
DIM = 128
SEED = 20261223
SIZES = (10000, 50000, 100000)
QUERIES = 50
BATCH = 5000
METRICS_URL = "http://127.0.0.1:9091/metrics"


def now_ms() -> float:
    return round(time.perf_counter() * 1000, 2)


def server_rss_mb() -> float | None:
    try:
        text = requests.get(METRICS_URL, timeout=5).text
        for line in text.splitlines():
            if line.startswith("process_resident_memory_bytes "):
                return round(float(line.split()[1]) / (1024 * 1024), 2)
    except Exception:
        pass
    return None


def index_spec(kind: str, rows: int) -> tuple[dict, dict]:
    """Return (create_index_params, search_params)."""
    if kind == "FLAT":
        return {"index_type": "FLAT", "metric_type": "L2"}, {}
    if kind == "IVF_FLAT":
        nlist = max(64, int(rows ** 0.5))
        return {"index_type": "IVF_FLAT", "metric_type": "L2", "params": {"nlist": nlist}}, {"nprobe": 16}
    if kind == "HNSW":
        return {"index_type": "HNSW", "metric_type": "L2",
                "params": {"M": 16, "efConstruction": 200}}, {"ef": 64}
    if kind == "AUTOINDEX":
        return {"index_type": "AUTOINDEX", "metric_type": "L2"}, {}
    raise ValueError(kind)


def run_one(client, name: str, vectors: list[list[float]], kind: str) -> dict:
    create_params, search_params = index_spec(kind, len(vectors))
    if client.has_collection(name):
        client.drop_collection(name)
    schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
    schema.add_field("id", DataType.INT64, is_primary=True)
    schema.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
    idx = client.prepare_index_params()
    idx.add_index(field_name="vec", **create_params)
    rss_before = server_rss_mb()
    t0 = now_ms()
    client.create_collection(name, schema=schema, index_params=idx)
    create_ms = round(now_ms() - t0, 2)
    t0 = now_ms()
    for start in range(0, len(vectors), BATCH):
        chunk = vectors[start:start + BATCH]
        client.insert(name, [{"id": start + i, "vec": chunk[i]} for i in range(len(chunk))])
    insert_ms = round(now_ms() - t0, 2)
    t0 = now_ms()
    client.flush(name)
    flush_ms = round(now_ms() - t0, 2)
    t0 = now_ms()
    client.load_collection(name)
    load_ms = round(now_ms() - t0, 2)
    rss_after = server_rss_mb()
    return {
        "create_params": create_params,
        "search_params": search_params,
        "create_ms": create_ms,
        "insert_ms": insert_ms,
        "flush_ms": flush_ms,
        "load_ms": load_ms,
        "build_total_ms": round(create_ms + insert_ms + flush_ms + load_ms, 2),
        "server_rss_before_mb": rss_before,
        "server_rss_after_mb": rss_after,
        "rss_delta_mb": round(rss_after - rss_before, 2) if (rss_before and rss_after) else None,
    }


def search_50(client, name: str, queries: list[list[float]], search_params: dict) -> tuple[list[list[int]], list[float]]:
    id_lists: list[list[int]] = []
    latencies: list[float] = []
    for q in queries:
        t0 = now_ms()
        res = client.search(name, data=[q], limit=10, search_params=search_params or None,
                            output_fields=[])
        latencies.append(round(now_ms() - t0, 2))
        id_lists.append([h["id"] for h in res[0]])
    return id_lists, latencies


def _load_gt_100k(client, vectors: list[list[float]], queries: list[list[float]]) -> list[list[int]]:
    name = "demo_05_sweep_gt"
    try:
        run_one(client, name, vectors, "FLAT")
        ids, _ = search_50(client, name, queries, {})
        return ids
    finally:
        try:
            if client.has_collection(name):
                client.drop_collection(name)
        except Exception:
            pass


def main() -> int:
    report: dict = {
        "dim": DIM, "seed": SEED, "sizes": list(SIZES), "queries": QUERIES,
        "metric": "L2", "status": "done", "results": {},
    }
    logs: list[str] = []

    def log(line: str) -> None:
        logs.append(line)
        print(line, flush=True)

    client = get_client()
    try:
        report["server_version"] = client.get_server_version()
        all_vectors = make_vectors(max(SIZES), dim=DIM, seed=SEED)
        query_vectors = make_vectors(QUERIES, dim=DIM, seed=SEED + 999)
        log(f"[setup] server={report['server_version']} vectors={len(all_vectors)} queries={QUERIES}")

        for size in SIZES:
            vectors = all_vectors[:size]
            coll = f"demo_05_s{size // 1000}k"
            gt_ids: list[list[int]] = []
            size_result: dict = {}
            for kind in ("FLAT", "IVF_FLAT", "HNSW", "AUTOINDEX"):
                name = f"{coll}_{kind.lower()}"
                try:
                    info = run_one(client, name, vectors, kind)
                    ids, lats = search_50(client, name, query_vectors, info["search_params"])
                    if kind == "FLAT":
                        gt_ids = ids
                        recalls = [1.0] * QUERIES
                    else:
                        recalls = [len(set(gt_ids[i]) & set(ids[i])) / 10.0 for i in range(QUERIES)]
                    info.update({
                        "recall@10_mean": round(statistics.mean(recalls), 4),
                        "recall@10_min": round(min(recalls), 4),
                        "latency_p50_ms": round(statistics.median(lats), 2),
                        "latency_p99_ms": round(sorted(lats)[int(0.99 * (len(lats) - 1))], 2),
                        "latency_max_ms": round(max(lats), 2),
                    })
                    size_result[kind] = info
                    log(f"[{size}/{kind}] build={info['build_total_ms']}ms "
                        f"p50={info['latency_p50_ms']}ms p99={info['latency_p99_ms']}ms "
                        f"recall@10={info['recall@10_mean']} rss_delta={info['rss_delta_mb']}MB")
                except Exception as exc:
                    size_result[kind] = {"status": "error", "error": f"{type(exc).__name__}: {exc}"}
                    log(f"[{size}/{kind}] ERROR {type(exc).__name__}: {str(exc)[:200]}")
                finally:
                    try:
                        if client.has_collection(name):
                            client.drop_collection(name)
                    except Exception:
                        pass
            report["results"][str(size)] = size_result

        lines = [
            "# 05 向量索引 benchmark 汇总（固定种子 20261223，128 维，L2，50 条查询）",
            "",
            "recall@10 以同规模 FLAT 精确 Top10 为真值；延迟为单条查询 50 次采样的 P50/P99；",
            "RSS 为 standalone 进程 `process_resident_memory_bytes` 采样差（非索引独占内存）。",
            "",
            "| 规模 | 索引 | 参数 | 构建总耗时 ms | P50 ms | P99 ms | recall@10 | RSS 增量 MB |",
            "| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: |",
        ]
        for size in SIZES:
            for kind in ("FLAT", "IVF_FLAT", "HNSW", "AUTOINDEX"):
                r = report["results"][str(size)].get(kind, {})
                if "error" in r:
                    lines.append(f"| {size} | {kind} | - | ERROR | - | - | - | - |")
                    continue
                p = json.dumps(r["create_params"].get("params", {}), ensure_ascii=False)
                lines.append(f"| {size} | {kind} | {p or '默认'} | {r['build_total_ms']} | "
                             f"{r['latency_p50_ms']} | {r['latency_p99_ms']} | "
                             f"{r['recall@10_mean']} | {r['rss_delta_mb']} |")
        write_text(EVIDENCE / "benchmark-table.md", "\n".join(lines))

        # Parameter sweep on the 100k dataset (one index build per kind,
        # multiple search_params evaluated against the same exact ground truth).
        gt_100k = _load_gt_100k(client, all_vectors, query_vectors)
        sweep: dict = {}
        for kind, param_list in (
            ("IVF_FLAT", [{"nprobe": n} for n in (4, 16, 64, 256)]),
            ("HNSW", [{"ef": ef} for ef in (16, 64, 256)]),
        ):
            name = f"demo_05_sweep_{kind.lower()}"
            base, _ = index_spec(kind, 100000)
            try:
                run_one(client, name, all_vectors, kind)
                sweep[kind] = {}
                for sp in param_list:
                    ids, lats = search_50(client, name, query_vectors, sp)
                    recalls = [len(set(gt_100k[i]) & set(ids[i])) / 10.0 for i in range(QUERIES)]
                    sweep[kind][json.dumps(sp, sort_keys=True)] = {
                        "recall@10_mean": round(statistics.mean(recalls), 4),
                        "latency_p50_ms": round(statistics.median(lats), 2),
                        "latency_p99_ms": round(sorted(lats)[int(0.99 * (len(lats) - 1))], 2),
                    }
                    log(f"[sweep {kind} {sp}] recall={sweep[kind][json.dumps(sp, sort_keys=True)]['recall@10_mean']} "
                        f"p50={sweep[kind][json.dumps(sp, sort_keys=True)]['latency_p50_ms']}ms")
            finally:
                try:
                    if client.has_collection(name):
                        client.drop_collection(name)
                except Exception:
                    pass
        report["sweep_100k"] = sweep
        sweep_lines = ["# 05 100k 索引参数扫描（recall@10 / P50 / P99）", ""]
        for kind, entries in sweep.items():
            sweep_lines.append(f"## {kind}")
            sweep_lines.append("")
            sweep_lines.append("| search_params | recall@10 | P50 ms | P99 ms |")
            sweep_lines.append("| --- | ---: | ---: | ---: |")
            for sp, v in entries.items():
                sweep_lines.append(f"| `{sp}` | {v['recall@10_mean']} | {v['latency_p50_ms']} | {v['latency_p99_ms']} |")
            sweep_lines.append("")
        write_text(EVIDENCE / "sweep-table.md", "\n".join(sweep_lines))
    except Exception as exc:
        report["status"] = "error"
        report["fatal"] = f"{type(exc).__name__}: {exc}"
        log(f"[fatal] {report['fatal']}")
        traceback.print_exc(file=sys.stderr)
    finally:
        if hasattr(client, "close"):
            client.close()
        write_text(EVIDENCE / "run.log", "\n".join(logs))
        write_json(EVIDENCE / "results.json", report)
        write_sha256sums(EVIDENCE)
    return 0 if report.get("status") == "done" else 1


if __name__ == "__main__":
    raise SystemExit(main())
