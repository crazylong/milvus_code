#!/usr/bin/env python3
"""Article 02 evidence script: read-only environment and connection checks (S3).

Collects on the remote server:
- /healthz and container inventory (names, images, port mappings, mounts)
- /opt/db/docker-compose.yml structural lines (no secrets)
- /opt/db directory tree (one level)
- Python / pymilvus version and pip freeze excerpt
- list_collections() on demo_blog (names) and default db (count only, to
  avoid exposing protected pre-existing business collection names)
- Deliberate connection errors: HTTP port 9091 as gRPC URI, container-local
  localhost, and a bogus token against an auth-disabled instance
- Attu reachability check (HTTP 401 authentication required)

Never reads or prints `.env` values, credentials, server IPs or business names.
"""

from __future__ import annotations

import importlib.metadata
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import requests  # noqa: E402
from pymilvus import MilvusClient  # noqa: E402

from app import get_client, get_settings, write_json, write_sha256sums, write_text  # noqa: E402

EVIDENCE = ROOT / "evidence" / "02"
HEALTH_URL = "http://127.0.0.1:9091/healthz"
ATTU_URL = "http://127.0.0.1:3034/"


def run_cmd(cmd: list[str]) -> str:
    res = subprocess.run(cmd, capture_output=True, text=True)
    return (res.stdout + res.stderr).strip()


def main() -> int:
    report: dict = {
        "python_version": sys.version.split()[0],
        "pymilvus_version": importlib.metadata.version("pymilvus"),
        "steps": {},
        "status": "done",
    }
    logs: list[str] = []

    def log(line: str) -> None:
        logs.append(line)
        print(line, flush=True)

    try:
        settings = get_settings()
        client = get_client()
        try:
            report["steps"]["connect"] = {
                "server_version": client.get_server_version(),
                "database": settings.milvus_db,
                "demo_blog_collections": sorted(client.list_collections()),
                "default_db_collection_count": len(
                    MilvusClient(uri=settings.milvus_uri, db_name="").list_collections()
                ),
                "default_db_note": "仅记录数量，既有业务集合名按 needs §12 合规要求不输出",
            }
            log(f"[connect] server={client.get_server_version()} db={settings.milvus_db} "
                f"collections={report['steps']['connect']['demo_blog_collections']} "
                f"default_db_count={report['steps']['connect']['default_db_collection_count']}")
        finally:
            client.close()

        health = requests.get(HEALTH_URL, timeout=5)
        report["steps"]["healthz"] = {"status_code": health.status_code, "body": health.text.strip()}
        write_text(EVIDENCE / "healthz.txt", f"GET {HEALTH_URL}\nHTTP/1.1 {health.status_code} OK\n{health.text.strip()}")
        log(f"[healthz] {health.status_code} {health.text.strip()}")

        ps = run_cmd([
            "docker", "ps", "--format",
            "{{.Names}}\t{{.Image}}\t{{.Ports}}\t{{.Status}}",
        ])
        port_lines = [ln for ln in ps.splitlines() if any(
            k in ln for k in ("milvus-standalone", "milvus-etcd", "milvus-minio", "attu"))]
        write_text(EVIDENCE / "compose-ports.txt", "\n".join(port_lines))
        report["steps"]["containers"] = port_lines
        log(f"[containers] {len(port_lines)} matched")

        keywords = ("container_name", "image:", "ports:", "volumes:", "19530", "9091",
                    "2379", "9000", "9001", "3034", "/opt/db/milvus", "include:")
        lines: list[str] = []
        for compose in (Path("/opt/db/docker-compose.yml"), Path("/opt/db/milvus/docker-compose.yml")):
            if compose.exists():
                lines.append(f"# {compose}")
                lines.extend(ln for ln in compose.read_text(encoding="utf-8").splitlines()
                             if any(k in ln for k in keywords))
        write_text(EVIDENCE / "compose-facts.txt", "\n".join(lines))
        report["steps"]["compose_facts_lines"] = len(lines)

        db_tree = run_cmd(["ls", "-la", "/opt/db"])
        tree_lines = [ln for ln in db_tree.splitlines() if ".env" not in ln]
        write_text(EVIDENCE / "opt-db-tree.txt", "\n".join(tree_lines))
        report["steps"]["opt_db_entries"] = len(tree_lines) - 1

        freeze_lines = [
            ln for ln in run_cmd(["/opt/envs/milvus/bin/pip", "freeze"]).splitlines()
            if ln.split("==")[0].lower() in {
                "pymilvus", "numpy", "pandas", "pyarrow", "python-dotenv", "requests", "dashscope"}
        ]
        write_text(EVIDENCE / "pymilvus-freeze.txt", "\n".join(freeze_lines))
        report["steps"]["freeze_excerpt"] = freeze_lines
        log(f"[freeze] {freeze_lines}")

        errors: dict = {}
        try:
            MilvusClient(uri="http://127.0.0.1:9091", db_name="demo_blog").list_collections()
            errors["http_port_9091"] = {"status": "unexpected_ok"}
        except Exception as exc:
            errors["http_port_9091"] = {"error_type": type(exc).__name__, "message": str(exc)}
            log(f"[error:http_port_9091] {str(exc)[:200]}")

        container_localhost = run_cmd([
            "docker", "exec", "milvus-minio", "curl", "-sS", "-m", "3", HEALTH_URL,
        ])
        errors["container_localhost"] = {
            "command": "docker exec milvus-minio curl -sS -m 3 http://127.0.0.1:9091/healthz",
            "message": container_localhost,
        }
        log(f"[error:container_localhost] {container_localhost[:200]}")

        try:
            c = MilvusClient(uri="http://127.0.0.1:19530", db_name="demo_blog",
                             token="root:invalid-demo-token")
            try:
                cols = c.list_collections()
                errors["bogus_token_auth_off"] = {
                    "status": "accepted_because_authorizationEnabled_is_false",
                    "collections": sorted(cols),
                }
                log("[error:bogus_token_auth_off] accepted (auth disabled)")
            finally:
                c.close()
        except Exception as exc:
            errors["bogus_token_auth_off"] = {"status": "rejected", "message": str(exc)}
            log(f"[error:bogus_token_auth_off] rejected: {str(exc)[:200]}")

        report["steps"]["error_cases"] = errors

        attu = requests.get(ATTU_URL, timeout=5)
        attu_text = f"GET {ATTU_URL}\nHTTP/1.1 {attu.status_code}\ncontent-type: {attu.headers.get('content-type', '')}\n{attu.text.strip()}"
        write_text(EVIDENCE / "attu-check.txt", attu_text)
        write_text(EVIDENCE / "attu-check.md", "\n".join([
            "# Attu v3.0.0 可达性与截图前置实测（2026-12-23）",
            "",
            attu_text,
            "",
            "结论：Attu 服务在宿主 3034 端口可达，但返回 401 Authentication required。",
            "本系列遵守 needs §12 不记录/不泄露任何凭据，因此未抓取 Attu 控制台截图；",
            "02 篇架构图采用自绘 SVG（`blogs/assets/02-compose-architecture.svg`），",
            "Attu 新特性界面实测状态保留在 needs §11 #13，截图前需人工登录并脱敏。",
        ]))
        report["steps"]["attu"] = {
            "status_code": attu.status_code,
            "body": attu.text.strip(),
            "screenshot": "not_captured_auth_required",
        }
        log(f"[attu] {attu.status_code} {attu.text.strip()[:120]}")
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
