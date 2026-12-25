#!/usr/bin/env python3
"""Article 28: LangChain Milvus integration (topic key L5)."""

from __future__ import annotations

import importlib.metadata as md
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from langchain_core.embeddings import Embeddings  # noqa: E402
from langchain_milvus import Milvus  # noqa: E402
from pymilvus import MilvusClient  # noqa: E402

from app.data import make_docs  # noqa: E402
from app.evidence import write_json, write_sha256sums, write_text  # noqa: E402

EVIDENCE = ROOT / "evidence" / "28"
URI = "http://127.0.0.1:19530"
DB = "demo_blog"
COLL = "demo_28_lc"
DASHSCOPE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"

DOCS = [
    ("Milvus 的 Storage V3 默认关闭 useLoonFFI，开启后文本字段以 Parquet 落盘。", "storage", 0.91),
    ("快照是某个时间点的只读视图，不能替代独立备份。", "storage", 0.82),
    ("HNSW 索引用 ef 参数平衡召回率与查询延迟。", "retrieval", 0.88),
    ("BM25 全文检索依赖 TEXT 字段与稀疏倒排索引。", "retrieval", 0.76),
    ("动态字段把额外标量存入 meta 隐藏列，适合频繁变更的场景。", "schema", 0.69),
    ("Flexible Schema 支持在线新增可空字段并回填。", "schema", 0.73),
    ("开启 RBAC 后未授权用户建表会返回 PERMISSION_DENIED。", "governance", 0.84),
    ("quotaAndLimits 可以保护集群，forceDenyAllDDL 会返回 code=9。", "governance", 0.79),
    ("从 2.6 升级到 3.0 前应在临时实例演练数据核对。", "upgrade", 0.86),
    ("升级完成后先验证基础查询，再开启 Storage V3 并复测延迟。", "upgrade", 0.77),
]
QUERY = "开启鉴权后普通用户建表会怎样"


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


class DashScopeEmbeddings(Embeddings):
    def __init__(self, api_key: str, model: str = "text-embedding-v3", dimensions: int = 1024):
        from openai import OpenAI
        self.client = OpenAI(api_key=api_key, base_url=DASHSCOPE_URL)
        self.model = model
        self.dimensions = dimensions
        self.calls = 0
        self.tokens = 0

    def _embed(self, texts):
        resp = self.client.embeddings.create(
            model=self.model, input=list(texts), dimensions=self.dimensions
        )
        self.calls += 1
        if getattr(resp, "usage", None) is not None:
            self.tokens += int(getattr(resp.usage, "total_tokens", 0) or 0)
        data = sorted(resp.data, key=lambda x: x.index)
        return [d.embedding for d in data]

    def embed_documents(self, texts):
        return self._embed(texts)

    def embed_query(self, text):
        return self._embed([text])[0]


def main() -> int:
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    api_key = load_api_key()
    report: dict = {"versions": {}, "steps": {}}
    for pkg in ("langchain", "langchain-core", "langchain-milvus", "pymilvus", "openai"):
        try:
            report["versions"][pkg] = md.version(pkg)
        except Exception:  # noqa: BLE001
            report["versions"][pkg] = "unknown"

    emb = DashScopeEmbeddings(api_key)
    texts = [d[0] for d in DOCS]
    metadatas = [{"category": d[1], "score": d[2]} for d in DOCS]

    t0 = now_ms()
    vs = Milvus(
        embedding_function=emb,
        collection_name=COLL,
        connection_args={"uri": URI, "db_name": DB},
        index_params={"index_type": "FLAT", "metric_type": "COSINE"},
        drop_old=True,
        auto_id=False,
    )
    ids = vs.add_texts(texts, metadatas=metadatas)
    report["steps"]["add_texts"] = {
        "count": len(ids),
        "elapsed_ms": round(now_ms() - t0, 2),
        "ids_head": [str(x)[:28] for x in ids[:3]],
        "embed_calls": emb.calls,
        "tokens": emb.tokens,
    }

    client = MilvusClient(uri=URI, db_name=DB)
    desc = client.describe_collection(COLL)
    indexes = {}
    for name in client.list_indexes(COLL):
        info = client.describe_index(COLL, name)
        indexes[name] = {k: info.get(k) for k in ("index_type", "metric_type", "field_name", "nlist")}
    report["steps"]["schema"] = {
        "fields": [f["name"] for f in desc["fields"]],
        "indexes": indexes,
        "row_count": client.query(COLL, filter="pk >= 0", output_fields=["count(*)"])[0]["count(*)"],
    }
    log(f"[28] schema={report['steps']['schema']}")

    c0 = emb.calls
    t0 = now_ms()
    hits = vs.similarity_search_with_score(QUERY, k=3)
    lc_hits = [
        {"text": doc.page_content, "metadata": doc.metadata, "score": round(float(score), 6)}
        for doc, score in hits
    ]
    report["steps"]["similarity_search"] = {
        "query": QUERY,
        "k": 3,
        "elapsed_ms": round(now_ms() - t0, 2),
        "embed_calls_delta": emb.calls - c0,
        "hits": lc_hits,
    }

    c0 = emb.calls
    t0 = now_ms()
    ret_docs = vs.as_retriever(search_kwargs={"k": 2}).invoke(QUERY)
    report["steps"]["retriever"] = {
        "k": 2,
        "elapsed_ms": round(now_ms() - t0, 2),
        "embed_calls_delta": emb.calls - c0,
        "texts": [d.page_content for d in ret_docs],
        "categories": [d.metadata.get("category") for d in ret_docs],
    }

    expr_attempts = []
    expr_ok = None
    for expr in ('category == "storage"', 'metadata["category"] == "storage"'):
        try:
            t0 = now_ms()
            fdocs = vs.similarity_search(QUERY, k=3, expr=expr)
            expr_attempts.append({
                "expr": expr,
                "status": "ok",
                "elapsed_ms": round(now_ms() - t0, 2),
                "categories": [d.metadata.get("category") for d in fdocs],
                "texts": [d.page_content for d in fdocs],
            })
            expr_ok = expr
            break
        except Exception as exc:  # noqa: BLE001
            expr_attempts.append({"expr": expr, "status": "error", "error": str(exc)[:300]})
    report["steps"]["expr_filter"] = {"used_expr": expr_ok, "attempts": expr_attempts}

    qvec = emb.embed_query(QUERY)
    res = client.search(COLL, data=[qvec], anns_field="vector", limit=3,
                        output_fields=["text", "category"])
    native_texts = [h["entity"]["text"] for h in res[0]]
    lc_texts = [h["text"] for h in lc_hits]
    report["steps"]["native_compare"] = {
        "native_top3": [{"pk": str(h["pk"]), "text": h["entity"]["text"],
                         "category": h["entity"]["category"],
                         "distance": round(float(h["distance"]), 6)} for h in res[0]],
        "lc_top3_texts": lc_texts,
        "texts_equal": native_texts == lc_texts,
        "embed_calls_total": emb.calls,
        "tokens_total": emb.tokens,
    }

    client.drop_collection(COLL)
    report["cleanup"] = {"collections_left": [c for c in client.list_collections() if c.startswith("demo_28_")]}
    write_json(EVIDENCE / "report.json", report)
    write_summary(report)
    log("[28] done")
    return 0


def write_summary(report: dict) -> None:
    st = report["steps"]
    lines = []
    lines.append("# 28 evidence: LangChain Milvus integration")
    lines.append("")
    lines.append("- versions: " + json.dumps(report["versions"], ensure_ascii=False))
    lines.append("- add_texts: " + json.dumps(st["add_texts"], ensure_ascii=False))
    lines.append("- schema: " + json.dumps(st["schema"], ensure_ascii=False))
    lines.append("")
    lines.append("## similarity_search_with_score (k=3)")
    for h in st["similarity_search"]["hits"]:
        lines.append("- score " + str(h["score"]) + " | " + str(h["metadata"]) + " | " + h["text"])
    lines.append("")
    lines.append("## retriever (k=2)")
    lines.append("- " + json.dumps(st["retriever"], ensure_ascii=False))
    lines.append("")
    lines.append("## expr filter")
    lines.append("- used: " + str(st["expr_filter"]["used_expr"]))
    for a in st["expr_filter"]["attempts"]:
        lines.append("- " + json.dumps(a, ensure_ascii=False))
    lines.append("")
    lines.append("## native compare")
    lines.append("- " + json.dumps(st["native_compare"], ensure_ascii=False))
    lines.append("- cleanup: " + json.dumps(report["cleanup"], ensure_ascii=False))
    write_text(EVIDENCE / "summary.md", "\n".join(lines))


if __name__ == "__main__":
    raise SystemExit(main())
