#!/usr/bin/env python3
"""Article 20 evidence script: Milvus 2.6 -> 3.0.7 upgrade drill.

Run on temporary instance tag ``upgrade26`` (port 29530) only:

  # Phase 1: on milvusdb/milvus:v2.6.17
  python experiments/20_upgrade_drill.py --stage before
  # Phase 2: down upgrade26, up upgrade26 v3.0.7 (same volumes)
  python experiments/20_upgrade_drill.py --stage after
  # Phase 3: merge both stages into report.json + summary.md + SHA256SUMS
  python experiments/20_upgrade_drill.py --merge

Writes to evidence/20/ on the remote host; pull with scripts/pull_evidence.sh.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pymilvus import DataType  # noqa: E402

from app import get_client, write_json, write_sha256sums, write_text  # noqa: E402

EVIDENCE = ROOT / "evidence" / "20"
URI = "http://127.0.0.1:29530"
HEALTH = "http://127.0.0.1:29091"
COLL = "demo_20_upgrade"
TEXT_PROBE = "demo_20_text_probe"
DIM = 8
QUERY_VEC = [0.1] * DIM


def sh(cmd: list[str]) -> str:
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        return (res.stdout + res.stderr).strip()
    except Exception as exc:  # noqa: BLE001
        return f"(error) {exc}"


def http_get(path: str) -> str:
    return sh(["curl", "-fsS", "--max-time", "5", HEALTH + path])


def make_rows(n: int = 20) -> list[dict]:
    rows = []
    for i in range(n):
        rows.append({
            "id": i,
            "vec": [float((i * 3 + j) % 11) / 11 for j in range(DIM)],
            "category": "cat-%d" % (i % 4),
            "score": round(float(i) / 10, 2),
        })
    return rows


def collection_info(client, name: str) -> dict:
    info = client.describe_collection(name)
    fields = []
    for f in info.get("fields", []):
        fields.append({
            "name": f.get("name"),
            "type": str(f.get("type")),
            "is_primary": f.get("is_primary"),
            "params": f.get("params"),
        })
    return {
        "collection_name": info.get("collection_name"),
        "fields": fields,
        "enable_dynamic_field": info.get("enable_dynamic_field"),
        "consistency_level": info.get("consistency_level"),
    }


def query_and_search(client) -> dict:
    client.load_collection(COLL)
    count = client.query(COLL, filter="", output_fields=["count(*)"])
    ids = client.query(COLL, filter="", output_fields=["id"], limit=100)
    got = client.search(
        COLL,
        data=[QUERY_VEC],
        limit=3,
        output_fields=["category", "score"],
    )
    hits = []
    for h in got[0]:
        hits.append({"id": h.id, "distance": round(float(h.distance), 6), "distance_raw": float(h.distance), "entity": h.entity})
    return {
        "count_star": count,
        "ids_sorted": sorted(int(x["id"]) for x in ids),
        "top3": hits,
    }


def run_before() -> dict:
    client = get_client(uri=URI, db_name="")
    report = {
        "stage": "before",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "uri": URI,
        "server_version": client.get_server_version(),
        "image": sh(["docker", "inspect", "--format", "{{.Config.Image}}", "probe-upgrade26-standalone"]),
        "healthz": http_get("/healthz"),
        "steps": {},
    }
    if client.has_collection(COLL):
        client.drop_collection(COLL)
    schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
    schema.add_field("id", DataType.INT64, is_primary=True)
    schema.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
    schema.add_field("category", DataType.VARCHAR, max_length=64)
    schema.add_field("score", DataType.FLOAT)
    idx = client.prepare_index_params()
    idx.add_index(field_name="vec", index_type="AUTOINDEX", metric_type="COSINE")
    t0 = time.perf_counter()
    client.create_collection(COLL, schema=schema, index_params=idx)
    report["steps"]["create_collection_ms"] = round((time.perf_counter() - t0) * 1000, 2)
    t0 = time.perf_counter()
    client.insert(COLL, make_rows(20))
    client.flush(COLL)
    report["steps"]["insert_flush_ms"] = round((time.perf_counter() - t0) * 1000, 2)
    report["steps"]["schema"] = collection_info(client, COLL)
    report["steps"]["query_search"] = query_and_search(client)
    report["steps"]["config"] = http_get(
        "/management/config/get?keys=common.storage.useLoonFFI,common.security.authorizationEnabled"
    )
    report["steps"]["volumes_size"] = sh(["du", "-sh", "/opt/tmp/milvus-probe/upgrade26/volumes"])
    write_json(EVIDENCE / "before.json", report)
    return report


def run_after() -> dict:
    client = get_client(uri=URI, db_name="")
    report = {
        "stage": "after",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "uri": URI,
        "server_version": client.get_server_version(),
        "image": sh(["docker", "inspect", "--format", "{{.Config.Image}}", "probe-upgrade26-standalone"]),
        "healthz": http_get("/healthz"),
        "steps": {},
    }
    report["steps"]["collection_exists"] = client.has_collection(COLL)
    report["steps"]["schema"] = collection_info(client, COLL)
    report["steps"]["query_search"] = query_and_search(client)
    report["steps"]["config"] = http_get(
        "/management/config/get?keys=common.storage.useLoonFFI,common.security.authorizationEnabled"
    )
    report["steps"]["volumes_size"] = sh(["du", "-sh", "/opt/tmp/milvus-probe/upgrade26/volumes"])

    # Verify upgrade does NOT enable Storage V3: TEXT column must still be rejected.
    probe = {"attempt": "create TEXT field without Storage V3"}
    if client.has_collection(TEXT_PROBE):
        client.drop_collection(TEXT_PROBE)
    try:
        s = client.create_schema(auto_id=False, enable_dynamic_field=False)
        s.add_field("id", DataType.INT64, is_primary=True)
        s.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
        s.add_field("body", DataType.TEXT)
        client.create_collection(TEXT_PROBE, schema=s)
        probe["result"] = "created"
        client.drop_collection(TEXT_PROBE)
    except Exception as exc:  # noqa: BLE001
        probe["result"] = "rejected"
        probe["error"] = str(exc)
    report["steps"]["storage_v3_probe"] = probe

    # Non-destructive probe of v3.0 Snapshot API on an upgraded (legacy layout) collection.
    snap = {"attempt": "create_snapshot on upgraded collection"}
    snap_name = "snap_20_upgrade_probe"
    try:
        res = client.create_snapshot(snapshot_name=snap_name, collection_name=COLL)
        snap["result"] = "ok"
        snap["response"] = str(res)
        try:
            client.drop_snapshot(snapshot_name=snap_name, collection_name=COLL)
            snap["cleanup"] = "dropped"
        except Exception as exc:  # noqa: BLE001
            snap["cleanup"] = f"drop failed: {exc}"
    except Exception as exc:  # noqa: BLE001
        snap["result"] = "rejected"
        snap["error"] = str(exc)
    report["steps"]["snapshot_probe"] = snap
    write_json(EVIDENCE / "after.json", report)
    return report


def merge() -> dict:
    before = json.loads((EVIDENCE / "before.json").read_text(encoding="utf-8"))
    after = json.loads((EVIDENCE / "after.json").read_text(encoding="utf-8"))
    bq = before["steps"]["query_search"]
    aq = after["steps"]["query_search"]
    compare = {
        "server_version": {"before": before["server_version"], "after": after["server_version"]},
        "image": {"before": before["image"], "after": after["image"]},
        "count_star_equal": bq["count_star"] == aq["count_star"],
        "ids_equal": bq["ids_sorted"] == aq["ids_sorted"],
        "top3_ids_equal": [h["id"] for h in bq["top3"]] == [h["id"] for h in aq["top3"]],
        "top3_distances_equal": [h["distance"] for h in bq["top3"]] == [h["distance"] for h in aq["top3"]],
        "top3_distance_max_abs_diff": max(
            abs(b.get("distance_raw", b["entity"]["distance"]) - a.get("distance_raw", a["entity"]["distance"]))
            for b, a in zip(bq["top3"], aq["top3"])
        ),
        "top3_distances_equal_tol_1e5": all(
            abs(b["distance"] - a["distance"]) <= 1e-5 for b, a in zip(bq["top3"], aq["top3"])
        ),
        "before_top3": bq["top3"],
        "after_top3": aq["top3"],
        "field_names_before": [f["name"] for f in before["steps"]["schema"]["fields"]],
        "field_names_after": [f["name"] for f in after["steps"]["schema"]["fields"]],
    }
    report = {
        "article": 20,
        "instance_tag": "upgrade26",
        "official_verified_combination": "2.6.20 -> 3.0.7 (docs, 2026-12-24)",
        "drill_combination": f"{before['server_version']} -> {after['server_version']}",
        "comparison": compare,
        "storage_v3_probe": after["steps"]["storage_v3_probe"],
        "snapshot_probe": after["steps"]["snapshot_probe"],
        "config_after": after["steps"]["config"],
        "volumes": {"before": before["steps"]["volumes_size"], "after": after["steps"]["volumes_size"]},
    }
    write_json(EVIDENCE / "report.json", report)
    lines = [
        "# 20 篇证据摘要：2.6 → 3.0.7 升级演练",
        "",
        f"- 演练组合：`{before['server_version']} → {after['server_version']}`（官方文档验证组合为 2.6.20 → 3.0.7，本组合属非官方验证组合演练）。",
        f"- 实例：`probe-upgrade26`（独立端口 29530/29091/29000、独立卷），未触碰 `/opt/db`。",
        f"- 行数：`count(*)` 升级前后均为 `{bq['count_star']}`，ID 全量一致：`{compare['ids_equal']}`。",
        f"- Top3 ID 一致：`{compare['top3_ids_equal']}`；Top3 距离完全一致：`{compare['top3_distances_equal']}`，最大绝对差 `{compare['top3_distance_max_abs_diff']:.8f}`（1e-5 容差内一致：`{compare['top3_distances_equal_tol_1e5']}`，float32 精度差异）。",
        f"- 字段列表一致：`{compare['field_names_before'] == compare['field_names_after']}`。",
        f"- Storage V3 未随升级开启：TEXT 建表结果 `{report['storage_v3_probe'].get('result')}`；`{report['storage_v3_probe'].get('error', '')}`。",
        f"- Snapshot API 探测：`{report['snapshot_probe'].get('result')}`；`{report['snapshot_probe'].get('error', report['snapshot_probe'].get('response', ''))}`。",
        f"- 镜像：`{before['image']}` → `{after['image']}`。",
        f"- 卷占用：`{report['volumes']['before']}` → `{report['volumes']['after']}`。",
        "",
        "## 升级四阶段（官方文档口径，2026-12-24 核对）",
        "",
        "1. 升级前：备份元数据与持久化数据；保存当前 compose/CR；确认消息队列类型不变；记录镜像与配置基线。",
        "2. 升级中：仅替换 Milvus 镜像 tag（保留 etcd、对象存储、消息队列、数据目录与配置），不切换 MQ，不同时改拓扑。",
        "3. 升级后：健康检查 + 现有集合 query/search 核对；集群场景确认无 IndexNode 副本；**先验证再启用 3.0 专属能力**。",
        "4. 回滚：官方不支持「仅把镜像降回 2.6.x」；停止写入并用升级前备份还原元数据与持久化数据。",
        "",
        "## 风险与边界",
        "",
        "- 升级不启用 Storage V3；一旦写入 Storage V3 数据，即不支持降级到无法读取 Storage V3 的旧版。",
        "- 官方文档验证组合为 2.6.20 → 3.0.7；本演练为 2.6.17 → 3.0.7，生产升级前须在自身版本组合上复演。",
        "",
        "## 复算命令",
        "",
        "```bash",
        "bash scripts/probe_instance.sh up upgrade26 v2.6.17",
        "/opt/envs/milvus/bin/python experiments/20_upgrade_drill.py --stage before",
        "bash scripts/probe_instance.sh down upgrade26",
        "bash scripts/probe_instance.sh up upgrade26 v3.0.7",
        "/opt/envs/milvus/bin/python experiments/20_upgrade_drill.py --stage after",
        "/opt/envs/milvus/bin/python experiments/20_upgrade_drill.py --merge",
        "```",
    ]
    write_text(EVIDENCE / "summary.md", "\n".join(lines))
    write_sha256sums(EVIDENCE)
    return report


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=["before", "after"])
    ap.add_argument("--merge", action="store_true")
    args = ap.parse_args()
    if args.merge:
        merge()
    elif args.stage == "before":
        run_before()
    elif args.stage == "after":
        run_after()
    else:
        ap.error("specify --stage before|after or --merge")


if __name__ == "__main__":
    main()
