#!/usr/bin/env python3
"""Article 22 evidence script: three reusable case patterns (anonymised).

Runs on temporary instance tag ``cfg`` with Storage V3 enabled (port 29530):
  /opt/envs/milvus/bin/python experiments/22_case_patterns.py

Validates three patterns distilled from public sharing materials (2024-2025):
  A. TEXT_MATCH exact filter + BM25 sparse ranking
  B. tenant permission filter pushed down before ANN
  C. group_by_field deduplication + SearchAggregation facets

All data is self-made; no company names appear anywhere in this script or its
evidence outputs (D3 anonymisation).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pymilvus import DataType, Function, FunctionType  # noqa: E402
from pymilvus.client.search_aggregation import SearchAggregation  # noqa: E402

from app import get_client, write_json, write_sha256sums, write_text  # noqa: E402

EVIDENCE = ROOT / "evidence" / "22"
URI = "http://127.0.0.1:29530"
COLL = "demo_22_patterns"
DIM = 8
QUERY_VEC = [0.1] * DIM

TITLES = [
    (0, "BM25 稀疏向量与关键词精确匹配", "t_alpha", "d1"),
    (1, "HNSW 索引参数调优与召回率", "t_alpha", "d2"),
    (2, "权限过滤表达式前置 ANN", "t_alpha", "d1"),
    (3, "BM25 混合检索与 RRF 融合", "t_beta", "d2"),
    (4, "聚合去重与分面统计", "t_beta", "d3"),
    (5, "量化索引与高并发低延迟", "t_beta", "d3"),
    (6, "CDC 实时写入与秒级可见", "t_gamma", "d4"),
    (7, "BM25 稀疏索引与 TEXT_MATCH 过滤", "t_gamma", "d4"),
    (8, "多模态向量与标量过滤", "t_gamma", "d5"),
    (9, "每日全量重建与别名原子切换", "t_alpha", "d5"),
    (10, "Mmap 与分层索引成本控制", "t_beta", "d1"),
    (11, "filtered search 权限编译与缓存", "t_gamma", "d2"),
]


def make_rows() -> list[dict]:
    return [
        {
            "id": i,
            "vec": [float((i * 5 + j) % 13) / 13 for j in range(DIM)],
            "title": title,
            "tenant": tenant,
            "doc": doc,
        }
        for i, title, tenant, doc in TITLES
    ]


def main() -> None:
    client = get_client(uri=URI, db_name="")
    report: dict = {
        "article": 22,
        "instance_tag": "cfg",
        "server_version": client.get_server_version(),
        "source_note": "来源：公开分享资料（数据截至 2024–2025），非本系列实测；实验数据全自造",
        "steps": {},
    }
    if client.has_collection(COLL):
        client.drop_collection(COLL)
    schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
    schema.add_field("id", DataType.INT64, is_primary=True)
    schema.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
    schema.add_field("title", DataType.VARCHAR, max_length=128, enable_analyzer=True, enable_match=True)
    schema.add_field("tenant", DataType.VARCHAR, max_length=32)
    schema.add_field("doc", DataType.VARCHAR, max_length=32)
    schema.add_field("sparse", DataType.SPARSE_FLOAT_VECTOR)
    schema.add_function(Function(
        name="bm25", function_type=FunctionType.BM25,
        input_field_names=["title"], output_field_names=["sparse"],
    ))
    idx = client.prepare_index_params()
    idx.add_index(field_name="vec", index_type="AUTOINDEX", metric_type="COSINE")
    idx.add_index(field_name="sparse", index_type="SPARSE_INVERTED_INDEX", metric_type="BM25")
    client.create_collection(COLL, schema=schema, index_params=idx)
    client.insert(COLL, make_rows())
    client.flush(COLL)
    client.load_collection(COLL)

    # Pattern A: exact keyword filter + BM25 sparse ranking
    text_match = client.query(
        COLL, filter='TEXT_MATCH(title, "BM25")',
        output_fields=["id", "title", "tenant"], limit=20,
    )
    bm25_hits = client.search(
        COLL, data=["BM25"], anns_field="sparse", limit=5,
        output_fields=["title", "tenant"],
    )
    bm25_filtered = client.search(
        COLL, data=["BM25"], anns_field="sparse", limit=5,
        filter='TEXT_MATCH(title, "BM25")', output_fields=["title", "tenant"],
    )
    report["steps"]["pattern_a"] = {
        "description": "TEXT_MATCH 精确过滤 + BM25 稀疏排序",
        "text_match_ids": sorted(int(r["id"]) for r in text_match),
        "text_match_titles": [r["title"] for r in text_match],
        "bm25_top5_ids": [h["id"] for h in bm25_hits[0]],
        "bm25_top5_titles": [h["entity"]["title"] for h in bm25_hits[0]],
        "bm25_with_text_match_ids": [h["id"] for h in bm25_filtered[0]],
    }

    # Pattern B: tenant permission filter pushed down before ANN
    unfiltered = client.search(
        COLL, data=[QUERY_VEC], anns_field="vec", limit=5, output_fields=["tenant"],
    )
    filtered = client.search(
        COLL, data=[QUERY_VEC], anns_field="vec", limit=5,
        filter='tenant == "t_alpha"', output_fields=["tenant", "doc"],
    )
    compound = client.search(
        COLL, data=[QUERY_VEC], anns_field="vec", limit=10,
        filter='tenant == "t_alpha" and doc in ["d1", "d2"]', output_fields=["tenant", "doc"],
    )
    def tenants(hits):
        return [h["entity"]["tenant"] for h in hits[0]]
    report["steps"]["pattern_b"] = {
        "description": "权限过滤前置 ANN（filtered search）",
        "unfiltered_top5_tenants": tenants(unfiltered),
        "tenant_filter_top5": [(h["id"], h["entity"]["tenant"]) for h in filtered[0]],
        "all_hits_authorized": all(h["entity"]["tenant"] == "t_alpha" for h in filtered[0]),
        "compound_filter_ids": [h["id"] for h in compound[0]],
        "compound_all_authorized": all(
            h["entity"]["tenant"] == "t_alpha" and h["entity"]["doc"] in ("d1", "d2")
            for h in compound[0]
        ),
    }

    # Pattern C: group_by_field dedup + SearchAggregation facet
    grouped = client.search(
        COLL, data=[QUERY_VEC], anns_field="vec", limit=20,
        group_by_field="doc", strict_group_size=True, output_fields=["doc", "tenant"],
    )
    grouped_docs = [h["entity"]["doc"] for h in grouped[0]]
    agg = SearchAggregation(
        fields=["tenant"], size=10,
        metrics={"cnt": {"count": "*"}},
        order=[{"cnt": "desc"}],
    )
    agg_res = client.search(
        COLL, data=[QUERY_VEC], anns_field="vec", limit=20, output_fields=[],
        search_aggregation=agg,
    )
    raw_buckets = getattr(agg_res, "agg_buckets", []) or []
    bucket_list = raw_buckets[0] if raw_buckets and isinstance(raw_buckets[0], list) else raw_buckets
    buckets = [str(b) for b in bucket_list]
    report["steps"]["pattern_c"] = {
        "description": "group_by_field 聚合去重 + SearchAggregation 分面",
        "group_by_field": "doc",
        "grouped_hit_count": len(grouped[0]),
        "grouped_docs": grouped_docs,
        "distinct_docs": len(set(grouped_docs)),
        "agg_buckets": buckets,
    }

    write_json(EVIDENCE / "report.json", report)
    a, b, c = report["steps"]["pattern_a"], report["steps"]["pattern_b"], report["steps"]["pattern_c"]
    lines = [
        "# 22 篇证据摘要：三项关键案例模式实测",
        "",
        f"- 来源标注：{report['source_note']}。",
        f"- 实例：`probe-cfg`（v3.0.7 + Storage V3，端口 29530），集合 `demo_22_patterns`，12 行自造数据，3 个租户、5 个文档。",
        f"- 模式 A（精确关键词 + BM25）：`TEXT_MATCH(title, \"BM25\")` 命中 `{a['text_match_ids']}`；BM25 Top5 `{a['bm25_top5_ids']}`；两者叠加 `{a['bm25_with_text_match_ids']}`。",
        f"- 模式 B（权限过滤前置）：未过滤 Top5 租户 `{b['unfiltered_top5_tenants']}`；`tenant == \"t_alpha\"` 后 `{b['tenant_filter_top5']}`；全部授权 `{b['all_hits_authorized']}`；复合表达式全部授权 `{b['compound_all_authorized']}`。",
        f"- 模式 C（聚合去重）：`group_by_field=\"doc\"` 得到 `{c['grouped_hit_count']}` 组 `{c['grouped_docs']}`（去重后 {c['distinct_docs']} 个 doc）；`SearchAggregation` 租户分面 `{c['agg_buckets']}`。",
        "",
        "## 复算命令",
        "",
        "```bash",
        "bash scripts/probe_instance.sh up cfg v3.0.7   # user.yaml: common.storage.useLoonFFI: true, chmod 644",
        "/opt/envs/milvus/bin/python experiments/22_case_patterns.py",
        "```",
    ]
    write_text(EVIDENCE / "summary.md", "\n".join(lines))
    write_sha256sums(EVIDENCE)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
