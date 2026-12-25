#!/usr/bin/env python3
"""S0 environment evidence collector (plan T0.6 / T0.7 / T0.9 / T0.12).

Subcommands:
  db       create independent database ``demo_blog`` (idempotent) and record
           list_databases output plus anonymised existing-collection row counts
  archive  collect healthz, /metrics excerpt, databases, existing row counts,
           pip freeze, backup index, disk/memory readings and write
           resource-budget.md under evidence/00-env/

Sensitive rules: existing business collection names and project name are never
written to evidence; only sorted row counts are recorded.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from app.config import get_settings  # noqa: E402
from app.evidence import ensure_dir, write_json, write_text, write_sha256sums  # noqa: E402

from pymilvus import MilvusClient  # noqa: E402

ENV_DIR = REPO_ROOT / "evidence" / "00-env"


def _existing_row_counts(client: MilvusClient) -> list[int]:
    """Anonymised sorted row counts for pre-existing collections only."""

    counts: list[int] = []
    for name in client.list_collections():
        if name.startswith("demo_"):
            continue
        try:
            stats = client.get_collection_stats(name)
            counts.append(int(stats.get("row_count", 0)))
        except Exception:
            try:
                rows = client.query(name, output_fields=["count(*)"])
                counts.append(int(rows[0]["count(*)"]))
            except Exception:
                counts.append(-1)
    return sorted(counts)


def cmd_db() -> int:
    settings = get_settings()
    client = MilvusClient(uri=settings.milvus_uri, db_name="")
    try:
        before = sorted(client.list_databases())
        before_counts = _existing_row_counts(client)
        created = False
        if "demo_blog" not in before:
            client.create_database("demo_blog")
            created = True
        after = sorted(client.list_databases())
        after_counts = _existing_row_counts(client)
        db_client = MilvusClient(uri=settings.milvus_uri, db_name="demo_blog")
        try:
            demo_collections = sorted(db_client.list_collections())
        finally:
            if hasattr(db_client, "close"):
                db_client.close()
        payload = {
            "server_version": client.get_server_version(),
            "databases_before": before,
            "created_demo_blog": created,
            "databases_after": after,
            "existing_collections_row_counts_before_sorted": before_counts,
            "existing_collections_row_counts_after_sorted": after_counts,
            "demo_blog_collections": demo_collections,
        }
        write_json(ENV_DIR / "databases.json", payload)
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    finally:
        if hasattr(client, "close"):
            client.close()


def _run(cmd: list[str]) -> str:
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout


def _http_get(url: str, max_bytes: int = 200_000) -> str:
    with urllib.request.urlopen(url, timeout=10) as resp:
        raw = resp.read(max_bytes)
    return raw.decode("utf-8", errors="replace")


def cmd_archive() -> int:
    settings = get_settings()
    ensure_dir(ENV_DIR)
    # gRPC/SDK listens on 19530; health and metrics are served on 9091.
    base = os.getenv("MILVUS_HEALTH_URI", "http://127.0.0.1:9091").rstrip("/")

    healthz = _http_get(f"{base}/healthz").strip()
    write_text(ENV_DIR / "healthz.txt", healthz)

    metrics_text = _http_get(f"{base}/metrics", max_bytes=400_000)
    metric_lines = [
        line for line in metrics_text.splitlines() if line and not line.startswith("#")
    ][:25]
    write_text(ENV_DIR / "metrics-excerpt.txt", "\n".join(metric_lines))

    client = MilvusClient(uri=settings.milvus_uri, db_name=settings.milvus_db)
    default_client = MilvusClient(uri=settings.milvus_uri, db_name="")
    try:
        db_info = {
            "server_version": client.get_server_version(),
            "database": settings.milvus_db,
            "databases": sorted(client.list_databases()),
            "demo_blog_collections": sorted(client.list_collections()),
            "existing_collections_row_counts_sorted": _existing_row_counts(default_client),
        }
    finally:
        if hasattr(client, "close"):
            client.close()
        if hasattr(default_client, "close"):
            default_client.close()
    write_json(ENV_DIR / "env.json", db_info)

    freeze = _run([sys.executable, "-m", "pip", "freeze"])
    write_text(ENV_DIR / "milvus-freeze.txt", freeze)

    backup_root = Path("/opt/db/backups")
    lines: list[str] = []
    if backup_root.exists():
        for entry in sorted(backup_root.iterdir()):
            if not entry.is_dir():
                continue
            lines.append(f"[{entry.name}]")
            for f in sorted(entry.iterdir()):
                if f.is_file():
                    if f.name == "volumes.tar.gz":
                        h = hashlib.sha256()
                        with open(f, "rb") as fh:
                            for chunk in iter(lambda: fh.read(1 << 20), b""):
                                h.update(chunk)
                        digest = h.hexdigest()
                    else:
                        digest = hashlib.sha256(f.read_bytes()).hexdigest()
                    lines.append(f"{f.name}  {f.stat().st_size}B  sha256={digest}")
    write_text(ENV_DIR / "backup-index.txt", "\n".join(lines) or "(no backup dir found)")

    df_out = _run(["df", "-h", "/", "/opt"])
    mem_out = _run(["free", "-g"])
    images_out = _run(
        [
            "docker",
            "images",
            "--format",
            "{{.Repository}}:{{.Tag}} {{.Size}}",
        ]
    )
    images_milvus = "\n".join(
        sorted(l for l in images_out.splitlines() if "milvus" in l.lower())
    )
    budget = f"""# Resource budget and cleanup policy (T0.12)

Observed on the remote host (2026-12-23):

```text
$ df -h / /opt
{df_out.strip()}

$ free -g
{mem_out.strip()}

$ docker images | grep -i milvus
{images_milvus}
```

## Budget

| Item | Estimate | Cap / floor | Cleanup |
| --- | --- | --- | --- |
| Existing disk free | ~20G | disk reserve floor >= 5G after any install | — |
| Probe instances | volumes <= 2G each, one at a time | `mem_limit 4g` / 2 CPU; `down` keeps volumes, `clean` removes | pull evidence first, then `CONFIRM_CLEAN=1` `probe_instance.sh clean <tag>` |
| Milvus images | v3.0.4 1.39G + v3.0.7 1.42G already local | not counted twice | keep v3.0.4 for 01 H1; delete extras with `docker rmi` |
| 2.6 image (T1.6 / article 20) | pull + extract ~ +2G | keep only one 2.6 tag | `docker rmi` after the upgrade drill |
| `milvus-embed` env (torch) | ~3-5G | floor: >= 5G disk left after install; clean probe volumes first if below | keep for articles 05/06/L3 |
| Article 05 benchmark | 100k x 128 float32 raw ~51MB, index < 1G | peak memory <= 4G; never concurrent with a probe instance | drop `demo_*` collections after run |

After each cleanup record `df -h /` / `free -g`; if a floor is breached, pause the next probe and record the readings here.
"""
    write_text(ENV_DIR / "resource-budget.md", budget)
    write_sha256sums(ENV_DIR)
    print(
        json.dumps(
            {
                "healthz": healthz,
                "server_version": db_info["server_version"],
                "databases": db_info["databases"],
                "demo_blog_collections": db_info["demo_blog_collections"],
                "existing_row_counts": db_info["existing_collections_row_counts_sorted"],
                "metric_lines": len(metric_lines),
                "evidence_dir": str(ENV_DIR),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["db", "archive"])
    args = parser.parse_args()
    return cmd_db() if args.action == "db" else cmd_archive()


if __name__ == "__main__":
    raise SystemExit(main())
