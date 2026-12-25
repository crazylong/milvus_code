#!/usr/bin/env python3
"""Article 23 evidence script: reproducible full-series table + hash verification.

Runs locally or remotely with Python 3 standard library only (no Milvus needed):
  python3 experiments/23_summary_table.py

Scans evidence/01..22/SHA256SUMS, verifies every listed file's SHA256, and
emits evidence/23/summary-table.csv, summary-table.md, verify.json, SHA256SUMS.

Every row in the table is a (version, params, result, evidence path) tuple that
can be recomputed from the archived raw output.
"""

from __future__ import annotations

import csv
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import write_json, write_sha256sums, write_text  # noqa: E402

EVIDENCE = ROOT / "evidence"
OUT = EVIDENCE / "23"
BASELINE = "v3.0.7 / PyMilvus 3.0.5 / Python 3.13.18"

# article, topic, version, params, result, evidence file (relative to repo root)
ROWS: list[tuple[str, str, str, str, str, str]] = [
    ("01", "新特性全景与 H1 版本对照", "v3.0.4 vs v3.0.7",
     "同一脚本 01_hello_milvus.py；100 行/128 维",
     "基本 CRUD/search Top3 一致（1.0/0.796564/0.795927）；TEXT 两版均 code=1100 需 Storage V3",
     "evidence/01/report.json"),
    ("02", "环境搭建与连接排障", BASELINE,
     "三容器 Compose：19530 gRPC / 9091 健康 / 2379 etcd / 9000 MinIO / 3034 Attu",
     "healthz=OK；Attu 401 不抓截图；pymilvus 3.0.5 连接与 freeze 归档",
     "evidence/02/report.json"),
    ("03", "最小闭环", BASELINE,
     "1000 行/128 维/AUTOINDEX+COSINE；5 批各 200 行",
     "建表 1570.71 ms、flush 1513.11 ms、ANN 5.22 ms、delete 2.79 ms",
     "evidence/03/report.json"),
    ("04", "字段类型与动态 Schema", BASELINE,
     "JSON/ARRAY/BOOL/FLOAT 可空与默认；dynamic=True；TEXT 边界",
     "动态字段读写通过；显式 Schema 未声明键 DataNotMatchException；TEXT code=1100",
     "evidence/04/report.json"),
    ("05", "向量索引选型实测", BASELINE,
     "FLAT/IVF_FLAT/HNSW/AUTOINDEX；1000–100000 行/128 维",
     "召回—延迟曲线与 nlist/nprobe、M/ef 扫描表入 evidence/05/sweep-table.md",
     "evidence/05/results.json"),
    ("06", "过滤与混合检索", BASELINE,
     "filter / radius+range_filter / BM25Function / RRF vs Weighted / partition_key",
     "BM25 与稠密 Top5 不同；TEXT_MATCH 需 enable_match；分区与 partition_key 对照",
     "evidence/06/report.json"),
    ("07", "架构组件标识实测", BASELINE,
     "docker ps + 日志 --tail 60000 的 [module=...] + /metrics 前缀",
     "streamingcoord=1676、proxy=485、querynode=367、mixcoord=277；metrics 18648 行",
     "evidence/07/module-summary.md"),
    ("08", "写入链路与一致性", BASELINE,
     "A/B 两批各 200 行；四档 consistency_level",
     "未 flush 时 stats.row_count=0/200 但四档均可见 200 行；flush 后 200/400；release/load 后 B 仍 200",
     "evidence/08/consistency-table.md"),
    ("09", "参数调优与配置覆盖", "v3.0.7 + probe-cfg",
     "user.yaml 覆盖 common.storage.useLoonFFI: true；重启前后对照",
     "TEXT 建表 code=1100 → ok；RSS 463282176 → 458129408；主实例 milvus.yaml 1855 行只读摘录",
     "evidence/09/override-comparison.md"),
    ("10", "删除、Compaction 与 Time Travel", "v3.0.7 + probe-cfg（默认配置）",
     "600 行主时间线 + 10 行最小对照；delete → flush → release/load",
     "delete_immediate query 仍 600、after_flush 400；10 行对照 id=0 刚删仍命中、flush 后消失；time_travel 被 SDK 忽略",
     "evidence/10/timeline.md"),
    ("11", "External Collection 实战", "v3.0.7 + Storage V3",
     "MinIO Parquet；extfs cloud_provider=minio / endpoint_url / region / AK-SK",
     "refresh → 轮询 RefreshCompleted → release+load 后 5→7 行；insert 被拒（只读）",
     "evidence/11/report.json"),
    ("12", "Storage V3 与 Snapshot", "v3.0.7 + Storage V3",
     "useLoonFFI: true；MinIO 对象树；create/list/describe/pin/restore/drop",
     "MinIO 见 _data/*.parquet、_metadata/manifest-1.avro；restore 恢复 [0..9]，5s 后 snapshot 对象 0",
     "evidence/12/report.json"),
    ("13", "Flexible Schema 实战", BASELINE,
     "add_field（普通/可空带默认）、回填、drop_field",
     "在线加字段与回填通过；旧字段 drop 后查询字段列表同步更新",
     "evidence/13/report.json"),
    ("14", "TEXT 与 LOB 混合存储", "v3.0.7 + Storage V3",
     "100/1000/60000/65000/70000 字符 5 档；两阶段检索",
     "70000 字符跨 64 KiB 内联阈值原样读回；TEXT 不支持用户自建标量索引",
     "evidence/14/report.json"),
    ("15", "ORDER BY 与聚合分面", BASELINE,
     "order_by_fields 字典列表；group_by_field；SearchAggregation；下推对照",
     "order_by 字符串被忽略；pushdown_payload_bytes=49 vs client=956；same_top10=false；P50 7.299 vs 7.297 ms",
     "evidence/15/summary.md"),
    ("16", "检索增强实测", BASELINE,
     "FunctionChainStage.L2_RERANK；StructArray；EmbList；FAISS_PASSTHROUGH",
     "L2_RERANK 将 [0..4] 重排为 [4..0]；EmbList 须先建 emb_list[emb] 索引；FAISS_PASSTHROUGH code=1100",
     "evidence/16/summary.md"),
    ("17", "GraphRAG 双写", "v3.0.7 + Neo4j 5.26",
     "26 实体 + 4 社区摘要；独立 label 与 probe_tag=milvus-blog-s4-20261224",
     "四问纯向量命中全 0，GraphRAG 命中 1.0/1.0/0.667/0.667；清理后残留 0、既有 1458 节点不变",
     "evidence/17/answers.md"),
    ("18", "多模态 RAG 实战", "v3.0.7 + qwen3-vl-embedding",
     "7 档维度探测；主实验 1024 维；三向量字段；RRF/Weighted 权重对比",
     "文搜图 Top1 blue_lake(1.0)、图搜文 Top1 green_mountain(1.0)；21 次调用 total_tokens=733",
     "evidence/18/summary.md"),
    ("19", "RAGAS 四指标评估", "v3.0.7 + RAGAS 0.4.4 + qwen-plus",
     "15 片段/20 题；top_k=3；固定 prompt ragas-s4-v1；temperature=0",
     "纯向量 0.975/1.0/0.9233/0.7518；混合 RRF 0.975/1.0/0.9333/0.733；差值 0/0/+0.01/-0.0188",
     "evidence/19/metrics-compare.csv"),
    ("20", "2.6 → 3.0 升级演练", "v2.6.17 → v3.0.7",
     "probe-upgrade26 同卷换镜像；20 行/AUTOINDEX/COSINE；固定查询向量",
     "count(*)=20、ID [0..19]、Top3 ID 1/12/8 一致；距离最大差 6e-8；Storage V3 未自动开启",
     "evidence/20/report.json"),
    ("21", "生产化清单", "v3.0.7 + probe-rbac",
     "authorizationEnabled=true；forceDenyAllDDL=true；/healthz /metrics；Snapshot 恢复",
     "无凭据 code=2；demo_writer Search ok/CreateCollection PERMISSION_DENIED；DDL 限流 code=9；恢复 [0..7]",
     "evidence/21/report.json"),
    ("22", "案例模式提炼与三项实测", "v3.0.7 + Storage V3 + probe-cfg",
     "TEXT_MATCH+BM25；tenant 过滤；group_by_field + SearchAggregation",
     "TEXT_MATCH/BM25 均命中 [0,3,7]；权限过滤全部授权；12 行按 doc 去重为 5 组",
     "evidence/22/report.json"),
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_sums(directory: Path) -> dict:
    sums = directory / "SHA256SUMS"
    if not sums.exists():
        return {"ok": False, "error": "SHA256SUMS missing", "checked": 0, "failed": []}
    failed = []
    checked = 0
    for line in sums.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        expected, rel = line.split("  ", 1)
        target = directory / rel
        checked += 1
        if not target.exists() or sha256_file(target) != expected:
            failed.append(rel)
    return {"ok": not failed, "checked": checked, "failed": failed}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    summaries = {}
    for n in range(1, 23):
        d = EVIDENCE / f"{n:02d}"
        summaries[f"{n:02d}"] = verify_sums(d)

    table = []
    for article, topic, version, params, result, ev in ROWS:
        ev_path = ROOT / ev
        dir_name = ev.split("/")[1]
        exists = ev_path.exists()
        dir_ok = summaries.get(dir_name, {}).get("ok", False)
        table.append({
            "article": article,
            "topic": topic,
            "version": version,
            "params": params,
            "result": result,
            "evidence": ev,
            "hash_ok": bool(exists and dir_ok),
        })

    with open(OUT / "summary-table.csv", "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(table[0].keys()))
        writer.writeheader()
        writer.writerows(table)

    md = [
        "# 全系列「版本—参数—结果」可复算总表（01–22）",
        "",
        f"基线：{BASELINE}；核对日期 2026-12-24。每行 `evidence/NN/` 目录的 `SHA256SUMS` 均已逐文件校验。",
        "",
        "| 篇号 | 主题 | 版本/实例 | 关键参数 | 实测结果 | 证据 | 哈希 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in table:
        md.append(
            f"| {r['article']} | {r['topic']} | {r['version']} | {r['params']} | "
            f"{r['result']} | `{r['evidence']}` | {'OK' if r['hash_ok'] else 'FAIL'} |"
        )
    write_text(OUT / "summary-table.md", "\n".join(md))

    verify = {
        "articles": len(table),
        "all_rows_hash_ok": all(r["hash_ok"] for r in table),
        "evidence_dir_checks": summaries,
        "total_files_checked": sum(v.get("checked", 0) for v in summaries.values()),
        "total_failed": sum(len(v.get("failed", [])) for v in summaries.values()),
    }
    write_json(OUT / "verify.json", verify)
    write_sha256sums(OUT)
    print(json.dumps({
        "articles": verify["articles"],
        "all_rows_hash_ok": verify["all_rows_hash_ok"],
        "total_files_checked": verify["total_files_checked"],
        "total_failed": verify["total_failed"],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
