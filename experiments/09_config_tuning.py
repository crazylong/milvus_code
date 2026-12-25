#!/usr/bin/env python3
"""Article 09 evidence script: default config inventory + user.yaml override (S4).

Modes:
  --mode main                  read-only excerpt of main instance milvus.yaml
  --mode probe --stage before  probe-cfg with empty user.yaml (default)
  --mode probe --stage after   probe-cfg after user.yaml override + restart
  --mode merge                 combine before/after into report.json + table + SHA256SUMS

Only reads config keys and container env *names*; never records secrets or IPs.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import requests  # noqa: E402
from pymilvus import DataType  # noqa: E402

from app import get_client, write_json, write_sha256sums, write_text  # noqa: E402

EVIDENCE = ROOT / "evidence" / "09"
PROBE_DIR = Path("/opt/tmp/milvus-probe/cfg")
PROBE_GRPC = "http://127.0.0.1:29530"
PROBE_HEALTH = "http://127.0.0.1:29091"
TEXT_COLL = "demo_09_text_switch"
NORMAL_COLL = "demo_09_normal"


def run_cmd(cmd: list[str]) -> str:
    res = subprocess.run(cmd, capture_output=True, text=True)
    return (res.stdout + res.stderr).strip()


def rss_bytes(health_url: str) -> dict:
    """Sample memory from /metrics, preferring process RSS, falling back to Go heap alloc."""
    txt = requests.get(health_url.rstrip("/") + "/metrics", timeout=10).text
    for key in ("process_resident_memory_bytes", "go_memstats_alloc_bytes"):
        for ln in txt.splitlines():
            if ln.startswith(key + " "):
                return {"metric": key, "value": int(float(ln.split()[1]))}
    return {"metric": None, "value": None}


def read_default_config() -> dict:
    raw = run_cmd(["docker", "exec", "milvus-standalone", "cat", "/milvus/configs/milvus.yaml"])
    lines = raw.splitlines()
    sections = {
        "etcd": ("etcd:", 0),
        "minio": ("minio:", 0),
        "mq": ("pulsar:", 0),
        "proxy": ("proxy:", 0),
        "rootCoord": ("rootCoord:", 0),
        "queryCoord": ("queryCoord:", 0),
        "queryNode": ("queryNode:", 0),
        "dataCoord": ("dataCoord:", 0),
        "dataNode": ("dataNode:", 0),
        "streamingNode": ("streamingNode:", 0),
        "quotaAndLimits": ("quotaAndLimits:", 0),
        "log": ("log:", 0),
        "common.storage": ("storage:", 0),
    }
    keys = ("address", "port", "timeTickInterval", "useLoonFFI", "enabled", "Enabled",
            "max", "min", "interval", "retentionDuration", "level", "rootPath", "bucketName",
            "channel", "replicaNumber", "cache", "memory", "disk")
    out: dict[str, list[str]] = {}
    for name, (marker, _) in sections.items():
        hits: list[str] = []
        for i, ln in enumerate(lines):
            if ln.startswith(marker):
                for j, nxt in enumerate(lines[i + 1:i + 120], start=i + 2):
                    if nxt and not nxt.startswith(" ") and not nxt.startswith("#"):
                        break
                    if nxt.strip() and not nxt.strip().startswith("#") and any(
                        k in nxt for k in keys
                    ) and "password" not in nxt.lower() and "token" not in nxt.lower():
                        hits.append(f"{j}: {nxt.strip()[:140]}")
                    if len(hits) >= 10:
                        break
                break
        out[name] = hits
    return {"total_lines": len(lines), "sections": out}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", required=True, choices=("main", "probe", "merge"))
    ap.add_argument("--stage", choices=("before", "after"))
    args = ap.parse_args()
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    report: dict = {"mode": args.mode, "status": "done"}
    logs: list[str] = []

    def log(line: str) -> None:
        logs.append(line)
        print(line, flush=True)

    try:
        if args.mode == "main":
            cfg = read_default_config()
            report["config"] = cfg
            env_names = sorted(run_cmd([
                "docker", "exec", "milvus-standalone", "sh", "-c", "env | cut -d= -f1"
            ]).splitlines())
            report["env_names"] = [n for n in env_names if any(
                k in n.upper() for k in ("ETCD", "MINIO", "MILVUS", "LOG", "PULSAR"))]
            lines = ["# 主实例 milvus.yaml 默认配置摘录（只读，2026-12-24）", "",
                     f"总行数：{cfg['total_lines']}", ""]
            for name, hits in cfg["sections"].items():
                lines.append(f"## {name}")
                if hits:
                    lines.extend(f"- `{h}`" for h in hits)
                else:
                    lines.append("- （无匹配项）")
                lines.append("")
            lines.append("## 容器环境变量名（仅键名，不含值）")
            lines.extend(f"- `{n}`" for n in report["env_names"])
            write_text(EVIDENCE / "default-config.txt", "\n".join(lines))
            log(f"[main] total_lines={cfg['total_lines']} sections={len(cfg['sections'])}")
        elif args.mode == "probe":
            stage = args.stage
            assert stage in ("before", "after")
            user_yaml = (PROBE_DIR / "user.yaml").read_text(encoding="utf-8").strip()
            health = requests.get(PROBE_HEALTH + "/healthz", timeout=5).text.strip()
            rss = rss_bytes(PROBE_HEALTH)
            client = get_client(PROBE_GRPC, db_name="")
            steps: dict = {"user_yaml": user_yaml, "healthz": health, "rss": rss}
            try:
                if client.has_collection(TEXT_COLL):
                    client.drop_collection(TEXT_COLL)
                s = client.create_schema(auto_id=False, enable_dynamic_field=False)
                s.add_field("id", DataType.INT64, is_primary=True)
                s.add_field("vec", DataType.FLOAT_VECTOR, dim=8)
                s.add_field("body", DataType.TEXT)
                i = client.prepare_index_params()
                i.add_index(field_name="vec", index_type="AUTOINDEX", metric_type="COSINE")
                try:
                    client.create_collection(TEXT_COLL, schema=s, index_params=i)
                    client.insert(TEXT_COLL, [{"id": 1, "vec": [0.1] * 8, "body": "hello storage v3"}])
                    client.flush(TEXT_COLL)
                    client.load_collection(TEXT_COLL)
                    q = client.query(TEXT_COLL, filter="id == 1", output_fields=["body"])
                    steps["text_collection"] = {"status": "ok", "readback": q}
                    log(f"[{stage}:text] ok {q}")
                except Exception as exc:
                    steps["text_collection"] = {"status": "error", "error": f"{type(exc).__name__}: {exc}"}
                    log(f"[{stage}:text] ERR {str(exc)[:220]}")
                finally:
                    if client.has_collection(TEXT_COLL):
                        client.drop_collection(TEXT_COLL)

                if client.has_collection(NORMAL_COLL):
                    client.drop_collection(NORMAL_COLL)
                s2 = client.create_schema(auto_id=False, enable_dynamic_field=False)
                s2.add_field("id", DataType.INT64, is_primary=True)
                s2.add_field("vec", DataType.FLOAT_VECTOR, dim=8)
                i2 = client.prepare_index_params()
                i2.add_index(field_name="vec", index_type="AUTOINDEX", metric_type="COSINE")
                client.create_collection(NORMAL_COLL, schema=s2, index_params=i2)
                client.insert(NORMAL_COLL, [{"id": 1, "vec": [0.1] * 8}])
                client.flush(NORMAL_COLL)
                client.load_collection(NORMAL_COLL)
                r = client.search(NORMAL_COLL, data=[[0.1] * 8], limit=1)
                steps["normal_collection"] = {"status": "ok", "top1_id": r[0][0]["id"]}
                client.drop_collection(NORMAL_COLL)
                log(f"[{stage}:normal] ok top1={r[0][0]['id']}")
            finally:
                client.close()
            report["steps"] = steps
            write_json(EVIDENCE / f"probe-{stage}.json", report)
            log(f"[{stage}] rss={rss}")
        else:
            before = json.loads((EVIDENCE / "probe-before.json").read_text(encoding="utf-8"))
            after = json.loads((EVIDENCE / "probe-after.json").read_text(encoding="utf-8"))
            main = json.loads((EVIDENCE / "main-config.json").read_text(encoding="utf-8"))
            report = {
                "status": "done",
                "mode": "merge",
                "main_config_total_lines": main["config"]["total_lines"],
                "main_env_names": main["env_names"],
                "before": before["steps"],
                "after": after["steps"],
            }
            b, a = before["steps"], after["steps"]
            lines = ["# user.yaml 覆盖前后对比（临时实例 probe-cfg）", "",
                     "| 项目 | 覆盖前（空 user.yaml） | 覆盖后（useLoonFFI: true + 重启） |",
                     "| --- | --- | --- |",
                     f"| user.yaml | `{b['user_yaml'] or '(空)'}` | `{a['user_yaml'].replace(chr(10), ' / ')}` |",
                     f"| /healthz | `{b['healthz']}` | `{a['healthz']}` |",
                     f"| TEXT 集合建表/写入/回读 | `{b['text_collection'].get('status')}`: {str(b['text_collection'].get('error', ''))[:160]} | "
                     f"`{a['text_collection'].get('status')}`: {a['text_collection'].get('readback', '')} |",
                     f"| 普通集合检索 | `{b['normal_collection']}` | `{a['normal_collection']}` |",
                     f"| probe 内存采样 | `{b['rss']}` | `{a['rss']}` |",
                     "", "说明：内存采样取自同一临时实例 `/metrics` 的"
                     " `process_resident_memory_bytes` 瞬时值，仅用于观察配置变更是否带来"
                     "数量级变化，不作为严格性能对比。"]
            write_text(EVIDENCE / "override-comparison.md", "\n".join(lines))
            write_json(EVIDENCE / "report.json", report)
            log("[merge] ok")
    except Exception as exc:
        report["status"] = "error"
        report["fatal"] = f"{type(exc).__name__}: {exc}"
        log(f"[fatal] {report['fatal']}")
    finally:
        if args.mode == "main":
            write_json(EVIDENCE / "main-config.json", report)
        write_text(EVIDENCE / f"run-{args.mode}{'-' + args.stage if args.stage else ''}.log", "\n".join(logs))
        if args.mode == "merge":
            write_sha256sums(EVIDENCE)
    return 0 if report.get("status") == "done" else 1


if __name__ == "__main__":
    raise SystemExit(main())
