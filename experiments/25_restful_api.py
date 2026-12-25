#!/usr/bin/env python3
"""Article 25: RESTful API end-to-end via urllib (topic key L2)."""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.data import make_docs  # noqa: E402
from app.evidence import write_json, write_sha256sums, write_text  # noqa: E402

EVIDENCE = ROOT / "evidence" / "25"
BASE = "http://127.0.0.1:19530"
ADMIN = "http://127.0.0.1:9091"
DB = "demo_blog"
COLL = "demo_25_rest"
DIM = 8
N = 20


def log(msg: str) -> None:
    print(msg, flush=True)


def http(method: str, path: str, body=None, headers=None, base: str = BASE) -> dict:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    hdrs = {"Content-Type": "application/json"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(base + path, data=data, headers=hdrs, method=method)
    t0 = time.perf_counter() * 1000
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            status = resp.status
            raw = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        status = exc.code
        raw = exc.read().decode("utf-8", errors="replace")
    except Exception as exc:  # noqa: BLE001
        status = 0
        raw = f"{type(exc).__name__}: {exc}"
    ms = round(time.perf_counter() * 1000 - t0, 2)
    try:
        parsed = json.loads(raw)
    except Exception:  # noqa: BLE001
        parsed = None
    return {"http_status": status, "elapsed_ms": ms, "json": parsed, "raw": raw[:600]}


def get_text(url: str) -> dict:
    try:
        with urllib.request.urlopen(url, timeout=10) as resp:
            text = resp.read().decode("utf-8", errors="replace")
            return {"http_status": resp.status, "bytes": len(text), "head": text[:60]}
    except urllib.error.HTTPError as exc:
        return {"http_status": exc.code, "head": exc.read().decode("utf-8", errors="replace")[:60]}
    except Exception as exc:  # noqa: BLE001
        return {"http_status": 0, "head": f"{type(exc).__name__}: {exc}"}


def base_body() -> dict:
    return {"dbName": DB, "collectionName": COLL}


def create_body(index_entry: dict, max_key: str = "max_length") -> dict:
    fields = [
        {"fieldName": "id", "dataType": "Int64", "isPrimary": True},
        {"fieldName": "vec", "dataType": "FloatVector", "elementTypeParams": {"dim": DIM}},
        {"fieldName": "title", "dataType": "VarChar", "elementTypeParams": {max_key: 64}},
        {"fieldName": "category", "dataType": "VarChar", "elementTypeParams": {max_key: 32}},
    ]
    return {
        "dbName": DB,
        "collectionName": COLL,
        "schema": {"autoId": False, "enableDynamicField": False, "fields": fields},
        "indexParams": [index_entry],
    }


def redact_list(res: dict) -> dict:
    body = res.get("json")
    if isinstance(body, dict) and isinstance(body.get("data"), list):
        masked = [f"<existing-default-collection-{i + 1}>" for i in range(len(body["data"]))]
        body["data"] = masked
        res["raw"] = json.dumps({"code": body.get("code"), "data": masked})
    return res


def main() -> int:
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    docs = make_docs(count=N, dim=DIM)
    report: dict = {"steps": {}, "errors": {}, "admin": {}}

    # Start from a clean slate for this demo collection only.
    http("POST", "/v2/vectordb/collections/drop", base_body())

    flat_idx = {"fieldName": "vec", "indexName": "vec_idx", "metricType": "L2", "indexType": "FLAT"}
    report["steps"]["create"] = http("POST", "/v2/vectordb/collections/create", create_body(flat_idx))
    report["steps"]["create_duplicate"] = http("POST", "/v2/vectordb/collections/create", create_body(flat_idx))

    rows = [{"id": d["id"], "vec": d["vec"], "title": d["title"], "category": d["category"]} for d in docs]
    report["steps"]["insert"] = http(
        "POST", "/v2/vectordb/entities/insert", {"dbName": DB, "collectionName": COLL, "data": rows}
    )

    report["steps"]["search"] = http(
        "POST", "/v2/vectordb/entities/search",
        {"dbName": DB, "collectionName": COLL, "data": [docs[3]["vec"]],
         "annsField": "vec", "limit": 3, "outputFields": ["title", "category"]},
    )
    report["steps"]["query_filter"] = http(
        "POST", "/v2/vectordb/entities/query",
        {"dbName": DB, "collectionName": COLL, "filter": 'category == "storage"',
         "outputFields": ["id", "title"], "limit": 5},
    )
    report["steps"]["count"] = http(
        "POST", "/v2/vectordb/entities/query",
        {"dbName": DB, "collectionName": COLL, "filter": "id >= 0", "outputFields": ["count(*)"]},
    )
    report["steps"]["describe"] = http(
        "POST", "/v2/vectordb/collections/describe", base_body()
    )

    report["steps"]["list_body_dbname"] = http(
        "POST", "/v2/vectordb/collections/list", {"dbName": DB}
    )
    report["steps"]["list_header_dbname"] = redact_list(http(
        "POST", "/v2/vectordb/collections/list", {}, headers={"DBName": DB}
    ))

    report["steps"]["delete"] = http(
        "POST", "/v2/vectordb/entities/delete",
        {"dbName": DB, "collectionName": COLL, "filter": "id in [0, 1]"},
    )
    report["steps"]["count_after_delete"] = http(
        "POST", "/v2/vectordb/entities/query",
        {"dbName": DB, "collectionName": COLL, "filter": "id >= 0", "outputFields": ["count(*)"]},
    )

    # Error samples (all harmless: they must fail without creating anything).
    report["errors"]["missing_max_length"] = http(
        "POST", "/v2/vectordb/collections/create",
        create_body(flat_idx, max_key="maxLength"),
    )
    bad_params_idx = {"fieldName": "vec", "indexName": "vec_idx", "metricType": "L2",
                      "params": {"indexType": "AUTOINDEX"}}
    report["errors"]["params_index_type"] = http(
        "POST", "/v2/vectordb/collections/create", create_body(bad_params_idx)
    )
    report["errors"]["search_missing_collection"] = http(
        "POST", "/v2/vectordb/entities/search",
        {"dbName": DB, "collectionName": "demo_25_not_exist", "data": [docs[0]["vec"]],
         "annsField": "vec", "limit": 1},
    )
    report["errors"]["invalid_filter"] = http(
        "POST", "/v2/vectordb/entities/query",
        {"dbName": DB, "collectionName": COLL, "filter": 'category == "storage',
         "outputFields": ["id"]},
    )
    report["errors"]["bad_route"] = http("POST", "/v2/vectordb/collections/nope", base_body())

    report["admin"]["health_19530"] = get_text(BASE + "/healthz")
    report["admin"]["health_9091"] = get_text(ADMIN + "/healthz")
    metrics = get_text(ADMIN + "/metrics")
    report["admin"]["metrics_9091"] = {"http_status": metrics["http_status"], "bytes": metrics.get("bytes")}

    report["steps"]["drop"] = http("POST", "/v2/vectordb/collections/drop", base_body())
    report["steps"]["list_after_drop"] = http("POST", "/v2/vectordb/collections/list", {"dbName": DB})

    write_json(EVIDENCE / "report.json", report)
    write_summary(report, docs)
    write_sha256sums(EVIDENCE)
    log("[25] done")
    return 0


def fmt(res: dict) -> str:
    body = res.get("json")
    if isinstance(body, dict):
        return f"http={res['http_status']} code={body.get('code')} msg={str(body.get('message', ''))[:100]}"
    return f"http={res['http_status']} raw={str(res.get('raw', ''))[:100]}"


def write_summary(report: dict, docs: list) -> None:
    lines = ["# 25 evidence: RESTful API on 19530", ""]
    lines.append("## Steps")
    for name, res in report["steps"].items():
        lines.append(f"- {name}: {fmt(res)}")
    lines.append("")
    lines.append("## Errors")
    for name, res in report["errors"].items():
        lines.append(f"- {name}: {fmt(res)}")
    lines.append("")
    lines.append("## Admin endpoints")
    for name, res in report["admin"].items():
        lines.append(f"- {name}: {res}")
    write_text(EVIDENCE / "summary.md", "\n".join(lines))


if __name__ == "__main__":
    raise SystemExit(main())
