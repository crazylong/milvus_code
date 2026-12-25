"""T1.8 生产化前置探针：RBAC、限流、健康/指标、快照式恢复校验。

只在临时实例 probe-rbac（/opt/tmp/milvus-probe/rbac）上运行；不改主实例。
root 口令从环境变量 MILVUS_PROBE_ROOT_PW 读取，不落盘、不回显。
"""

from __future__ import annotations

import json
import os
import time
import urllib.request
from datetime import datetime, timezone

from pymilvus import MilvusClient

DIM = 8
COLL = "demo_rbac_probe"
DST = "demo_rbac_restored"


def attempt(fn, label=""):
    try:
        return {"status": "ok", "result": fn()}
    except Exception as exc:  # noqa: BLE001
        return {"status": "error", "error": f"{type(exc).__name__}: {str(exc)[:400]}"}


def main() -> None:
    uri = os.environ.get("MILVUS_URI", "http://127.0.0.1:29530")
    root_pw = os.environ["MILVUS_PROBE_ROOT_PW"]
    report: dict = {
        "date_utc": datetime.now(timezone.utc).isoformat(),
        "uri": uri,
        "instance": "probe-rbac (T0.11 temporary)",
        "steps": {},
    }

    # 1) 无凭据连接应被拒
    def no_auth():
        c = MilvusClient(uri=uri, db_name="")
        try:
            return c.list_databases()
        finally:
            c.close()

    report["steps"]["no_auth"] = attempt(no_auth)

    # 2) root 凭据连接
    root = MilvusClient(uri=uri, token=f"root:{root_pw}", db_name="")
    try:
        report["steps"]["root_auth"] = {
            "status": "ok",
            "server_version": root.get_server_version(),
            "databases": root.list_databases(),
        }

        # 3) 创建用户 / 角色 / 授权
        for key, fn in [
            ("create_user", lambda: root.create_user("demo_writer", "DemoWriter#2026")),
            ("create_role", lambda: root.create_role("demo_role")),
            ("create_collection", lambda: root.create_collection(COLL, dimension=DIM)),
            (
                "grant_privilege",
                lambda: root.grant_privilege("demo_role", "Collection", "Search", COLL),
            ),
            ("grant_role", lambda: root.grant_role("demo_writer", "demo_role")),
        ]:
            report["steps"][key] = attempt(fn)

        report["steps"]["list_users"] = attempt(lambda: [str(u) for u in root.list_users()])
        report["steps"]["list_roles"] = attempt(lambda: [str(r) for r in root.list_roles()])

        # 4) 用受限用户登录：仅被授予 Search，不应能 CreateCollection
        writer = MilvusClient(uri=uri, token="demo_writer:DemoWriter#2026", db_name="")
        try:
            report["steps"]["writer_search"] = attempt(
                lambda: writer.search(COLL, data=[[0.1] * DIM], limit=3, output_fields=["id"])
            )
            report["steps"]["writer_create_collection_denied"] = attempt(
                lambda: writer.create_collection("demo_should_fail", dimension=DIM)
            )
        finally:
            writer.close()

        # 5) 限流：quotaAndLimits.ddl.collectionRate 触发 DDL 限流
        rate_results = []
        for i in range(6):
            name = f"demo_rate_{i}"
            r = attempt(
                lambda name=name: (
                    root.create_collection(name, dimension=DIM),
                    root.drop_collection(name),
                )
            )
            rate_results.append({"i": i, **r})
        report["steps"]["ddl_rate_burst"] = rate_results

        # 6) 快照式恢复校验（Storage V3 开启）
        def snapshot_restore_check():
            root.insert(COLL, [{"id": i, "vector": [float(i) / 10] * DIM} for i in range(5)])
            root.flush(COLL)
            root.create_snapshot(snapshot_name="rbac_probe_snap", collection_name=COLL)
            root.insert(COLL, [{"id": i, "vector": [float(i) / 10] * DIM} for i in range(5, 8)])
            root.flush(COLL)
            before = sorted(r["id"] for r in root.query(COLL, filter="id >= 0", output_fields=["id"]))
            job_id = root.restore_snapshot(
                snapshot_name="rbac_probe_snap",
                source_collection_name=COLL,
                target_collection_name=DST,
            )
            state = None
            for _ in range(30):
                state = root.get_restore_snapshot_state(job_id)
                text = json.dumps(state, default=str)
                if "Completed" in text or "completed" in text or "Success" in text or "Failed" in text or "failed" in text:
                    break
                time.sleep(1)
            after = []
            if root.has_collection(DST):
                root.load_collection(DST)
                after = sorted(r["id"] for r in root.query(DST, filter="id >= 0", output_fields=["id"]))
            root.drop_snapshot(snapshot_name="rbac_probe_snap", collection_name=COLL)
            return {"before_restore": before, "after_restore": after, "job_state": str(state)[:300]}

        report["steps"]["snapshot_restore_check"] = attempt(snapshot_restore_check)

        # 7) 清理权限对象与集合
        for key, fn in [
            ("revoke_role", lambda: root.revoke_role("demo_writer", "demo_role")),
            ("revoke_privilege", lambda: root.revoke_privilege("demo_role", "Collection", "Search", COLL)),
            ("drop_user", lambda: root.drop_user("demo_writer")),
            ("drop_role", lambda: root.drop_role("demo_role")),
            ("drop_collection", lambda: root.drop_collection(COLL) if root.has_collection(COLL) else "absent"),
            ("drop_restored", lambda: root.drop_collection(DST) if root.has_collection(DST) else "absent"),
        ]:
            report["steps"][key] = attempt(fn)
    finally:
        root.close()

    # 8) 健康与指标端点
    def http_get(url: str) -> str:
        with urllib.request.urlopen(url, timeout=8) as resp:
            return resp.read(400_000).decode("utf-8", errors="replace")

    health_base = uri.rstrip("/").replace(":29530", ":29091")
    report["steps"]["healthz"] = attempt(lambda: http_get(f"{health_base}/healthz").strip())
    metrics = attempt(lambda: http_get(f"{health_base}/metrics"))
    if metrics["status"] == "ok":
        lines = metrics["result"].splitlines()
        metrics["result"] = {
            "line_count": len(lines),
            "sample": [ln for ln in lines if ln.startswith("# HELP")][:6],
        }
    report["steps"]["metrics"] = metrics

    print(json.dumps(report, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
