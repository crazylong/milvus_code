#!/usr/bin/env python3
"""Article 19 evidence script: RAGAS evaluation of pure-vector vs hybrid RRF (S4).

Self-authored 15 Milvus knowledge snippets and 20 Q/A pairs (no external case
materials). Same fixed generator prompt (qwen-plus, temperature=0) and fixed judge
(RAGAS 0.4.4 + qwen-plus + DashScopeEmbeddings) for both retrieval pipelines.
Outputs raw metrics JSON/CSV, dataset JSON, and a comparison report. Credentials
are read from settings and never printed or written to evidence.
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from datasets import Dataset  # noqa: E402
from langchain_core.embeddings import Embeddings  # noqa: E402
from langchain_openai import ChatOpenAI  # noqa: E402
from openai import OpenAI  # noqa: E402
from pymilvus import AnnSearchRequest, DataType, Function, FunctionType, RRFRanker  # noqa: E402
from pymilvus.milvus_client.index import IndexParams  # noqa: E402
from ragas import evaluate  # noqa: E402
from ragas.metrics import answer_relevancy, context_precision, context_recall, faithfulness  # noqa: E402

from app import get_client, get_settings, write_json, write_sha256sums, write_text  # noqa: E402

EVIDENCE = ROOT / "evidence" / "19"
COLL = "demo_19_ragas"
DIM = 1024
EMB_MODEL = "text-embedding-v3"
JUDGE_MODEL = "qwen-plus"
PROMPT_VERSION = "ragas-s4-v1"
TOP_K = 3

DOCS = [
    ("D01", "索引选型", "10 万条 128 维向量实测中，FLAT 的 P50 检索约 102.49 ms，AUTOINDEX/HNSW/IVF_FLAT 约 6–7 ms；中小规模优先 AUTOINDEX，追求精确召回可用 FLAT。"),
    ("D02", "过滤检索", "Milvus 的 filter 表达式在向量检索时做标量过滤；当候选不足时可能返回少于 limit 的结果，可配合分区或分区键缩小扫描范围。"),
    ("D03", "混合检索", "hybrid_search 接受多路 AnnSearchRequest 与 RRFRanker(k=60) 或 WeightedRanker；RRF 按倒数排名融合，不依赖各路原始分数尺度。"),
    ("D04", "BM25 稀疏向量", "建表时声明 FunctionType.BM25 将 VARCHAR 文本映射到 SPARSE_FLOAT_VECTOR，文本字段需开启 enable_analyzer，稀疏向量索引使用 SPARSE_INVERTED_INDEX 与 metric_type=BM25。"),
    ("D05", "写入可见性", "单机 standalone 上 Strong、Bounded、Session、Eventually 四档一致性在 insert 后均可立即查到写入；stats.row_count 反映已写入行数，不扣除删除。"),
    ("D06", "删除与 Compaction", "delete 写 delta log，flush 后查询视图收敛到 400 行；client.compact() 提交 compaction 任务并由 get_compaction_state 轮询至 Completed。"),
    ("D07", "Storage V3", "开启 common.storage.useLoonFFI=true 后支持 DataType.TEXT；MinIO 中可见 _data/*.parquet、_metadata/manifest-1.avro 与 _stats/*。"),
    ("D08", "Snapshot", "Snapshot 是 Segment 级引用计数的只读时间点视图，支持 create/list/describe/pin/unpin/restore/drop；快照不是备份，drop 后对象由 GC 回收。"),
    ("D09", "External Collection", "外部集合通过 create_schema(external_source=..., external_spec=...) 直接指向 MinIO/S3 上的 Parquet；刷新后需 release_collection 与 load_collection 才能看到新增数据。"),
    ("D10", "Flexible Schema", "add_collection_field 增加字段需 nullable=True，旧数据该字段为 NULL，可通过 upsert 回填；drop_collection_field 后不可再按该字段过滤。"),
    ("D11", "TEXT 与 LOB", "TEXT 字段在 Storage V3 下可写入并原样读回 70000 字符；不支持对 TEXT 建用户标量索引，一次查询带 output_fields 通常快于两段式回表。"),
    ("D12", "ORDER BY", "服务端排序下推使用 order_by_fields=[{'field':'price','order':'desc'}]，字符串 order_by 会被忽略；下推只在 ANN 候选内重排，不扩大候选集。"),
    ("D13", "聚合分面", "SearchAggregation 的结果在 SearchResult.agg_buckets 中，与 group_by_field 互斥；group_by_field 必须作为 search 的顶层参数传入。"),
    ("D14", "FunctionChain", "FunctionChain(stage=FunctionChainStage.L2_RERANK).sort(by='score',desc=True).limit(5) 在 3.0.7 上真正改变 TopK；L1_RERANK 接受但不重排。"),
    ("D15", "EmbList 与 StructArray", "EmbList 需先建 emb_list[emb] 向量索引，检索结果带 offset 标识行内第几个向量；StructArray 可原样读写但子字段过滤表达式在 3.0.7 不被解析。"),
]

# (id, question, reference_answer, supporting doc ids)
QUESTIONS = [
    ("Q01", "10 万向量下 FLAT 和 AUTOINDEX 的 P50 延迟差多少？", "FLAT 约 102.49 ms，AUTOINDEX 约 6–7 ms。", ["D01"]),
    ("Q02", "中小规模向量索引一般优先选什么？", "优先 AUTOINDEX，追求精确召回可用 FLAT。", ["D01"]),
    ("Q03", "filter 候选不足时会发生什么？", "可能返回少于 limit 的结果，可配合分区或分区键缩小范围。", ["D02"]),
    ("Q04", "hybrid_search 支持哪些 ranker？", "支持 RRFRanker(k=60) 与 WeightedRanker，RRF 按倒数排名融合。", ["D03"]),
    ("Q05", "RRF 融合为什么不依赖原始分数尺度？", "因为 RRF 按倒数排名融合，而不是直接比较各路分数。", ["D03"]),
    ("Q06", "BM25 Function 对文本字段有什么要求？", "文本字段需开启 enable_analyzer，并映射到 SPARSE_FLOAT_VECTOR。", ["D04"]),
    ("Q07", "稀疏向量索引用什么 index_type 和 metric_type？", "SPARSE_INVERTED_INDEX 与 metric_type=BM25。", ["D04"]),
    ("Q08", "单机 standalone 四档一致性在 insert 后都能立即查到吗？", "都能立即查到；stats.row_count 反映已写入行数而不扣除删除。", ["D05"]),
    ("Q09", "stats.row_count 能当当前有效行数吗？", "不能，它反映已写入行数，不扣除删除。", ["D05"]),
    ("Q10", "delete 后查询视图什么时候收敛？", "delete 写 delta log，flush 后查询视图收敛。", ["D06"]),
    ("Q11", "如何确认 compaction 完成？", "通过 get_compaction_state 轮询至 Completed。", ["D06"]),
    ("Q12", "开启 Storage V3 需要哪个配置？", "设置 common.storage.useLoonFFI=true 后支持 DataType.TEXT。", ["D07"]),
    ("Q13", "Storage V3 在 MinIO 里能看到哪些文件？", "可见 _data/*.parquet、_metadata/manifest-1.avro 与 _stats/*。", ["D07"]),
    ("Q14", "Snapshot 和备份是什么关系？", "Snapshot 是 Segment 级只读时间点视图，不是备份，drop 后对象由 GC 回收。", ["D08"]),
    ("Q15", "外部集合新增数据后为什么要 release/load？", "刷新后需 release_collection 与 load_collection 才能看到新增数据。", ["D09"]),
    ("Q16", "在线加字段有什么约束？", "add_collection_field 需 nullable=True，旧数据该字段为 NULL，可通过 upsert 回填。", ["D10"]),
    ("Q17", "drop_collection_field 后还能按该字段过滤吗？", "不能，drop 后不可再按该字段过滤。", ["D10"]),
    ("Q18", "TEXT 字段能建用户标量索引吗？", "不支持对 TEXT 建用户标量索引。", ["D11"]),
    ("Q19", "服务端排序下推的正确参数是什么？", "order_by_fields=[{'field':'price','order':'desc'}]；字符串 order_by 会被忽略。", ["D12"]),
    ("Q20", "SearchAggregation 和 group_by_field 能同时用吗？", "不能，两者互斥；聚合结果在 agg_buckets 中，group_by_field 须作为顶层参数。", ["D13"]),
]


class CompatEmbeddings(Embeddings):
    """LangChain embeddings backed by DashScope OpenAI-compatible endpoint."""

    def __init__(self, client: OpenAI):
        self.client = client

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self.embed_query(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        r = self.client.embeddings.create(model=EMB_MODEL, input=text, dimensions=DIM)
        return r.data[0].embedding


def embed(compat: OpenAI, text: str) -> list[float]:
    r = compat.embeddings.create(model=EMB_MODEL, input=text, dimensions=DIM)
    return r.data[0].embedding


def main() -> int:
    report: dict = {"steps": {}, "status": "done", "judge_model": JUDGE_MODEL,
                    "embedding_model": EMB_MODEL, "prompt_version": PROMPT_VERSION,
                    "ragas_version": "0.4.4", "top_k": TOP_K}
    logs: list[str] = []

    def log(line: str) -> None:
        logs.append(line)
        print(line, flush=True)

    settings = get_settings()
    compat = OpenAI(api_key=settings.dashscope_api_key,
                    base_url="https://dashscope.aliyuncs.com/compatible-mode/v1")
    chat = ChatOpenAI(model=JUDGE_MODEL, temperature=0,
                      api_key=settings.dashscope_api_key,
                      base_url="https://dashscope.aliyuncs.com/compatible-mode/v1")
    judge_emb = CompatEmbeddings(compat)
    client = get_client()
    try:
        if client.has_collection(COLL):
            client.drop_collection(COLL)
        s = client.create_schema(auto_id=False, enable_dynamic_field=False)
        s.add_field("id", DataType.INT64, is_primary=True)
        s.add_field("doc_id", DataType.VARCHAR, max_length=16)
        s.add_field("title", DataType.VARCHAR, max_length=64)
        s.add_field("text", DataType.VARCHAR, max_length=1024, enable_analyzer=True)
        s.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
        s.add_field("sparse", DataType.SPARSE_FLOAT_VECTOR)
        s.add_function(Function(name="bm25", function_type=FunctionType.BM25,
                                input_field_names=["text"], output_field_names=["sparse"]))
        idx = IndexParams()
        idx.add_index("vec", "AUTOINDEX", metric_type="COSINE")
        idx.add_index("sparse", "SPARSE_INVERTED_INDEX", metric_type="BM25")
        client.create_collection(COLL, schema=s, index_params=idx)
        rows = [
            {"id": i, "doc_id": did, "title": title, "text": text, "vec": embed(compat, text)}
            for i, (did, title, text) in enumerate(DOCS)
        ]
        client.insert(COLL, rows)
        client.flush(COLL)
        client.load_collection(COLL)
        doc_by_id = {d[0]: d[2] for d in DOCS}
        report["steps"]["setup"] = {"docs": len(DOCS), "questions": len(QUESTIONS), "dimension": DIM}
        log(f"[setup] docs={len(DOCS)} questions={len(QUESTIONS)}")

        def answer_with_context(question: str, contexts: list[str]) -> str:
            prompt = (
                "【prompt_version: " + PROMPT_VERSION + "】\n"
                "仅根据以下上下文回答问题，不要编造上下文之外的信息；"
                "若上下文不足以回答，直接回复「不知道」。\n\n"
                "上下文：\n" + "\n".join(f"- {c}" for c in contexts) + "\n\n"
                "问题：" + question + "\n回答："
            )
            r = chat.invoke(prompt)
            return str(r.content).strip()

        results = {}
        for pipeline in ("pure_vector", "hybrid_rrf"):
            records = []
            for qid, qtext, ref_answer, sup_ids in QUESTIONS:
                qvec = embed(compat, qtext)
                if pipeline == "pure_vector":
                    hits = client.search(COLL, data=[qvec], anns_field="vec", limit=TOP_K,
                                         output_fields=["doc_id", "text"])[0]
                else:
                    reqs = [
                        AnnSearchRequest(data=[qvec], anns_field="vec", param={}, limit=TOP_K),
                        AnnSearchRequest(data=[qtext], anns_field="sparse", param={}, limit=TOP_K),
                    ]
                    hits = client.hybrid_search(
                        COLL, reqs=reqs, ranker=RRFRanker(k=60), limit=TOP_K,
                        output_fields=["doc_id", "text"],
                    )[0]
                contexts = [h["entity"]["text"] for h in hits]
                response = answer_with_context(qtext, contexts)
                records.append({
                    "user_input": qtext,
                    "retrieved_contexts": contexts,
                    "response": response,
                    "reference": ref_answer,
                    "reference_contexts": [doc_by_id[x] for x in sup_ids],
                    "retrieved_doc_ids": [h["entity"]["doc_id"] for h in hits],
                    "qid": qid,
                })
            dataset = Dataset.from_dict({
                "user_input": [r["user_input"] for r in records],
                "retrieved_contexts": [r["retrieved_contexts"] for r in records],
                "response": [r["response"] for r in records],
                "reference": [r["reference"] for r in records],
                "reference_contexts": [r["reference_contexts"] for r in records],
            })
            res = evaluate(
                dataset,
                metrics=[context_precision, context_recall, faithfulness, answer_relevancy],
                llm=chat, embeddings=judge_emb, show_progress=False,
            )
            scores = res.to_pandas().mean(numeric_only=True).to_dict()
            results[pipeline] = {"scores": {k: round(float(v), 4) for k, v in scores.items()},
                                 "records": records}
            write_json(EVIDENCE / f"records-{pipeline}.json", records)
            write_json(EVIDENCE / f"metrics-{pipeline}.json", results[pipeline]["scores"])
            log(f"[{pipeline}] {results[pipeline]['scores']}")
        report["steps"]["pipelines"] = {
            k: v["scores"] for k, v in results.items()
        }
        report["steps"]["delta"] = {
            k: round(results["hybrid_rrf"]["scores"][k] - results["pure_vector"]["scores"][k], 4)
            for k in results["pure_vector"]["scores"]
        }
        with (EVIDENCE / "metrics-compare.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["metric", "pure_vector", "hybrid_rrf", "delta"])
            for k in results["pure_vector"]["scores"]:
                a = results["pure_vector"]["scores"][k]
                b = results["hybrid_rrf"]["scores"][k]
                w.writerow([k, a, b, round(b - a, 4)])
        log(f"[delta] {report['steps']['delta']}")
    except Exception as exc:
        report["status"] = "error"
        report["fatal"] = f"{type(exc).__name__}: {exc}"
        log(f"[fatal] {report['fatal']}")
    finally:
        try:
            if client.has_collection(COLL):
                client.drop_collection(COLL)
        except Exception:
            pass
        client.close()
        pv = report["steps"].get("pipelines", {}).get("pure_vector", {})
        hy = report["steps"].get("pipelines", {}).get("hybrid_rrf", {})
        lines = ["# RAGAS 四指标对照（20 题自造评测集）", "",
                 "| 指标 | 纯向量 | 混合检索/RRF | 差值 |",
                 "| --- | ---: | ---: | ---: |"]
        for k in ("context_precision", "context_recall", "faithfulness", "answer_relevancy"):
            a, b = pv.get(k), hy.get(k)
            lines.append(f"| `{k}` | `{a}` | `{b}` | `{round(b - a, 4) if a is not None and b is not None else '-'}` |")
        lines += ["", f"judge：`{JUDGE_MODEL}`（temperature=0）；embedding：`{EMB_MODEL}`；"
                  f"RAGAS 0.4.4；固定回答 prompt `{PROMPT_VERSION}`；top_k={TOP_K}。"]
        write_text(EVIDENCE / "summary.md", "\n".join(lines))
        write_text(EVIDENCE / "run.log", "\n".join(logs))
        write_json(EVIDENCE / "report.json", report)
        write_sha256sums(EVIDENCE)
    return 0 if report.get("status") == "done" else 1


if __name__ == "__main__":
    raise SystemExit(main())
