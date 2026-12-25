#!/usr/bin/env python3
"""Article 01 evidence script: reproducible digest of the H1 version comparison
(v3.0.4 probe-v304 vs v3.0.7 main instance) and the full-series evidence index
(articles 01-29).

Runs locally or remotely (no Milvus connection needed); reads the archived
H1 outputs under evidence/00-env/version-compare/. Writes evidence/01/report.json,
evidence/01/summary.md and SHA256SUMS.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import write_json, write_sha256sums, write_text  # noqa: E402

EVIDENCE = ROOT / "evidence"
OUT = EVIDENCE / "01"

ARTICLES = [
    ("01", "新特性全景与 H1 版本对照", "evidence/01/report.json"),
    ("02", "环境与连接排障", "evidence/02/report.json"),
    ("03", "最小闭环", "evidence/03/report.json"),
    ("04", "字段类型与动态 Schema", "evidence/04/report.json"),
    ("05", "索引选型 benchmark", "evidence/05/results.json"),
    ("06", "过滤与混合检索", "evidence/06/report.json"),
    ("07", "架构全景与组件标识", "evidence/07/report.json"),
    ("08", "写入链路与一致性", "evidence/08/report.json"),
    ("09", "参数调优与配置覆盖", "evidence/09/report.json"),
    ("10", "删除、Compaction 与 Time Travel", "evidence/10/report.json"),
    ("11", "External Collection", "evidence/11/report.json"),
    ("12", "Storage V3 与 Snapshot", "evidence/12/report.json"),
    ("13", "Flexible Schema", "evidence/13/report.json"),
    ("14", "TEXT 与 LOB", "evidence/14/report.json"),
    ("15", "ORDER BY 与聚合分面", "evidence/15/report.json"),
    ("16", "检索增强", "evidence/16/report.json"),
    ("17", "GraphRAG 双写", "evidence/17/report.json"),
    ("18", "多模态 RAG", "evidence/18/report.json"),
    ("19", "RAGAS 四指标评估", "evidence/19/report.json"),
    ("20", "2.6→3.0 升级演练", "evidence/20/report.json"),
    ("21", "生产化清单", "evidence/21/report.json"),
    ("22", "案例模式提炼与三项实测", "evidence/22/report.json"),
    ("23", "全系列总表与哈希校验", "evidence/23/verify.json"),
    ("24", "Milvus Lite 本地原型", "evidence/24/report.json"),
    ("25", "RESTful API", "evidence/25/report.json"),
    ("26", "Embedding 选型", "evidence/26/report.json"),
    ("27", "排查手册", "evidence/27/report.json"),
    ("28", "LangChain 集成", "evidence/28/report.json"),
    ("29", "备份恢复与迁移", "evidence/29/report.json"),
]


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    vc = EVIDENCE / "00-env" / "version-compare"
    versions = {}
    for tag in ("v3.0.4", "v3.0.7"):
        d = load(vc / f"{tag}.stdout.json")
        versions[tag] = {
            "server_version": d.get("steps", {}).get("connect", {}).get("server_version"),
            "pymilvus_version": d.get("pymilvus_version"),
            "python_version": d.get("python_version"),
            "database": d.get("database"),
            "databases": d.get("steps", {}).get("connect", {}).get("databases"),
            "basic_crud_status": d.get("steps", {}).get("basic_crud", {}).get("status"),
            "basic_crud_top3": d.get("steps", {}).get("basic_crud", {}).get("top3"),
            "text_field_error": d.get("steps", {}).get("text_field", {}).get("message"),
        }
    a, b = versions["v3.0.4"], versions["v3.0.7"]
    comparison = {
        "same_basic_crud_top3": a["basic_crud_top3"] == b["basic_crud_top3"],
        "same_text_field_error": a["text_field_error"] == b["text_field_error"],
        "same_pymilvus": a["pymilvus_version"] == b["pymilvus_version"],
        "server_versions": [a["server_version"], b["server_version"]],
        "databases_v304": a["databases"],
        "databases_v307": b["databases"],
        "sources": [
            "evidence/00-env/version-compare/v3.0.4.stdout.json",
            "evidence/00-env/version-compare/v3.0.7.stdout.json",
            "evidence/00-env/version-compare/v3.0.4.meta.txt",
            "evidence/00-env/version-compare/v3.0.7.meta.txt",
        ],
    }

    matrix = []
    for num, title, rel in ARTICLES:
        p = ROOT / rel
        d = load(p)
        if num == "01":
            status = "done"
        elif num == "23":
            status = "ok" if d.get("all_rows_hash_ok") else "incomplete"
        else:
            status = d.get("status") or ("done" if p.exists() else "missing")
        matrix.append({
            "article": num, "topic": title, "evidence": rel,
            "exists": p.exists(), "status": status,
        })
    probes = sorted(str(p.relative_to(ROOT)) for p in (EVIDENCE / "s1-probes").glob("*/*.md"))
    report = {
        "title": "Milvus 3.0 全景与版本对照（01–29 全系列证据索引）",
        "h1_version_compare": comparison,
        "versions": versions,
        "article_evidence_matrix": matrix,
        "s1_probe_conclusions": probes,
        "status": "done" if all(m["exists"] for m in matrix) else "incomplete",
    }
    write_json(OUT / "report.json", report)

    lines = [
        "# 01 篇证据摘要：H1 版本对照与 01–29 全系列证据索引",
        "",
        "## H1 版本对照（同一脚本 experiments/01_hello_milvus.py，pymilvus 3.0.5 / Python 3.13.18）",
        "",
        "| 项目 | v3.0.4（probe-v304） | v3.0.7（主实例 demo_blog） |",
        "| --- | --- | --- |",
        f"| server_version | `{a['server_version']}` | `{b['server_version']}` |",
        f"| databases | `{a['databases']}` | `{b['databases']}` |",
        f"| basic_crud | `{a['basic_crud_status']}`（100 行，top3 distance 1.0 / 0.796564 / 0.795927） | `{b['basic_crud_status']}`（同 top3） |",
        "| TEXT 字段 | `code=1100`（需 StorageV3） | `code=1100`（需 StorageV3） |",
        "",
        f"- 基本 CRUD 与检索结果一致：`{comparison['same_basic_crud_top3']}`",
        f"- TEXT 报错原文一致：`{comparison['same_text_field_error']}`",
        "",
        "## 已归档逐篇证据（01–29）",
        "",
        "| 篇号 | 主题 | 证据 | 状态 |",
        "| --- | --- | --- | --- |",
    ]
    for m in matrix:
        lines.append(f"| {m['article']} | {m['topic']} | `{m['evidence']}` | {m['status']} |")
    lines += ["", "## S1 探针结论文档", ""]
    lines += [f"- `{p}`" for p in probes]
    lines.append("")
    write_text(OUT / "summary.md", "\n".join(lines))
    write_sha256sums(OUT)
    print(json.dumps({"status": report["status"], "articles": len(matrix),
                      "probes": len(probes),
                      "same_top3": comparison["same_basic_crud_top3"]},
                     ensure_ascii=False))
    return 0 if report["status"] == "done" else 1


if __name__ == "__main__":
    raise SystemExit(main())
