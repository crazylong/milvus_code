#!/usr/bin/env python3
"""Article 05 probe: capture one FLAT top-10 distance list on 100k x 128 (L2).

Reproduces the exact dataset used by ``05_index_benchmark.py`` (fixed seed
20261223, 50 query vectors with seed + 999) at the 100000-row size, queries
FLAT top-10 for every query vector, and stores the raw distances so the
distance-concentration paragraph in article 05 can be recomputed.
"""

from __future__ import annotations

import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pymilvus import DataType  # noqa: E402

from app import get_client, make_vectors, write_json, write_sha256sums, write_text  # noqa: E402

EVIDENCE = ROOT / "evidence" / "05"
COLL = "demo_05_probe_flat"
DIM = 128
SEED = 20261223
SIZE = 100000
QUERIES = 50
BATCH = 5000


def main() -> int:
    report: dict = {"status": "done", "size": SIZE, "dim": DIM, "seed": SEED,
                    "queries": QUERIES, "metric": "L2", "top_k": 10, "results": []}
    logs: list[str] = []
    client = get_client()

    def log(line: str) -> None:
        logs.append(line)
        print(line, flush=True)

    try:
        report["server_version"] = client.get_server_version()
        if client.has_collection(COLL):
            client.drop_collection(COLL)
        vectors = make_vectors(SIZE, dim=DIM, seed=SEED)
        query_vectors = make_vectors(QUERIES, dim=DIM, seed=SEED + 999)
        schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
        schema.add_field("id", DataType.INT64, is_primary=True)
        schema.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM)
        idx = client.prepare_index_params()
        idx.add_index(field_name="vec", index_type="FLAT", metric_type="L2")
        client.create_collection(COLL, schema=schema, index_params=idx)
        for start in range(0, SIZE, BATCH):
            chunk = vectors[start:start + BATCH]
            client.insert(COLL, [{"id": start + i, "vec": chunk[i]} for i in range(len(chunk))])
        client.flush(COLL)
        client.load_collection(COLL)
        log(f"[setup] server={report['server_version']} rows={SIZE} dim={DIM} index=FLAT/L2")

        for qi, q in enumerate(query_vectors):
            res = client.search(COLL, data=[q], limit=10, output_fields=[])
            hits = res[0]
            report["results"].append({
                "query_index": qi,
                "ids": [h["id"] for h in hits],
                "distances": [round(float(h["distance"]), 6) for h in hits],
            })
        first = report["results"][0]
        report["first_query_ids"] = first["ids"]
        report["first_query_distances"] = first["distances"]
        log(f"[first_query] ids={first['ids']} distances={first['distances']}")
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
        log("[done] demo_05_probe_flat dropped")
        write_text(EVIDENCE / "flat-top10-probe.log", "\n".join(logs))
        write_json(EVIDENCE / "flat-top10-probe.json", report)
        write_sha256sums(EVIDENCE)
    return 0 if report.get("status") == "done" else 1


if __name__ == "__main__":
    raise SystemExit(main())
