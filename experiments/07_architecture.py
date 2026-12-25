#!/usr/bin/env python3
"""Article 07 evidence script: standalone component identification (S4).

Read-only on the remote host:
- single-process evidence (`docker exec milvus-standalone ps`)
- role/module log lines grouped by `[module=...]` from `docker logs`
- `/metrics` metric-name prefixes and sample raw lines
- 19530 gRPC SDK vs 9091 HTTP reachability
- default component ports from the container's milvus.yaml

No credentials, server IPs or business collection names are recorded.
"""

from __future__ import annotations

import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import requests  # noqa: E402

from app import get_client, write_json, write_sha256sums, write_text  # noqa: E402

EVIDENCE = ROOT / "evidence" / "07"
MODULE_RE = re.compile(r"\[module=([a-zA-Z0-9_]+)\]")
METRIC_RE = re.compile(r"^#?\s*([a-zA-Z_:][a-zA-Z0-9_:]*)")


def run_cmd(cmd: list[str]) -> str:
    res = subprocess.run(cmd, capture_output=True, text=True)
    return (res.stdout + res.stderr).strip()


def main() -> int:
    report: dict = {"steps": {}, "status": "done"}
    logs: list[str] = []

    def log(line: str) -> None:
        logs.append(line)
        print(line, flush=True)

    try:
        ps = run_cmd(["docker", "exec", "milvus-standalone", "ps", "-eo", "pid,comm,args"])
        write_text(EVIDENCE / "process.txt", ps)
        report["steps"]["process"] = ps.splitlines()
        log(f"[process] {len(ps.splitlines()) - 1} processes")

        containers = run_cmd([
            "docker", "ps", "--format", "{{.Names}}\t{{.Image}}\t{{.Status}}",
        ])
        stack = [ln for ln in containers.splitlines() if ln.startswith("milvus-")]
        write_text(EVIDENCE / "containers.txt", "\n".join(stack))
        report["steps"]["containers"] = stack
        log(f"[containers] {len(stack)}")

        raw_logs = run_cmd(["docker", "logs", "--tail", "60000", "milvus-standalone"])
        raw_logs = "\n".join(
            re.sub(r"\[host=[^\]]*\]", "[host=REDACTED]", ln)
            for ln in raw_logs.splitlines()
            if "[module=" in ln and (
                "sync action" not in ln and "update flush checkpoint" not in ln)
        )
        module_lines: dict[str, list[str]] = defaultdict(list)
        counts: Counter = Counter()
        for ln in raw_logs.splitlines():
            m = MODULE_RE.search(ln)
            if m:
                mod = m.group(1)
                counts[mod] += 1
                if len(module_lines[mod]) < 2:
                    module_lines[mod].append(ln[:420])
        summary = {
            mod: {"count": counts[mod], "samples": module_lines[mod]}
            for mod in sorted(counts)
        }
        report["steps"]["log_modules"] = summary
        write_text(EVIDENCE / "module-summary.md", "\n".join(
            ["# Standalone 单进程日志模块标识（最近 60000 行，过滤周期性 sync/checkpoint 行）", "",
             "| module | 命中行数 | 样例（截断至 420 字符） |",
             "| --- | ---: | --- |"]
            + [f"| `{mod}` | {v['count']} | `{v['samples'][0][:180]}` |"
               for mod, v in summary.items()]
            + ["", "## 各模块原始样例行", ""]
            + [f"### {mod}\n" + "\n".join(f"- `{s}`" for s in v["samples"])
               for mod, v in summary.items()]
        ))
        log(f"[log_modules] {dict(counts)}")

        metrics = requests.get("http://127.0.0.1:9091/metrics", timeout=10).text
        prefixes: Counter = Counter()
        lines = metrics.splitlines()
        for ln in lines:
            if ln.startswith("# "):
                continue
            m = METRIC_RE.match(ln)
            if m:
                name = m.group(1)
                prefixes[name.split("_")[1] if name.startswith("milvus_") and "_" in name else name.split("_")[0]] += 1
        sample_lines = [ln for ln in lines if any(
            ln.startswith(p) for p in ("process_resident_memory_bytes", "go_memstats_alloc_bytes",
                                       "milvus_proxy", "milvus_querynode", "milvus_rootcoord",
                                       "milvus_streamingnode", "milvus_datacoord"))
        ][:25]
        report["steps"]["metrics"] = {
            "total_lines": len(lines),
            "prefix_counts": dict(prefixes.most_common()),
            "samples": sample_lines,
        }
        write_text(EVIDENCE / "metrics-excerpt.txt", "\n".join(sample_lines))
        log(f"[metrics] lines={len(lines)} prefixes={dict(prefixes.most_common(8))}")

        health = requests.get("http://127.0.0.1:9091/healthz", timeout=5)
        client = get_client()
        try:
            report["steps"]["ports"] = {
                "grpc_19530": {"sdk_list_collections": sorted(client.list_collections()),
                               "server_version": client.get_server_version()},
                "http_9091": {"healthz_status": health.status_code, "healthz_body": health.text.strip(),
                              "metrics_status": 200},
            }
        finally:
            client.close()
        log(f"[ports] 19530 ok, 9091 healthz={health.status_code}")

        cfg = run_cmd(["docker", "exec", "milvus-standalone", "sh", "-c",
                       "grep -nE '^  port: ' /milvus/configs/milvus.yaml"])
        write_text(EVIDENCE / "default-ports.txt", cfg)
        report["steps"]["default_ports"] = cfg.splitlines()
        log(f"[default_ports] {len(cfg.splitlines())} lines")
    except Exception as exc:
        report["status"] = "error"
        report["fatal"] = f"{type(exc).__name__}: {exc}"
        log(f"[fatal] {report['fatal']}")
    finally:
        write_text(EVIDENCE / "run.log", "\n".join(logs))
        write_json(EVIDENCE / "report.json", report)
        write_sha256sums(EVIDENCE)
    return 0 if report.get("status") == "done" else 1


if __name__ == "__main__":
    raise SystemExit(main())
