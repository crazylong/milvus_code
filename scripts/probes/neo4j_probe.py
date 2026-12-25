"""T1.7 GraphRAG 前置探针：验证 db-neo4j 的 Bolt 连接与独立 label 读写隔离。

只读检查既有标签；仅在独立 label `DemoBlogProbe` 下创建/读取/删除带
`probe_tag` 的临时节点，结束后清理自身节点，不触碰既有图谱。

凭据从环境变量 NEO4J_URI / NEO4J_USER / NEO4J_PASSWORD 读取，不落盘、不回显。
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone

from neo4j import GraphDatabase

LABEL = "DemoBlogProbe"
PROBE_TAG = "milvus-blog-s1-20261223"


def main() -> None:
    uri = os.environ.get("NEO4J_URI", "bolt://127.0.0.1:7687")
    user = os.environ["NEO4J_USER"]
    password = os.environ["NEO4J_PASSWORD"]
    report: dict = {
        "date_utc": datetime.now(timezone.utc).isoformat(),
        "uri": uri,
        "user": user,
        "label": LABEL,
        "probe_tag": PROBE_TAG,
        "steps": {},
    }

    driver = GraphDatabase.driver(uri, auth=(user, password))
    try:
        with driver.session() as s:
            report["steps"]["server_version"] = s.run(
                "CALL dbms.components() YIELD name, versions RETURN name, versions"
            ).data()
            report["steps"]["labels_before"] = sorted(
                r["label"] for r in s.run("CALL db.labels() YIELD label RETURN label")
            )
            report["steps"]["total_nodes_before"] = s.run(
                "MATCH (n) RETURN count(n) AS c"
            ).single()["c"]

            # 清理可能的同名残留（仅限本探针 tag）
            s.run(
                f"MATCH (n:{LABEL} {{probe_tag: $tag}}) DETACH DELETE n",
                tag=PROBE_TAG,
            ).consume()

            s.run(
                f"CREATE (n:{LABEL} {{probe_tag: $tag, name: $name, weight: $w}})",
                tag=PROBE_TAG,
                name="milvus-s1-probe",
                w=7,
            ).consume()
            s.run(
                f"CREATE (n:{LABEL} {{probe_tag: $tag, name: $name, weight: $w}})",
                tag=PROBE_TAG,
                name="graphrag-probe",
                w=11,
            ).consume()

            rows = s.run(
                f"MATCH (n:{LABEL} {{probe_tag: $tag}}) RETURN n.name AS name, n.weight AS weight ORDER BY n.weight",
                tag=PROBE_TAG,
            ).data()
            report["steps"]["readback"] = rows

            agg = s.run(
                f"MATCH (n:{LABEL} {{probe_tag: $tag}}) RETURN count(n) AS c, sum(n.weight) AS total",
                tag=PROBE_TAG,
            ).single()
            report["steps"]["aggregate"] = {"count": agg["c"], "sum_weight": agg["total"]}

            s.run(
                f"MATCH (n:{LABEL} {{probe_tag: $tag}}) DETACH DELETE n",
                tag=PROBE_TAG,
            ).consume()

            report["steps"]["probe_nodes_after_cleanup"] = s.run(
                f"MATCH (n:{LABEL} {{probe_tag: $tag}}) RETURN count(n) AS c",
                tag=PROBE_TAG,
            ).single()["c"]
            report["steps"]["labels_after"] = sorted(
                r["label"] for r in s.run("CALL db.labels() YIELD label RETURN label")
            )
            report["steps"]["total_nodes_after"] = s.run(
                "MATCH (n) RETURN count(n) AS c"
            ).single()["c"]
        report["result"] = "supported"
    except Exception as exc:  # noqa: BLE001
        report["result"] = "failed"
        report["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        driver.close()

    print(json.dumps(report, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
