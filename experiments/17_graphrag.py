#!/usr/bin/env python3
"""Article 17 evidence script: GraphRAG with Milvus + Neo4j (S4).

Self-authored 26-entity / 4-community fictional knowledge graph on an isolated
Neo4j label (BlogDemo17Entity / BlogDemo17Rel, probe_tag=milvus-blog-s4-20261224)
and a self-created Milvus collection demo_17_graphrag_entities. Answers 2 single-hop
and 2 multi-hop questions comparing pure-vector RAG vs vector-seeded graph expansion.
Never reads, prints or records credentials; cleans up only its own tagged nodes.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from neo4j import GraphDatabase  # noqa: E402
from pymilvus import DataType  # noqa: E402

from app import get_client, write_json, write_sha256sums, write_text  # noqa: E402

EVIDENCE = ROOT / "evidence" / "17"
TAG = "milvus-blog-s4-20261224"
NODE_LABEL = "BlogDemo17Entity"
REL_TYPE = "BlogDemo17Rel"
COLL = "demo_17_graphrag_entities"
DIM = 128

# Fictional self-authored domain: "星海数据平台" engineering docs
ENTITIES = [
    ("Proxy", "组件", "统一接入层，负责协议解析与请求路由"),
    ("MixCoord", "组件", "2.6 起合并的协调器，负责元数据与调度"),
    ("StreamingNode", "组件", "流写入与恢复节点"),
    ("QueryNode", "组件", "承载 Segment 与向量索引，处理检索"),
    ("DataNode", "组件", "消费流数据并落盘为 Segment"),
    ("etcd", "组件", "元数据与心跳存储"),
    ("MinIO", "组件", "对象存储，保存数据文件与日志"),
    ("RocksMQ", "组件", "单机内嵌消息队列"),
    ("存储设计稿", "文档", "描述 Storage V3、Delta Log 与 MinIO 目录"),
    ("检索优化稿", "文档", "描述 HNSW、IVF_FLAT 与 QueryNode 缓存"),
    ("升级 checklist", "文档", "描述 2.6 到 3.0 的升级步骤与回滚条件"),
    ("监控手册", "文档", "描述 healthz、metrics 与告警阈值"),
    ("存储组", "团队", "负责存储引擎与对象存储对接"),
    ("检索组", "团队", "负责索引、查询规划与排序"),
    ("SRE 组", "团队", "负责部署、升级与可观测性"),
    ("Storage V3", "概念", "列式加 Manifest 的新存储格式"),
    ("Snapshot", "概念", "基于 Segment 引用计数的只读时间点视图"),
    ("External Collection", "概念", "直接索引对象存储上开放格式文件"),
    ("Delta Log", "概念", "记录删除标记的增量日志"),
    ("Time Tick", "概念", "推进可见性的逻辑时间信号"),
    ("Compaction", "概念", "合并 Segment 并物化删除标记"),
    ("WAL", "概念", "先写日志再更新内存状态的持久化机制"),
    ("GraphRAG", "概念", "向量召回加图结构多跳扩展的检索范式"),
    ("HNSW", "概念", "基于分层可导航小世界图的向量索引"),
    ("RRF", "概念", "倒数排名融合的多路召回排序方法"),
    ("星海数据平台", "项目", "示例虚构平台，用于本篇图谱实验"),
]

RELATIONS = [
    ("Proxy", "路由到", "QueryNode"),
    ("Proxy", "路由到", "MixCoord"),
    ("MixCoord", "管理", "StreamingNode"),
    ("MixCoord", "管理", "QueryNode"),
    ("MixCoord", "管理", "DataNode"),
    ("StreamingNode", "写入", "RocksMQ"),
    ("StreamingNode", "依赖", "etcd"),
    ("QueryNode", "依赖", "MinIO"),
    ("QueryNode", "依赖", "etcd"),
    ("DataNode", "写入", "MinIO"),
    ("DataNode", "依赖", "RocksMQ"),
    ("Proxy", "依赖", "etcd"),
    ("存储设计稿", "由...维护", "存储组"),
    ("存储设计稿", "说明", "Storage V3"),
    ("存储设计稿", "说明", "Delta Log"),
    ("存储设计稿", "说明", "MinIO"),
    ("检索优化稿", "由...维护", "检索组"),
    ("检索优化稿", "说明", "HNSW"),
    ("检索优化稿", "说明", "QueryNode"),
    ("检索优化稿", "说明", "RRF"),
    ("升级 checklist", "由...维护", "SRE 组"),
    ("升级 checklist", "说明", "Snapshot"),
    ("升级 checklist", "说明", "MixCoord"),
    ("监控手册", "由...维护", "SRE 组"),
    ("监控手册", "说明", "Time Tick"),
    ("监控手册", "说明", "WAL"),
    ("监控手册", "说明", "Compaction"),
    ("Snapshot", "依赖", "Storage V3"),
    ("Storage V3", "使用", "MinIO"),
    ("Delta Log", "由...物化", "Compaction"),
    ("GraphRAG", "使用", "RRF"),
    ("星海数据平台", "包含", "存储组"),
    ("星海数据平台", "包含", "检索组"),
    ("星海数据平台", "包含", "SRE 组"),
]

COMMUNITIES = [
    ("社区-存储", "存储组维护 Storage V3、Delta Log 与 MinIO 落盘，Compaction 物化删除标记。"),
    ("社区-检索", "检索组负责 QueryNode 索引与 HNSW/IVF_FLAT 参数，并使用 RRF 融合多路召回。"),
    ("社区-运维", "SRE 组维护升级 checklist 与监控手册，关注 healthz、metrics、Time Tick 与 Snapshot。"),
    ("社区-图谱", "GraphRAG 以向量召回为种子，经 Milvus 与 Neo4j 协同扩展多跳关系。"),
]

# query text, deterministic seed for query vector, expected answer entity names, hop type
QUESTIONS = [
    ("Q1", "谁维护存储设计稿？", "存储设计稿", {"存储组"}, "single_hop"),
    ("Q2", "Storage V3 在哪份文档里说明？", "Storage V3", {"存储设计稿"}, "single_hop"),
    ("Q3", "维护 Snapshot 相关文档的团队还维护哪些文档？", "Snapshot", {"SRE 组", "监控手册", "升级 checklist"}, "multi_hop"),
    ("Q4", "QueryNode 依赖的组件中哪些由存储组维护？", "QueryNode", {"MinIO", "存储组", "存储设计稿"}, "multi_hop"),
]


def vec_for(text: str, kind: str) -> list[float]:
    """Deterministic pseudo-semantic vector: shared component per kind + text hash."""
    kind_base = hashlib.sha256(f"kind:{kind}".encode()).digest()
    text_hash = hashlib.sha256(f"text:{text}".encode()).digest()
    raw = []
    for i in range(DIM):
        kb = kind_base[i % len(kind_base)] / 255.0
        tb = text_hash[i % len(text_hash)] / 255.0
        raw.append(0.45 * kb + 0.55 * tb + 0.01 * i / DIM)
    norm = sum(x * x for x in raw) ** 0.5
    return [round(x / norm, 6) for x in raw]


def read_neo4j_credentials() -> tuple[str, str]:
    env_file = Path("/opt/db/.env")
    creds = {}
    for ln in env_file.read_text(encoding="utf-8").splitlines():
        if ln.startswith("NEO4J_") and "=" in ln:
            k, v = ln.split("=", 1)
            creds[k.strip()] = v.strip().strip('"').strip("'")
    return creds["NEO4J_USER"], creds["NEO4J_PASSWORD"]


def main() -> int:
    report: dict = {"steps": {}, "status": "done", "tag": TAG, "labels": [NODE_LABEL, REL_TYPE]}
    logs: list[str] = []

    def log(line: str) -> None:
        logs.append(line)
        print(line, flush=True)

    client = get_client()
    driver = None
    try:
        # Milvus: entities + community summaries in one self-created collection
        if client.has_collection(COLL):
            client.drop_collection(COLL)
        s = client.create_schema(auto_id=False, enable_dynamic_field=False)
        s.add_field("id", DataType.INT64, is_primary=True)
        s.add_field("name", DataType.VARCHAR, max_length=64)
        s.add_field("kind", DataType.VARCHAR, max_length=16)
        s.add_field("text", DataType.VARCHAR, max_length=512)
        s.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
        idx = client.prepare_index_params()
        idx.add_index(field_name="vec", index_type="AUTOINDEX", metric_type="COSINE")
        client.create_collection(COLL, schema=s, index_params=idx)
        rows = []
        for n, (name, kind, summary) in enumerate(ENTITIES):
            rows.append({"id": n, "name": name, "kind": kind, "text": summary,
                         "vec": vec_for(name, kind)})
        for j, (name, summary) in enumerate(COMMUNITIES):
            rows.append({"id": len(ENTITIES) + j, "name": name, "kind": "社区摘要",
                         "text": summary, "vec": vec_for(name, "社区摘要")})
        client.insert(COLL, rows)
        client.flush(COLL)
        client.load_collection(COLL)
        name_to_id = {r["name"]: r["id"] for r in rows}
        report["steps"]["milvus_setup"] = {"entities": len(ENTITIES), "communities": len(COMMUNITIES),
                                           "relations": len(RELATIONS), "rows": len(rows)}
        log(f"[milvus_setup] rows={len(rows)}")

        # Neo4j: isolated label + tag, check existing labels before/after
        graph_user, graph_auth = read_neo4j_credentials()
        driver = GraphDatabase.driver("bolt://127.0.0.1:7687", auth=(graph_user, graph_auth))
        with driver.session() as sess:
            before_labels = sess.run("CALL db.labels() YIELD label RETURN label ORDER BY label").value()
            before_untagged = sum(
                sess.run(f"MATCH (n:`{lb}`) RETURN count(n) AS c").single()["c"]
                for lb in before_labels if lb != NODE_LABEL
            )
            existing = sess.run(
                f"MATCH (n:`{NODE_LABEL}` {{probe_tag: $tag}}) RETURN count(n) AS c", tag=TAG
            ).single()["c"]
            assert existing == 0, f"stale demo nodes: {existing}"
            sess.run(
                f"UNWIND $nodes AS node CREATE (n:`{NODE_LABEL}`) "
                "SET n.name = node.name, n.kind = node.kind, n.text = node.text, "
                "n.probe_tag = $tag",
                nodes=[{"name": n, "kind": k, "text": t} for n, k, t in ENTITIES], tag=TAG,
            )
            sess.run(
                f"UNWIND $rels AS rel "
                f"MATCH (a:`{NODE_LABEL}` {{name: rel.src, probe_tag: $tag}}), "
                f"(b:`{NODE_LABEL}` {{name: rel.dst, probe_tag: $tag}}) "
                f"CREATE (a)-[r:`{REL_TYPE}` {{type: rel.rel, probe_tag: $tag}}]->(b)",
                rels=[{"src": a, "dst": b, "rel": r} for a, r, b in RELATIONS], tag=TAG,
            )
            node_count = sess.run(
                f"MATCH (n:`{NODE_LABEL}` {{probe_tag: $tag}}) RETURN count(n) AS c", tag=TAG
            ).single()["c"]
            rel_count = sess.run(
                f"MATCH ()-[r:`{REL_TYPE}` {{probe_tag: $tag}}]->() RETURN count(r) AS c", tag=TAG
            ).single()["c"]
            report["steps"]["neo4j_setup"] = {
                "version": sess.run("CALL dbms.components() YIELD versions RETURN versions[0] AS v").single()["v"],
                "nodes": node_count, "relationships": rel_count,
                "pre_existing_labels": before_labels, "pre_existing_untagged_nodes": before_untagged,
            }
            log(f"[neo4j_setup] nodes={node_count} rels={rel_count} labels={before_labels}")

            answers = {}
            for qid, qtext, seed_text, expected, hop_type in QUESTIONS:
                qvec = vec_for(seed_text, "查询")
                vector_hits = client.search(COLL, data=[qvec], limit=5, output_fields=["name", "kind"])
                vec_names = [h["entity"]["name"] for h in vector_hits[0]]
                seeds = client.search(COLL, data=[qvec], limit=3, output_fields=["name", "kind"])
                seed_names = [h["entity"]["name"] for h in seeds[0]]
                graph_rows = sess.run(
                    f"MATCH (s:`{NODE_LABEL}` {{probe_tag: $tag}})-[p:`{REL_TYPE}`*1..2]-(n:`{NODE_LABEL}` {{probe_tag: $tag}}) "
                    "WHERE s.name IN $seeds "
                    "RETURN DISTINCT n.name AS name, n.kind AS kind, "
                    "[x IN p | startNode(x).name + ' -' + x.type + '-> ' + endNode(x).name] AS paths",
                    seeds=seed_names, tag=TAG,
                ).data()
                graph_names = sorted({r["name"] for r in graph_rows})
                paths = sorted({p for r in graph_rows for p in r["paths"]})
                answers[qid] = {
                    "question": qtext, "hop_type": hop_type, "expected": sorted(expected),
                    "vector_top5": vec_names,
                    "vector_hit": sorted(expected & set(vec_names)),
                    "vector_recall": round(len(expected & set(vec_names)) / len(expected), 3),
                    "graph_seeds": seed_names,
                    "graph_entities": graph_names,
                    "graph_paths": paths[:20],
                    "graph_hit": sorted(expected & set(graph_names)),
                    "graph_recall": round(len(expected & set(graph_names)) / len(expected), 3),
                }
                log(f"[{qid}] vector_recall={answers[qid]['vector_recall']} graph_recall={answers[qid]['graph_recall']} "
                    f"graph_entities={len(graph_names)} paths={len(paths)}")
            report["steps"]["answers"] = answers

            # Cleanup only tagged nodes
            sess.run(f"MATCH (n:`{NODE_LABEL}` {{probe_tag: $tag}}) DETACH DELETE n", tag=TAG)
            after_labels = sess.run("CALL db.labels() YIELD label RETURN label ORDER BY label").value()
            after_untagged = sum(
                sess.run(f"MATCH (n:`{lb}`) RETURN count(n) AS c").single()["c"]
                for lb in after_labels if lb != NODE_LABEL
            )
            remaining = sess.run(
                f"MATCH (n:`{NODE_LABEL}` {{probe_tag: $tag}}) RETURN count(n) AS c", tag=TAG
            ).single()["c"]
            report["steps"]["cleanup"] = {
                "tagged_nodes_remaining": remaining,
                "untagged_nodes_before": before_untagged,
                "untagged_nodes_after": after_untagged,
                "labels_before": before_labels, "labels_after": after_labels,
            }
            log(f"[cleanup] remaining={remaining} untagged={before_untagged}->{after_untagged}")
    except Exception as exc:
        report["status"] = "error"
        report["fatal"] = f"{type(exc).__name__}: {exc}"
        log(f"[fatal] {report['fatal']}")
    finally:
        if driver is not None:
            driver.close()
        try:
            if client.has_collection(COLL):
                client.drop_collection(COLL)
        except Exception:
            pass
        client.close()
        ans = report["steps"].get("answers", {})
        lines = ["# GraphRAG 四问对照（自造 26 实体小图谱）", "",
                 "| 问题 | 类型 | 纯向量 Top5 命中 | GraphRAG 命中 | 图实体数 | 图路径数 |",
                 "| --- | --- | --- | --- | ---: | ---: |"]
        for qid, v in ans.items():
            lines.append(f"| {qid} {v['question']} | {v['hop_type']} | "
                         f"{v['vector_recall']} ({','.join(v['vector_hit']) or '无'}) | "
                         f"{v['graph_recall']} ({','.join(v['graph_hit']) or '无'}) | "
                         f"{len(v['graph_entities'])} | {len(v['graph_paths'])} |")
        write_text(EVIDENCE / "answers.md", "\n".join(lines))
        write_text(EVIDENCE / "run.log", "\n".join(logs))
        write_json(EVIDENCE / "report.json", report)
        write_sha256sums(EVIDENCE)
    return 0 if report.get("status") == "done" else 1


if __name__ == "__main__":
    raise SystemExit(main())
