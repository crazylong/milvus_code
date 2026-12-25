#!/usr/bin/env python3
"""Article 15 probe: verify whether uppercase order value "DESC" is accepted.

Recreates the 500-row demo_15 dataset (same seeds) and compares
order_by_fields order="desc" vs order="DESC" on the same query vector.
Archived as evidence/15/desc-upper-probe.json.
"""

from __future__ import annotations

import random
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pymilvus import DataType  # noqa: E402

from app import get_client, make_vectors, write_json, write_sha256sums, write_text  # noqa: E402

EVIDENCE = ROOT / "evidence" / "15"
COLL = "demo_15_probe_desc_upper"
DIM = 128
TOTAL = 500
SEED = 20261223


def main() -> int:
    report: dict = {"status": "done"}
    logs: list[str] = []
    client = get_client()

    def log(line: str) -> None:
        logs.append(line)
        print(line, flush=True)

    try:
        report["server_version"] = client.get_server_version()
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
        log(f"[setup] rows={TOTAL} query_id=7")

        low = client.search(COLL, data=[q], limit=10, output_fields=["price"],
                            order_by_fields=[{"field": "price", "order": "desc"}])
        try:
            up = client.search(COLL, data=[q], limit=10, output_fields=["price"],
                               order_by_fields=[{"field": "price", "order": "DESC"}])
            up_ids = [h["id"] for h in up[0]]
            up_prices = [h["entity"]["price"] for h in up[0]]
            low_ids = [h["id"] for h in low[0]]
            low_prices = [h["entity"]["price"] for h in low[0]]
            report["upper_DESC"] = {
                "status": "ok",
                "ids": up_ids,
                "prices": up_prices,
                "same_as_lower_desc": up_ids == low_ids,
                "monotonic_non_increasing": all(a >= b for a, b in zip(up_prices, up_prices[1:])),
            }
            log(f"[upper] ids={up_ids} prices={up_prices} same_as_lower={up_ids == low_ids}")
        except Exception as exc:
            report["upper_DESC"] = {
                "status": "error", "error": f"{type(exc).__name__}: {str(exc)[:400]}",
            }
            log(f"[upper] ERROR {str(exc)[:240]}")
        report["lower_desc"] = {"ids": [h["id"] for h in low[0]],
                                "prices": [h["entity"]["price"] for h in low[0]]}
    except Exception as exc:
        report["status"] = "error"
        report["fatal"] = f"{type(exc).__name__}: {exc}"
        log(f"[fatal] {report['fatal']}")
        traceback.print_exc(file=sys.stderr)
    finally:
        try:
            if client.has_collection(COLL):
                client.drop_collection(COLL)
        except Exception:
            pass
        log("[done] demo_15_probe_desc_upper dropped")
        write_text(EVIDENCE / "desc-upper-probe.log", "\n".join(logs))
        write_json(EVIDENCE / "desc-upper-probe.json", report)
        write_sha256sums(EVIDENCE)
    return 0 if report.get("status") == "done" else 1


if __name__ == "__main__":
    raise SystemExit(main())
