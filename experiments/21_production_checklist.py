#!/usr/bin/env python3
"""Article 21 evidence script: production checklist on probe-rbac.

Run on temporary instance tag ``rbac`` (port 29530, auth enabled). Credentials
are injected only via environment variables (never stored in the repo):
  MILVUS_PROBE_ROOT_PW, MILVUS_PROBE_WRITER_PW

  python experiments/21_production_checklist.py --stage rbac
  # append quotaAndLimits.forceDenyAllDDL: true to user.yaml and docker restart
  python experiments/21_production_checklist.py --stage quota
  python experiments/21_production_checklist.py --merge
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pymilvus import DataType, MilvusClient  # noqa: E402

from app import write_json, write_sha256sums, write_text  # noqa: E402

EVIDENCE = ROOT / "evidence" / "21"
URI = "http://127.0.0.1:29530"
HEALTH = "http://127.0.0.1:29091"
COLL = "demo_21_prod_probe"
DST = "demo_21_prod_restored"
SNAP = "snap_21_prod"
DIM = 8


def attempt(fn, label: str = "") -> dict:
    try:
        res = fn()
        return {"status": "ok", "result": res if res is not None else "(ok)"}
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "error": f"{type(exc).__name__}: {str(exc)[:400]}"}


def http_get(path: str) -> str:
    try:
        with urllib.request.urlopen(HEALTH + path, timeout=5) as resp:
            return resp.read().decode("utf-8", errors="replace").strip()
    except Exception as exc:  # noqa: BLE001
        return f"(error) {exc}"


def root_client() -> MilvusClient:
    return MilvusClient(uri=URI, token=f"root:{os.environ['MILVUS_PROBE_ROOT_PW']}", db_name="")


def rows(n: int) -> list[dict]:
    return [{"id": i, "vec": [float((i + j) % 9) / 9 for j in range(DIM)], "tag": f"t{i % 3}"} for i in range(n)]


def make_schema():
    schema = MilvusClient.create_schema(auto_id=False, enable_dynamic_field=False)
    schema.add_field("id", DataType.INT64, is_primary=True)
    schema.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
    schema.add_field("tag", DataType.VARCHAR, max_length=32)
    return schema


def metrics_summary() -> dict:
    text = http_get("/metrics")
    lines = text.splitlines()
    keys = [
        "process_resident_memory_bytes",
        "milvus_proxy_req_count",
        "milvus_querynode_entity_num",
        "go_goroutines",
    ]
    picked = {}
    for key in keys:
        matched = [ln for ln in lines if ln.startswith(key)]
        picked[key] = matched[:2]
    return {"line_count": len(lines), "sample": picked}


def run_rbac() -> dict:
    root_pw = os.environ["MILVUS_PROBE_ROOT_PW"]
    writer_pw = os.environ["MILVUS_PROBE_WRITER_PW"]
    report = {
        "stage": "rbac",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "uri": URI,
        "steps": {},
    }
    # 1) unauthenticated connection denied
    def no_auth():
        c = MilvusClient(uri=URI, db_name="")
        try:
            return c.list_databases()
        finally:
            c.close()

    report["steps"]["no_auth_denied"] = attempt(no_auth)

    root = root_client()
    try:
        report["steps"]["root_auth"] = {
            "status": "ok",
            "server_version": root.get_server_version(),
            "databases": root.list_databases(),
        }
        for key, fn in [
            ("create_user", lambda: root.create_user("demo_writer", writer_pw)),
            ("create_role", lambda: root.create_role("demo_role")),
            ("list_users", lambda: [str(u) for u in root.list_users()]),
            ("list_roles", lambda: [str(r) for r in root.list_roles()]),
        ]:
            report["steps"][key] = attempt(fn)

        if root.has_collection(COLL):
            root.drop_collection(COLL)
        idx = MilvusClient.prepare_index_params()
        idx.add_index(field_name="vec", index_type="AUTOINDEX", metric_type="COSINE")
        report["steps"]["create_collection"] = attempt(
            lambda: root.create_collection(COLL, schema=make_schema(), index_params=idx)
        )
        report["steps"]["grant_privilege_Search"] = attempt(
            lambda: root.grant_privilege("demo_role", "Collection", "Search", COLL)
        )
        report["steps"]["grant_role"] = attempt(lambda: root.grant_role("demo_writer", "demo_role"))
        report["steps"]["load_collection"] = attempt(lambda: root.load_collection(COLL))

        writer = MilvusClient(uri=URI, token=f"demo_writer:{writer_pw}", db_name="")
        try:
            report["steps"]["writer_search"] = attempt(
                lambda: writer.search(COLL, data=[[0.1] * DIM], limit=3, output_fields=["tag"])
            )
            report["steps"]["writer_create_collection_denied"] = attempt(
                lambda: writer.create_collection("demo_21_should_fail", dimension=DIM)
            )
        finally:
            writer.close()

        # 2) health / metrics / config
        report["steps"]["healthz"] = http_get("/healthz")
        report["steps"]["metrics"] = metrics_summary()
        report["steps"]["config"] = http_get(
            "/management/config/get?keys=common.security.authorizationEnabled,"
            "common.security.adminAuthEnabled,quotaAndLimits.forceDenyAllDDL"
        )

        # 3) snapshot-based recovery check (snapshot != backup tool)
        report["steps"]["insert_8"] = attempt(lambda: root.insert(COLL, rows(8)))
        report["steps"]["flush_before_snap"] = attempt(lambda: root.flush(COLL))
        report["steps"]["create_snapshot"] = attempt(
            lambda: root.create_snapshot(snapshot_name=SNAP, collection_name=COLL)
        )
        report["steps"]["insert_3_more"] = attempt(lambda: root.insert(COLL, rows_from(8, 11)))
        report["steps"]["flush_after_snap"] = attempt(lambda: root.flush(COLL))

        def ids_of(name: str) -> list[int]:
            q = root.query(name, filter="", output_fields=["id"], limit=100)
            return sorted(int(x["id"]) for x in q)

        report["steps"]["source_ids"] = attempt(lambda: ids_of(COLL))
        if root.has_collection(DST):
            root.drop_collection(DST)
        def do_restore():
            job_id = root.restore_snapshot(
                snapshot_name=SNAP, source_collection_name=COLL, target_collection_name=DST
            )
            state = None
            for _ in range(30):
                state = root.get_restore_snapshot_state(job_id)
                sd = state if isinstance(state, dict) else getattr(state, "to_dict", lambda: str(state))()
                text = json.dumps(sd, default=str)
                if "Completed" in text or "completed" in text or "Failed" in text or "failed" in text:
                    return {"job_id": str(job_id), "state": sd}
                time.sleep(1)
            return {"job_id": str(job_id), "state": "timeout"}

        report["steps"]["restore_snapshot"] = attempt(do_restore)
        report["steps"]["load_restored"] = attempt(lambda: root.load_collection(DST))
        report["steps"]["restored_ids"] = attempt(lambda: ids_of(DST))

        # cleanup
        report["steps"]["drop_snapshot"] = attempt(
            lambda: root.drop_snapshot(snapshot_name=SNAP, collection_name=COLL)
        )
        report["steps"]["drop_restored"] = attempt(lambda: root.drop_collection(DST))
        report["steps"]["revoke_role"] = attempt(lambda: root.revoke_role("demo_writer", "demo_role"))
        report["steps"]["revoke_privilege"] = attempt(
            lambda: root.revoke_privilege("demo_role", "Collection", "Search", COLL)
        )
        report["steps"]["drop_user"] = attempt(lambda: root.drop_user("demo_writer"))
        report["steps"]["drop_role"] = attempt(lambda: root.drop_role("demo_role"))
    finally:
        root.close()
    write_json(EVIDENCE / "rbac.json", report)
    return report


def rows_from(start: int, stop: int) -> list[dict]:
    return [{"id": i, "vec": [float((i + j) % 9) / 9 for j in range(DIM)], "tag": f"t{i % 3}"} for i in range(start, stop)]


def run_quota() -> dict:
    report = {
        "stage": "quota",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "uri": URI,
        "steps": {},
    }
    root = root_client()
    try:
        report["steps"]["server_version"] = root.get_server_version()
        report["steps"]["config"] = http_get(
            "/management/config/get?keys=quotaAndLimits.forceDenyAllDDL,common.security.authorizationEnabled"
        )
        report["steps"]["healthz"] = http_get("/healthz")
        report["steps"]["metrics"] = metrics_summary()
        report["steps"]["create_collection_denied_by_quota"] = attempt(
            lambda: root.create_collection("demo_21_quota_should_fail", dimension=DIM)
        )
    finally:
        root.close()
    write_json(EVIDENCE / "quota.json", report)
    return report


def merge() -> dict:
    rbac = json.loads((EVIDENCE / "rbac.json").read_text(encoding="utf-8"))
    quota = json.loads((EVIDENCE / "quota.json").read_text(encoding="utf-8"))
    st = rbac["steps"]
    qt = quota["steps"]
    report = {
        "article": 21,
        "instance_tag": "rbac",
        "no_auth_denied": st["no_auth_denied"],
        "root_auth": st["root_auth"],
        "writer_search_ok": st["writer_search"]["status"] == "ok",
        "writer_create_collection_denied": st["writer_create_collection_denied"],
        "quota_triggered": qt["create_collection_denied_by_quota"],
        "healthz": {"rbac": rbac["steps"]["healthz"], "quota": qt["healthz"]},
        "metrics": {"rbac": st["metrics"], "quota": qt["metrics"]},
        "config": {"rbac": st["config"], "quota": qt["config"]},
        "recovery": {
            "source_ids": st["source_ids"],
            "restored_ids": st["restored_ids"],
            "snapshot_ok": st["create_snapshot"]["status"] == "ok",
            "restore_ok": st["restore_snapshot"]["status"] == "ok",
        },
        "backup_tool_reference": "evidence/s1-probes/backup-restore/backup-restore.md (milvus-backup 0.6.0, S1实测)",
    }
    write_json(EVIDENCE / "report.json", report)
    qerr = qt["create_collection_denied_by_quota"].get("error", "")
    werr = st["writer_create_collection_denied"].get("error", "")
    lines = [
        "# 21 篇证据摘要：生产化清单验证",
        "",
        f"- 实例：`probe-rbac`（v3.0.7，临时端口 29530/29091，未触碰 `/opt/db`）。",
        f"- 无凭据连接：`{st['no_auth_denied']['status']}` — `{st['no_auth_denied'].get('error', '')}`。",
        f"- root 凭据连接：`server_version={st['root_auth']['server_version']}`。",
        f"- 受限用户 `demo_writer` 仅授 `Collection/Search`：Search `{st['writer_search']['status']}`；CreateCollection `{werr}`。",
        f"- 限流（`quotaAndLimits.forceDenyAllDDL: true`）：`{qerr}`。",
        f"- `/healthz`：RBAC 阶段 `{st['healthz']}`；限流阶段 `{qt['healthz']}`。",
        f"- `/metrics` 行数：RBAC 阶段 `{st['metrics']['line_count']}`；限流阶段 `{qt['metrics']['line_count']}`（9091 端口无需鉴权）。",
        f"- 恢复校验（Snapshot）：源 `{st['source_ids'].get('result')}` → 恢复 `{st['restored_ids'].get('result')}`。",
        f"- 备份工具证据：`milvus-backup 0.6.0` 的 `create --format snapshot --strategy skip_flush` 与 `restore -s _recover` 见 `evidence/s1-probes/backup-restore/backup-restore.md`（源与恢复均 5 行 `[0..4]`）。",
        f"- 管理端点配置：`{qt['config']}`。",
        "- 部署坑：`user.yaml` 挂载到容器内 `/milvus/configs/user.yaml` 后须对容器内 milvus 用户可读（宿主 644）；若设 600，日志出现 `init baseTable with file failed`，配置回落默认值，MixCoord 占用 19530 导致 Proxy `bind: address already in use`，健康端口无法就绪。",
        "",
        "## 复算命令",
        "",
        "```bash",
        "# 口令由远端生成并注入环境变量，仅写入 /opt/tmp/milvus-probe/rbac/user.yaml（不入库）",
        "bash scripts/probe_instance.sh up rbac v3.0.7",
        "MILVUS_PROBE_ROOT_PW=... MILVUS_PROBE_WRITER_PW=... /opt/envs/milvus/bin/python experiments/21_production_checklist.py --stage rbac",
        "# 追加 quotaAndLimits.forceDenyAllDDL: true 并 docker restart probe-rbac-standalone",
        "MILVUS_PROBE_ROOT_PW=... /opt/envs/milvus/bin/python experiments/21_production_checklist.py --stage quota",
        "MILVUS_PROBE_ROOT_PW=... /opt/envs/milvus/bin/python experiments/21_production_checklist.py --merge",
        "```",
    ]
    write_text(EVIDENCE / "summary.md", "\n".join(lines))
    write_sha256sums(EVIDENCE)
    return report


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=["rbac", "quota"])
    ap.add_argument("--merge", action="store_true")
    args = ap.parse_args()
    if args.merge:
        merge()
    elif args.stage == "rbac":
        run_rbac()
    elif args.stage == "quota":
        run_quota()
    else:
        ap.error("specify --stage rbac|quota or --merge")


if __name__ == "__main__":
    main()
