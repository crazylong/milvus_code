"""T1.3 复核：External Collection 首次 refresh 后 query=0 的成因。

对比：首次 refresh + load、release+load、二次 refresh（无新文件）、
追加文件后 refresh+release+load 各阶段行数，定位是否需要二次 refresh 或 reload。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from probes.external_collection_probe import (  # noqa: E402
    BUCKET,
    COLL,
    CONTAINER,
    DATA_DIR,
    DIM,
    SCHEMA_EXT,
    mc,
    refresh,
    upload,
    wait_refresh,
    write_parquet,
)
from pymilvus import DataType, MilvusClient  # noqa: E402

URI = os.getenv("MILVUS_URI", "http://127.0.0.1:29530")


def reload_and_query(c: MilvusClient, tag: str, report: dict):
    try:
        c.release_collection(COLL)
        c.load_collection(COLL)
        rows = c.query(COLL, filter="id >= 0", output_fields=["id"], limit=100)
        report["steps"][tag] = {"count": len(rows), "ids": sorted(r.get("id") for r in rows)}
    except Exception as exc:  # noqa: BLE001
        report["steps"][tag] = {"error": f"{type(exc).__name__}: {str(exc)[:300]}"}


def main() -> None:
    report: dict = {"uri": URI, "steps": {}}
    f1 = DATA_DIR / "part-000.parquet"
    f2 = DATA_DIR / "part-001.parquet"
    write_parquet(f1, [1, 2, 3, 4, 5])
    write_parquet(f2, [6, 7])

    # 清理旧桶数据，确保只有 part-000 存在
    mc(["rm", "--recursive", "--force", f"probe/{BUCKET}/data"], check=False)
    mc(["mb", "--ignore-existing", f"probe/{BUCKET}"])
    upload(f1, "part-000.parquet")

    c = MilvusClient(uri=URI, db_name="")
    try:
        if c.has_collection(COLL):
            c.drop_collection(COLL)
        schema = MilvusClient.create_schema(
            external_source=f"s3://{BUCKET}/data/",
            external_spec=json.dumps(SCHEMA_EXT),
        )
        schema.add_field("id", DataType.INT64, external_field="id")
        schema.add_field("vec", DataType.FLOAT_VECTOR, dim=DIM, external_field="vec")
        schema.add_field("title", DataType.VARCHAR, max_length=128, external_field="title")
        idx = c.prepare_index_params()
        idx.add_index(field_name="vec", index_type="AUTOINDEX", metric_type="COSINE")
        c.create_collection(COLL, schema=schema, index_params=idx)

        r1 = refresh(c)
        report["steps"]["refresh_1"] = str(r1)[:220]
        c.load_collection(COLL)
        rows = c.query(COLL, filter="id >= 0", output_fields=["id"], limit=100)
        report["steps"]["query_after_refresh_1_load"] = {"count": len(rows), "ids": sorted(r.get("id") for r in rows)}
        reload_and_query(c, "query_after_refresh_1_reload", report)

        # 无新文件，二次 refresh
        r2 = refresh(c)
        report["steps"]["refresh_2_no_new_file"] = str(r2)[:220]
        reload_and_query(c, "query_after_refresh_2_reload", report)

        # 追加文件后三次 refresh
        upload(f2, "part-001.parquet")
        r3 = refresh(c)
        report["steps"]["refresh_3_new_file"] = str(r3)[:220]
        reload_and_query(c, "query_after_refresh_3_reload", report)

        # 等待 5 秒后再查一次（排除异步落盘延迟）
        time.sleep(5)
        reload_and_query(c, "query_after_wait5", report)

        report["describe"] = str(c.describe_collection(COLL))[:600]
        c.drop_collection(COLL)
    finally:
        c.close()
    print(json.dumps(report, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
