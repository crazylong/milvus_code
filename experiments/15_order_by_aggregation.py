#!/usr/bin/env python3
"""Article 15 evidence script: server-side ORDER BY, aggregation facets, group_by_field (S4).

Runs on main instance demo_blog in its own demo_15_* collection, dropped at the end.
Measures:
- order_by_fields (dict items) vs ignored order_by (string items) on search and query
- SearchAggregation agg_buckets (count/avg + order)
- group_by_field and its mutual exclusion with search_aggregation
- server-side pushdown vs client-side full-candidate sort (latency + payload bytes)
- filter + order_by_fields combination
"""

from __future__ import annotations

import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pymilvus import DataType  # noqa: E402
from pymilvus.client.search_aggregation import SearchAggregation  # noqa: E402

from app import get_client, make_vectors, write_json, write_sha256sums, write_text  # noqa: E402

EVIDENCE = ROOT / "evidence" / "15"
COLL = "demo_15_order_agg"
DIM = 128
TOTAL = 500
SEED = 20261223


def main() -> int:
    report: dict = {"steps": {}, "status": "done"}
    logs: list[str] = []

    def log(line: str) -> None:
        logs.append(line)
        print(line, flush=True)

    client = get_client()
    try:
        if client.has_collection(COLL):
            client.drop_collection(COLL)
        vecs = make_vectors(TOTAL, dim=DIM, seed=SEED)
        rng = random.Random(SEED + 7)
        cats = ("A", "B", "C")
        docs = [
            {
                "id": i,
                "vec": vecs[i],
                "category": cats[i % 3],
                "price": round(rng.uniform(10.0, 999.0), 2),
                "score": round(rng.uniform(1.0, 100.0), 2),
            }
            for i in range(TOTAL)
        ]
        s = client.create_schema(auto_id=False, enable_dynamic_field=False)
        s.add_field("id", DataType.INT64, is_primary=True)
        s.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
        s.add_field("category", DataType.VARCHAR, max_length=16)
        s.add_field("price", DataType.FLOAT)
        s.add_field("score", DataType.FLOAT)
        i = client.prepare_index_params()
        i.add_index(field_name="vec", index_type="AUTOINDEX", metric_type="COSINE")
        client.create_collection(COLL, schema=s, index_params=i)
        client.insert(COLL, docs)
        client.flush(COLL)
        client.load_collection(COLL)
        q = vecs[7]
        price_by_id = {d["id"]: d["price"] for d in docs}
        report["steps"]["setup"] = {"rows": TOTAL, "query_id": 7}
        log(f"[setup] rows={TOTAL}")

        # 1) default search (distance order) vs order_by_fields vs ignored order_by
        default_r = client.search(COLL, data=[q], limit=10, output_fields=["price", "category"])
        desc_r = client.search(COLL, data=[q], limit=10, output_fields=["price", "category"],
                               order_by_fields=[{"field": "price", "order": "desc"}])
        asc_r = client.search(COLL, data=[q], limit=10, output_fields=["price", "category"],
                              order_by_fields=[{"field": "price", "order": "asc"}])
        ignore_r = client.search(COLL, data=[q], limit=10, output_fields=["price", "category"],
                                 order_by=["price desc"])
        ids_default = [h["id"] for h in default_r[0]]
        prices_default = [price_by_id[x] for x in ids_default]
        report["steps"]["order_by_search"] = {
            "default_ids": ids_default,
            "default_prices": prices_default,
            "server_desc_ids": [h["id"] for h in desc_r[0]],
            "server_desc_prices": [h["entity"]["price"] for h in desc_r[0]],
            "server_asc_prices": [h["entity"]["price"] for h in asc_r[0]],
            "string_order_by_ids": [h["id"] for h in ignore_r[0]],
            "string_order_by_ignored": [h["id"] for h in ignore_r[0]] == ids_default,
        }
        log(f"[order_by_search] server_desc_monotonic="
            f"{all(a >= b for a, b in zip(report['steps']['order_by_search']['server_desc_prices'], report['steps']['order_by_search']['server_desc_prices'][1:]))} "
            f"string_order_by_ignored={report['steps']['order_by_search']['string_order_by_ignored']}")

        # 2) query with order_by_fields (price is not correlated with id)
        q_desc = client.query(COLL, filter="category == \"A\"", output_fields=["price"],
                              limit=10, order_by_fields=[{"field": "price", "order": "desc"}])
        q_default = client.query(COLL, filter="category == \"A\"", output_fields=["price"], limit=10)
        report["steps"]["order_by_query"] = {
            "server_desc_ids": [r["id"] for r in q_desc],
            "server_desc_prices": [r["price"] for r in q_desc],
            "default_ids": [r["id"] for r in q_default],
            "default_prices": [r["price"] for r in q_default],
        }
        log(f"[order_by_query] server_desc_prices={[round(x, 1) for x in report['steps']['order_by_query']['server_desc_prices'][:5]]}")

        # 3) filter + order_by_fields
        f_r = client.search(COLL, data=[q], limit=10, filter="category == \"A\"",
                            output_fields=["category", "price"],
                            order_by_fields=[{"field": "price", "order": "desc"}])
        report["steps"]["filter_order"] = {
            "prices": [h["entity"]["price"] for h in f_r[0]],
            "categories": [h["entity"]["category"] for h in f_r[0]],
        }
        log(f"[filter_order] all_A={all(c == 'A' for c in report['steps']['filter_order']['categories'])}")

        # 4) SearchAggregation facets
        agg = SearchAggregation(
            fields=["category"], size=10,
            metrics={"cnt": {"count": "*"}, "avg_price": {"avg": "price"}},
            order=[{"cnt": "desc"}],
        )
        agg_r = client.search(COLL, data=[q], limit=5, output_fields=[], search_aggregation=agg)
        buckets = getattr(agg_r, "agg_buckets", [])
        bucket_list = buckets[0] if buckets and isinstance(buckets[0], list) else buckets
        report["steps"]["aggregation"] = {
            "buckets": [str(b) for b in bucket_list],
            "hits_count": len(agg_r[0]) if agg_r else 0,
        }
        log(f"[aggregation] buckets={len(bucket_list)}")

        # 5) group_by_field + mutual exclusion
        grp_r = client.search(COLL, data=[q], limit=6, group_by_field="category",
                              strict_group_size=True, output_fields=["category", "price"])
        report["steps"]["group_by"] = {
            "groups": [[(h["id"], h["entity"]["category"]) for h in g] for g in grp_r],
        }
        try:
            client.search(COLL, data=[q], limit=5, group_by_field="category", search_aggregation=agg)
            report["steps"]["mutex"] = {"status": "unexpected_ok"}
        except Exception as exc:
            report["steps"]["mutex"] = {"status": "rejected", "error": f"{type(exc).__name__}: {exc}"}
            log(f"[mutex] {type(exc).__name__}: {str(exc)[:160]}")

        # 6) pushdown vs client-side sort: latency + payload bytes
        push_times, client_times = [], []
        for _ in range(10):
            t0 = time.perf_counter()
            r_push = client.search(COLL, data=[q], limit=10, output_fields=["price"],
                                   order_by_fields=[{"field": "price", "order": "desc"}])
            push_times.append((time.perf_counter() - t0) * 1000)
        push_bytes = len(json.dumps([[h["id"] for h in r_push[0]]], ensure_ascii=False).encode())

        for _ in range(10):
            t0 = time.perf_counter()
            r_all = client.search(COLL, data=[q], limit=200, output_fields=["price"])
            sorted_rows = sorted(r_all[0], key=lambda h: h["entity"]["price"], reverse=True)[:10]
            client_times.append((time.perf_counter() - t0) * 1000)
        client_bytes = len(json.dumps([[h["id"] for h in r_all[0]]], ensure_ascii=False).encode())
        report["steps"]["pushdown_vs_client"] = {
            "pushdown_ms_p50": round(sorted(push_times)[5], 3),
            "pushdown_ms_p99": round(sorted(push_times)[9], 3),
            "pushdown_payload_bytes": push_bytes,
            "pushdown_top10": [h["id"] for h in r_push[0]],
            "client_ms_p50": round(sorted(client_times)[5], 3),
            "client_ms_p99": round(sorted(client_times)[9], 3),
            "client_payload_bytes": client_bytes,
            "client_top10": [h["id"] for h in sorted_rows],
            "same_top10": [h["id"] for h in r_push[0]] == [h["id"] for h in sorted_rows],
        }
        log(f"[pushdown_vs_client] {report['steps']['pushdown_vs_client']}")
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
        lines = ["# ORDER BY 与聚合分面实测汇总", "",
                 "| 项目 | 结果 |", "| --- | --- |",
                 f"| 服务端 `order_by_fields` 降序价格序列 | `{report['steps'].get('order_by_search', {}).get('server_desc_prices', [])}` |",
                 f"| 字符串 `order_by=['price desc']` 是否被忽略 | `{report['steps'].get('order_by_search', {}).get('string_order_by_ignored')}` |",
                 f"| 聚合分面桶数 | `{len(report['steps'].get('aggregation', {}).get('buckets', []))}` |",
                 f"| 下推 P50 / 客户端 P50 (ms) | `{report['steps'].get('pushdown_vs_client', {}).get('pushdown_ms_p50')}` / `{report['steps'].get('pushdown_vs_client', {}).get('client_ms_p50')}` |",
                 f"| 下推 / 客户端传输字节 | `{report['steps'].get('pushdown_vs_client', {}).get('pushdown_payload_bytes')}` / `{report['steps'].get('pushdown_vs_client', {}).get('client_payload_bytes')}` |"]
        write_text(EVIDENCE / "summary.md", "\n".join(lines))
        write_text(EVIDENCE / "run.log", "\n".join(logs))
        write_json(EVIDENCE / "report.json", report)
        write_sha256sums(EVIDENCE)
    return 0 if report.get("status") == "done" else 1


if __name__ == "__main__":
    raise SystemExit(main())
