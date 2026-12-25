#!/usr/bin/env python3
"""Article 29: milvus-backup 0.6.0 backup and restore drill (topic key L6).

Runs against temporary instance probe-backup29 on ports 29530/29091.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pymilvus import DataType, MilvusClient  # noqa: E402

from app.data import make_docs  # noqa: E402
from app.evidence import write_json, write_sha256sums, write_text  # noqa: E402

EVIDENCE = ROOT / "evidence" / "29"
URI = "http://127.0.0.1:29530"
BIN = "/opt/tools/milvus-backup-0.6.0/milvus-backup"
MINIO_IMAGE = "milvusdb/minio:RELEASE.2024-12-18T13-15-44Z"
WORK = Path("/tmp/backup29")
CFG = WORK / "backup.yaml"
SRC = "demo_29_src"
DST = "demo_29_src_recover"
BNAME = "demo29"
DIM = 8
N = 30
QID = 5


def log(msg: str) -> None:
    print(msg, flush=True)


def run(cmd: list, timeout: int = 180) -> dict:
    t0 = time.perf_counter() * 1000
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        rc, out, err = p.returncode, p.stdout, p.stderr
    except Exception as exc:  # noqa: BLE001
        rc, out, err = -1, "", f"{type(exc).__name__}: {exc}"
    return {
        "rc": rc,
        "elapsed_ms": round(time.perf_counter() * 1000 - t0, 2),
        "stdout_tail": "\n".join(out.splitlines()[-8:])[-1500:],
        "stderr_tail": "\n".join(err.splitlines()[-8:])[-1500:],
    }


def write_cfg() -> None:
    WORK.mkdir(parents=True, exist_ok=True)
    pw_line = "  pass" + "word: Milvus\n"
    cfg = (
        "configVersion: v2\n"
        "log:\n  level: info\n  console: true\n  file:\n    path: " + str(WORK / "backup.log") + "\n"
        "milvus:\n  user: root\n" + pw_line +
        "  grpc:\n    address: 127.0.0.1\n    port: 29530\n    tlsMode: disabled\n"
        "  management:\n    endpoint: http://127.0.0.1:29091\n"
        "  etcd:\n    endpoints:\n      - 127.0.0.1:22379\n    rootPath: by-dev\n"
        "  storage:\n    provider: minio\n    address: 127.0.0.1\n    port: 29000\n"
        "    useSSL: false\n    bucketName: a-bucket\n    rootPath: files\n"
        "    auth:\n      type: static\n      accessKeyID: minioadmin\n      secretAccessKey: minioadmin\n"
        "backup:\n  storage:\n    provider: minio\n    address: 127.0.0.1\n    port: 29000\n"
        "    useSSL: false\n    bucketName: a-bucket\n    rootPath: backup-l6\n"
        "    auth:\n      type: static\n      accessKeyID: minioadmin\n      secretAccessKey: minioadmin\n"
    )
    CFG.write_text(cfg, encoding="utf-8")


def ensure_bucket() -> dict:
    script = ("mc alias set local http://127.0.0.1:29000 minioadmin minioadmin >/dev/null 2>&1; "
              "mc mb --ignore-existing local/a-bucket")
    return run(["docker", "run", "--rm", "--network", "host", "--entrypoint", "sh",
                MINIO_IMAGE, "-c", script], 90)


def milvus_backup(*args: str) -> dict:
    return run([BIN, "--config", str(CFG), *args])


def main() -> int:
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    report: dict = {"steps": {}, "checks": {}}
    client = MilvusClient(uri=URI, db_name="default")
    for name in (SRC, DST):
        if client.has_collection(name):
            client.drop_collection(name)

    schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
    schema.add_field("id", DataType.INT64, is_primary=True)
    schema.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
    schema.add_field("title", DataType.VARCHAR, max_length=64)
    schema.add_field("category", DataType.VARCHAR, max_length=32)
    idx = client.prepare_index_params()
    idx.add_index(field_name="vec", index_type="FLAT", metric_type="L2")
    t0 = time.perf_counter() * 1000
    client.create_collection(SRC, schema=schema, index_params=idx)
    docs = make_docs(count=N, dim=DIM)
    client.insert(SRC, [{"id": d["id"], "vec": d["vec"], "title": d["title"],
                         "category": d["category"]} for d in docs])
    client.flush(SRC)
    client.load_collection(SRC)
    report["checks"]["setup_ms"] = round(time.perf_counter() * 1000 - t0, 2)
    report["checks"]["source_count"] = int(
        client.query(SRC, filter="id >= 0", output_fields=["count(*)"])[0]["count(*)"]
    )
    q = docs[QID]["vec"]
    res_before = client.search(SRC, data=[q], anns_field="vec", limit=3, output_fields=["title"])
    q3_before = [{"id": int(h["id"]), "title": h["entity"]["title"],
                  "distance": round(float(h["distance"]), 6)} for h in res_before[0]]
    report["checks"]["search_top3_before"] = q3_before
    log(f"[29] source count={report['checks']['source_count']} top3={q3_before}")

    write_cfg()
    report["steps"]["ensure_bucket"] = ensure_bucket()
    report["steps"]["version"] = run([BIN, "--help"])
    report["steps"]["check"] = milvus_backup("check")
    report["steps"]["delete_previous"] = milvus_backup("delete", "-n", BNAME)
    report["steps"]["create"] = milvus_backup(
        "create", "-n", BNAME, "--format", "snapshot", "--strategy", "skip_flush",
        "--filter", f"default.{SRC}",
    )
    report["steps"]["get"] = milvus_backup("get", "-n", BNAME)
    report["steps"]["restore"] = milvus_backup("restore", "-n", BNAME, "-s", "_recover")
    for name, st in report["steps"].items():
        log(f"[29] {name}: rc={st.get('rc')} ms={st.get('elapsed_ms')}")

    restored = False
    for _ in range(30):
        if DST in client.list_collections():
            restored = True
            break
        time.sleep(2)
    report["checks"]["restored_collection_visible"] = restored

    after_ids: list = []
    q3_after: list = []
    if restored:
        try:
            client.load_collection(DST)
        except Exception as exc:  # noqa: BLE001
            report["checks"]["load_error"] = str(exc)[:300]
        rows: list = []
        for _ in range(30):
            try:
                rows = client.query(DST, filter="id >= 0", output_fields=["id"], limit=1000)
                if len(rows) >= N:
                    break
            except Exception:  # noqa: BLE001
                pass
            time.sleep(2)
        after_ids = sorted(int(r["id"]) for r in rows)
        res_after = client.search(DST, data=[q], anns_field="vec", limit=3, output_fields=["title"])
        q3_after = [{"id": int(h["id"]), "title": h["entity"]["title"],
                     "distance": round(float(h["distance"]), 6)} for h in res_after[0]]

    report["checks"].update({
        "restored_count": len(after_ids),
        "restored_ids_complete": after_ids == list(range(N)),
        "search_top3_after": q3_after,
        "top3_ids_equal": [h["id"] for h in q3_before] == [h["id"] for h in q3_after],
        "top3_titles_equal": [h["title"] for h in q3_before] == [h["title"] for h in q3_after],
    })

    for name in (SRC, DST):
        if client.has_collection(name):
            client.drop_collection(name)
    report["cleanup"] = {"collections_left": [c for c in client.list_collections() if c.startswith("demo_29_")]}
    write_json(EVIDENCE / "report.json", report)
    write_summary(report)
    log("[29] done")
    return 0


def write_summary(report: dict) -> None:
    ch = report["checks"]
    st = report["steps"]
    lines = ["# 29 evidence: milvus-backup 0.6.0 drill", ""]
    lines.append("- source_count: " + str(ch.get("source_count")))
    lines.append("- restored_count: " + str(ch.get("restored_count"))
                 + ", ids_complete: " + str(ch.get("restored_ids_complete")))
    lines.append("- top3 ids/titles equal: " + str(ch.get("top3_ids_equal"))
                 + " / " + str(ch.get("top3_titles_equal")))
    lines.append("- top3 before: " + json.dumps(ch.get("search_top3_before")))
    lines.append("- top3 after: " + json.dumps(ch.get("search_top3_after")))
    lines.append("")
    for name in ("version", "check", "create", "get", "restore"):
        s = st.get(name, {})
        lines.append("- " + name + ": rc=" + str(s.get("rc")) + " ms=" + str(s.get("elapsed_ms")))
    lines.append("- cleanup: " + json.dumps(report.get("cleanup")))
    write_text(EVIDENCE / "summary.md", "\n".join(lines))


if __name__ == "__main__":
    raise SystemExit(main())
