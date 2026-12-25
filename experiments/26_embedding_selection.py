#!/usr/bin/env python3
"""Article 26: embedding selection on the same 20 Chinese passages (topic L3).

Run with /opt/envs/milvus-embed/bin/python and HF_ENDPOINT=https://hf-mirror.com.
Models: all-MiniLM-L6-v2 (cached), BAAI/bge-small-zh-v1.5, text-embedding-v3.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
import urllib.request
from pathlib import Path

os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.evidence import write_json, write_sha256sums, write_text  # noqa: E402

EVIDENCE = ROOT / "evidence" / "26"
URI = "http://127.0.0.1:19530"
DB = "demo_blog"
DASHSCOPE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1/embeddings"

DOCS = [
    (0, "storage", "Milvus 的 Storage V3 默认关闭 useLoonFFI，开启后文本字段落盘为 Parquet 文件。"),
    (1, "storage", "对象存储 MinIO 保存 segment 数据，清单 manifest 采用 Avro 格式进行版本管理。"),
    (2, "storage", "快照 snapshot 是某个时间点的只读视图，不等同于一份可回滚的独立备份。"),
    (3, "storage", "冷热分层把老数据放到磁盘索引，内存占用下降但延迟会有所上升。"),
    (4, "retrieval", "HNSW 图索引通过 ef 参数在召回率与查询延迟之间做权衡。"),
    (5, "retrieval", "BM25 全文检索需要 TEXT 字段与稀疏向量倒排索引配合使用。"),
    (6, "retrieval", "混合检索用 RRF 倒数排名融合，把稠密向量与稀疏向量的结果合并排序。"),
    (7, "retrieval", "range search 通过 radius 与 range_filter 控制距离范围召回指定区间。"),
    (8, "schema", "动态字段把额外标量存入 meta 隐藏列，适合字段经常变化的场景。"),
    (9, "schema", "Flexible Schema 支持在线新增可空字段，旧数据读取时返回空值。"),
    (10, "schema", "ARRAY 字段适合存标签列表，GEOMETRY 字段可以存点线面空间对象。"),
    (11, "schema", "主键选择自增 ID 可以减轻插入冲突，但不利于业务幂等重放。"),
    (12, "governance", "RBAC 开启鉴权后，未授权用户调用建表接口会返回 PERMISSION_DENIED。"),
    (13, "governance", "配额限流可以对 DDL 速率做保护，强制拒绝开关会返回 error code 9。"),
    (14, "governance", "健康检查访问 9091 端口的 healthz，指标同样由该端口暴露。"),
    (15, "governance", "备份恢复工具 milvus-backup 支持 snapshot 格式，恢复前要校验行数与主键。"),
    (16, "upgrade", "从 2.6 升级到 3.0 前要先读 release notes，并在临时实例演练数据核对。"),
    (17, "upgrade", "滚动升级期间新旧版本混跑，必须确认索引格式和协议是否向前兼容。"),
    (18, "upgrade", "回滚条件包括查询结果不一致、元数据异常或健康检查持续失败三种情况。"),
    (19, "upgrade", "升级完成后先验证基础查询，再开启 Storage V3 等新特性并复测延迟。"),
]

QUERIES = [
    ("HNSW 索引的 ef 参数如何平衡召回和延迟", [4]),
    ("文本字段和稀疏倒排索引做全文检索", [5]),
    ("开启鉴权后普通用户建表被拒绝", [12]),
    ("升级前为什么要在临时实例演练", [16]),
    ("快照和备份到底有什么区别", [2]),
]

BGE_QUERY_PREFIX = "为这个句子生成表示以用于检索相关文章："


def now_ms() -> float:
    return time.perf_counter() * 1000.0


def log(msg: str) -> None:
    print(msg, flush=True)


def load_api_key() -> str:
    key = os.getenv("DASHSCOPE_API_KEY", "").strip()
    if key:
        return key
    env = ROOT / ".env"
    if env.is_file():
        for line in env.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if s.startswith("DASHSCOPE_API_KEY="):
                return s.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def dashscope_embed(texts: list, api_key: str, dim: int = 1024) -> tuple:
    payload = {
        "model": "text-embedding-v3",
        "input": texts,
        "dimensions": dim,
        "encoding_format": "float",
    }
    req = urllib.request.Request(
        DASHSCOPE_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    t0 = now_ms()
    with urllib.request.urlopen(req, timeout=90) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    ms = round(now_ms() - t0, 2)
    items = sorted(body["data"], key=lambda x: x.get("index", 0))
    vecs = [item["embedding"] for item in items]
    return vecs, body.get("usage", {}), ms


def encode_local(model, texts: list, normalize: bool = True) -> tuple:
    t0 = now_ms()
    arr = model.encode(
        texts,
        normalize_embeddings=normalize,
        convert_to_numpy=True,
        show_progress_bar=False,
    )
    ms = round(now_ms() - t0, 2)
    return [v.tolist() for v in arr], ms


def eval_retrieval(client: MilvusClient, key: str, vectors: list, query_vecs: list, dim: int) -> dict:
    from pymilvus import DataType
    coll = f"demo_26_{key}"
    if client.has_collection(coll):
        client.drop_collection(coll)
    schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
    schema.add_field("id", DataType.INT64, is_primary=True)
    schema.add_field("vec", DataType.FLOAT_VECTOR, dim=dim)
    schema.add_field("text", DataType.VARCHAR, max_length=256)
    schema.add_field("category", DataType.VARCHAR, max_length=32)
    idx = client.prepare_index_params()
    idx.add_index(field_name="vec", index_type="FLAT", metric_type="COSINE")
    client.create_collection(coll, schema=schema, index_params=idx)
    rows = [
        {"id": DOCS[i][0], "vec": vectors[i], "text": DOCS[i][2], "category": DOCS[i][1]}
        for i in range(len(DOCS))
    ]
    client.insert(coll, rows)
    client.flush(coll)

    results = []
    for qi, (q, expected) in enumerate(QUERIES):
        res = client.search(coll, data=[query_vecs[qi]], anns_field="vec", limit=3,
                            output_fields=["text", "category"])
        hits = [
            {"id": int(h["id"]), "distance": round(float(h["distance"]), 4),
             "category": h["entity"]["category"]}
            for h in res[0]
        ]
        ids = [h["id"] for h in hits]
        results.append({
            "query": q,
            "expected": expected,
            "hits": hits,
            "hit_at_1": ids[0] in expected,
            "hit_at_3": any(i in expected for i in ids),
        })
    client.drop_collection(coll)
    hit1 = sum(1 for r in results if r["hit_at_1"])
    hit3 = sum(1 for r in results if r["hit_at_3"])
    return {
        "collection": coll,
        "dim": dim,
        "hit_at_1": f"{hit1}/{len(results)}",
        "hit_at_3": f"{hit3}/{len(results)}",
        "queries": results,
    }


def run_local(key, model_id, texts, query_texts, query_prefix=""):
    from sentence_transformers import SentenceTransformer
    t0 = now_ms()
    model = SentenceTransformer(model_id)
    load_ms = round(now_ms() - t0, 2)
    log(f"[{key}] loaded in {load_ms} ms")
    encode_local(model, texts[:2])
    runs = []
    vecs = None
    for _ in range(3):
        vecs, ms = encode_local(model, texts)
        runs.append(ms)
    qvecs = []
    qms = []
    for qt in query_texts:
        v, ms = encode_local(model, [query_prefix + qt])
        qvecs.append(v[0])
        qms.append(ms)
    return {
        "model_id": model_id,
        "dim": len(vecs[0]),
        "load_ms": load_ms,
        "encode_docs_ms_runs": runs,
        "encode_docs_ms_median": round(statistics.median(runs), 2),
        "encode_query_ms_median": round(statistics.median(qms), 2),
        "query_prefix": query_prefix,
        "vectors": vecs,
        "query_vectors": qvecs,
    }


def run_dashscope(api_key, texts, query_texts):
    t0 = now_ms()
    vecs = []
    usage_docs = {}
    for i in range(0, len(texts), 10):
        vs, usage, _ = dashscope_embed(texts[i:i + 10], api_key)
        vecs.extend(vs)
        usage_docs[f"batch_{i // 10}"] = usage
    docs_ms = round(now_ms() - t0, 2)
    qvecs = []
    qms = []
    usage_query = []
    for qt in query_texts:
        vs, usage, ms = dashscope_embed([qt], api_key)
        qvecs.append(vs[0])
        qms.append(ms)
        usage_query.append(usage)
    return {
        "model_id": "text-embedding-v3",
        "dim": len(vecs[0]),
        "encode_docs_ms_total": docs_ms,
        "encode_query_ms_median": round(statistics.median(qms), 2),
        "usage_docs": usage_docs,
        "usage_query": usage_query,
        "query_prefix": "",
        "vectors": vecs,
        "query_vectors": qvecs,
    }


def stage_embed() -> int:
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    api_key = load_api_key()
    texts = [d[2] for d in DOCS]
    query_texts = [q[0] for q in QUERIES]
    emb = {"docs": len(DOCS), "queries": len(QUERIES), "models": {}}
    emb["models"]["minilm"] = run_local(
        "minilm", "sentence-transformers/all-MiniLM-L6-v2", texts, query_texts
    )
    emb["models"]["bge_small_zh"] = run_local(
        "bge_small_zh", "BAAI/bge-small-zh-v1.5", texts, query_texts, BGE_QUERY_PREFIX
    )
    if not api_key:
        emb["models"]["dashscope_v3"] = {"error": "missing DASHSCOPE_API_KEY"}
    else:
        emb["models"]["dashscope_v3"] = run_dashscope(api_key, texts, query_texts)
    write_json(EVIDENCE / "embeddings.json", emb)
    log("[26] embeddings written")
    return 0


def stage_search() -> int:
    from pymilvus import DataType, MilvusClient  # noqa: F401
    emb = json.loads((EVIDENCE / "embeddings.json").read_text(encoding="utf-8"))
    client = MilvusClient(uri=URI, db_name=DB)
    report = {"docs": emb["docs"], "queries": emb["queries"], "models": {}, "notes": []}
    for key, m in emb["models"].items():
        if "error" in m:
            report["models"][key] = m
            continue
        out = {k: v for k, v in m.items() if k not in ("vectors", "query_vectors")}
        out["retrieval"] = eval_retrieval(client, key, m["vectors"], m["query_vectors"], m["dim"])
        report["models"][key] = out
    report["notes"].append(
        "BGE-M3 (2.27GB) not downloaded: disk free ~7.4GB and mirror speed ~1MB/s; used BAAI/bge-small-zh-v1.5 (95MB) instead."
    )
    report["cleanup"] = {
        "collections_left": [c for c in client.list_collections() if c.startswith("demo_26_")]
    }
    write_json(EVIDENCE / "report.json", report)
    write_summary(report)
    log("[26] search stage done")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=["embed", "search"], required=True)
    args = ap.parse_args()
    if args.stage == "embed":
        return stage_embed()
    return stage_search()


def write_summary(report: dict) -> None:
    lines = [
        "# 26 篇证据摘要：三种 Embedding 选型实测",
        "",
        "| 模型 | 维度 | 加载 ms | 批量编码 20 条 ms | 单条查询 ms | Hit@1 | Hit@3 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for key, m in report["models"].items():
        if "error" in m:
            lines.append(f"| {key} | - | - | - | - | - | {m['error']} |")
            continue
        docs_ms = m.get("encode_docs_ms_median", m.get("encode_docs_ms_total"))
        r = m["retrieval"]
        lines.append(
            f"| `{m['model_id']}` | {m['dim']} | {m.get('load_ms', '-')} | {docs_ms} | "
            f"{m['encode_query_ms_median']} | {r['hit_at_1']} | {r['hit_at_3']} |"
        )
    lines.append("")
    for key, m in report["models"].items():
        if "error" in m:
            continue
        lines.append(f"## {key}")
        for q in m["retrieval"]["queries"]:
            ids = [h["id"] for h in q["hits"]]
            lines.append(
                f"- 查询「{q['query']}」期望 {q['expected']}，Top3 ID {ids}，"
                f"Hit@1={q['hit_at_1']}，Hit@3={q['hit_at_3']}"
            )
        lines.append("")
    lines.append(f"- 清理后残留集合：{report['cleanup']['collections_left']}")
    lines.append(f"- 边界说明：{report['notes']}")
    write_text(EVIDENCE / "summary.md", "\n".join(lines))


if __name__ == "__main__":
    raise SystemExit(main())
