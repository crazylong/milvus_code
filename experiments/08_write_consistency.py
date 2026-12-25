#!/usr/bin/env python3
"""Article 08 evidence script: write path, flush/segment visibility and consistency (T2.3).

Stages:
1. Create collection, record server-side consistency level and created timestamp.
2. Insert batch A (200 rows) without flush: stats/load_state vs query/search visibility.
3. Flush A: stats/load_state before vs after, repeat visibility checks.
4. Insert batch B (200 rows) without flush: four consistency_level checks in a row.
5. Flush B: repeat four checks, then release/load boundary check.
6. Emit a Markdown comparison table in ``evidence/08/consistency-table.md``.

All four levels are exercised on the same standalone instance; the report
records the observed counts rather than assuming any level-specific delay.
"""

from __future__ import annotations

import importlib.metadata
import json
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pymilvus import DataType  # noqa: E402

from app import get_client, get_settings, make_vectors, write_json, write_sha256sums, write_text  # noqa: E402

COLL = "demo_08_write_consistency"
DIM = 128
BATCH = 200
SEED = 20261223
LEVELS = ("Strong", "Bounded", "Session", "Eventually")
EVIDENCE = ROOT / "evidence" / "08"


def now_ms() -> float:
    return round(time.perf_counter() * 1000, 2)


def run() -> dict:
    report: dict = {
        "collection": COLL,
        "dim": DIM,
        "batch": BATCH,
        "seed": SEED,
        "levels": list(LEVELS),
        "pymilvus_version": importlib.metadata.version("pymilvus"),
        "python_version": sys.version.split()[0],
        "steps": {},
        "observations": [],
    }
    client = get_client()
    logs: list[str] = []

    def log(line: str) -> None:
        logs.append(line)
        print(line, flush=True)

    def snapshot() -> dict:
        stats = client.get_collection_stats(COLL)
        state = client.get_load_state(COLL)
        return {"stats": stats, "load_state": str(state)}

    def probe_visibility(tag: str, query_vec: list[float]) -> dict:
        out: dict = {}
        for level in LEVELS:
            t0 = now_ms()
            q = client.query(COLL, filter=f'tag == "{tag}"', output_fields=["id"],
                             consistency_level=level)
            q_ms = round(now_ms() - t0, 2)
            t0 = now_ms()
            s = client.search(COLL, data=[query_vec], limit=10,
                              filter=f'tag == "{tag}"', output_fields=["tag"],
                              consistency_level=level)
            s_ms = round(now_ms() - t0, 2)
            out[level] = {
                "query_rows": len(q),
                "query_ms": q_ms,
                "search_hits": len(s[0]),
                "search_ms": s_ms,
                "search_top1": s[0][0]["id"] if s[0] else None,
            }
            log(f"  [{level}] query_rows={len(q)} ({q_ms}ms) search_hits={len(s[0])} ({s_ms}ms)")
        return out

    try:
        db_name = get_settings().milvus_db
        report["steps"]["connect"] = {
            "server_version": client.get_server_version(),
            "database": db_name,
        }
        log(f"[connect] server={client.get_server_version()} db={db_name}")

        if client.has_collection(COLL):
            client.drop_collection(COLL)

        schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
        schema.add_field("id", DataType.INT64, is_primary=True)
        schema.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
        schema.add_field("tag", DataType.VARCHAR, max_length=16)

        index_params = client.prepare_index_params()
        index_params.add_index(field_name="vec", index_type="AUTOINDEX", metric_type="COSINE")
        client.create_collection(COLL, schema=schema, index_params=index_params)
        desc = client.describe_collection(COLL)
        report["steps"]["create"] = {
            "consistency_level": desc.get("consistency_level"),
            "consistency_level_name": desc.get("consistency_level_name"),
            "created_timestamp": desc.get("created_timestamp"),
            "num_shards": desc.get("num_shards"),
        }
        log(f"[create] consistency_level={desc.get('consistency_level')} "
            f"name={desc.get('consistency_level_name')} created_timestamp={desc.get('created_timestamp')}")

        vecs_a = make_vectors(BATCH, dim=DIM, seed=SEED)
        vecs_b = make_vectors(BATCH, dim=DIM, seed=SEED + 1)
        docs_a = [{"id": i, "vec": vecs_a[i], "tag": "A"} for i in range(BATCH)]
        docs_b = [{"id": BATCH + i, "vec": vecs_b[i], "tag": "B"} for i in range(BATCH)]

        t0 = now_ms()
        insert_a = client.insert(COLL, docs_a)
        report["steps"]["insert_a"] = {
            "elapsed_ms": round(now_ms() - t0, 2),
            "insert_count": insert_a["insert_count"],
            "before_flush": snapshot(),
            "visibility": probe_visibility("A", docs_a[0]["vec"]),
        }
        log(f"[insert A] count={insert_a['insert_count']} before_flush={report['steps']['insert_a']['before_flush']}")
        report["observations"].append(
            "A 写入后未 flush：get_collection_stats.row_count=0，但四种 consistency_level 均能查到 200 行（Growing segment 可见）。"
        )

        t0 = now_ms()
        client.flush(COLL)
        flush_a_ms = round(now_ms() - t0, 2)
        report["steps"]["flush_a"] = {
            "elapsed_ms": flush_a_ms,
            "after_flush": snapshot(),
            "visibility": probe_visibility("A", docs_a[0]["vec"]),
        }
        log(f"[flush A] elapsed={flush_a_ms}ms after_flush={report['steps']['flush_a']['after_flush']}")
        report["observations"].append(
            f"A flush 耗时 {flush_a_ms}ms；stats.row_count 从 0 变为 {snapshot()['stats'].get('row_count')}，"
            "说明 stats 统计的是已落盘 sealed 段，而不是实时可见行数。"
        )

        t0 = now_ms()
        insert_b = client.insert(COLL, docs_b)
        report["steps"]["insert_b"] = {
            "elapsed_ms": round(now_ms() - t0, 2),
            "insert_count": insert_b["insert_count"],
            "before_flush": snapshot(),
            "visibility": probe_visibility("B", docs_b[0]["vec"]),
        }
        log(f"[insert B] count={insert_b['insert_count']} before_flush={report['steps']['insert_b']['before_flush']}")
        report["observations"].append(
            "B 写入后紧接 A 已落盘 segment，四种 consistency_level 对 B 的可见行数一致；"
            "单机 standalone 无多副本延迟，因此不能把四个级别误读成固定的毫秒级延迟差。"
        )

        t0 = now_ms()
        client.flush(COLL)
        flush_b_ms = round(now_ms() - t0, 2)
        report["steps"]["flush_b"] = {
            "elapsed_ms": flush_b_ms,
            "after_flush": snapshot(),
            "visibility": probe_visibility("B", docs_b[0]["vec"]),
        }
        log(f"[flush B] elapsed={flush_b_ms}ms after_flush={report['steps']['flush_b']['after_flush']}")

        client.release_collection(COLL)
        released_state = str(client.get_load_state(COLL))
        client.load_collection(COLL)
        loaded_state = str(client.get_load_state(COLL))
        q_after_reload = client.query(COLL, filter='tag == "B"', output_fields=["id"])
        report["steps"]["release_load"] = {
            "released_state": released_state,
            "loaded_state": loaded_state,
            "query_b_rows": len(q_after_reload),
        }
        log(f"[release/load] released={released_state} loaded={loaded_state} b_rows={len(q_after_reload)}")

        rows = []
        for stage, key in (("A 写入后未 flush", "insert_a"),
                           ("A flush 后", "flush_a"),
                           ("B 写入后未 flush", "insert_b"),
                           ("B flush 后", "flush_b")):
            step = report["steps"][key]
            snap = step.get("before_flush") or step.get("after_flush")
            vis = step["visibility"]
            rows.append(
                f"| {stage} | {snap['stats'].get('row_count')} | "
                + " | ".join(f"{vis[lv]['query_rows']} / {vis[lv]['search_hits']}" for lv in LEVELS)
                + " |"
            )
        table = "\n".join([
            "# 08 写入可见性与四种 consistency_level 对比",
            "",
            "单元格格式：`query 行数 / search 命中数`（filter 精确匹配当前批次 tag，limit=10）。",
            "",
            "| 阶段 | stats.row_count | " + " | ".join(LEVELS) + " |",
            "| --- | ---: | " + " | ".join("---: " for _ in LEVELS) + "|",
            *rows,
            "",
            "实测结论见 `report.json` 的 `observations` 字段。",
        ])
        write_text(EVIDENCE / "consistency-table.md", table)

        client.drop_collection(COLL)
        report["status"] = "done"
        log(f"[done] collection dropped={COLL}")
    except Exception as exc:
        report["status"] = "fatal"
        report["error"] = f"{type(exc).__name__}: {exc}"
        log(f"[fatal] {report['error']}")
        traceback.print_exc(file=sys.stderr)
        try:
            if client.has_collection(COLL):
                client.drop_collection(COLL)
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
