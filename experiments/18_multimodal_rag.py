#!/usr/bin/env python3
"""Article 18 evidence script: multimodal RAG with qwen3-vl-embedding (S4).

Self-authors 6 PNG images (no Pillow dependency, no external copyrighted images),
embeds image/text/fusion vectors with DashScope qwen3-vl-embedding (dimension=1024),
stores them in three vector fields of one Milvus collection, and runs three scenarios:
text-to-image, image-to-text, and image+text hybrid RRF/WeightedRanker.
Records per-call token usage; never prints or records the API key.
"""

from __future__ import annotations

import base64
import struct
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import dashscope  # noqa: E402
from pymilvus import AnnSearchRequest, DataType, RRFRanker, WeightedRanker  # noqa: E402
from pymilvus.milvus_client.index import IndexParams  # noqa: E402

from app import get_client, get_settings, write_json, write_sha256sums, write_text  # noqa: E402

EVIDENCE = ROOT / "evidence" / "18"
IMG_DIR = EVIDENCE / "images"
COLL = "demo_18_multimodal"
DIM = 1024
MODEL = "qwen3-vl-embedding"

SPECS = [
    ("red_sun", "红色圆形太阳，暖色调日落", (220, 40, 40), "circle"),
    ("blue_lake", "蓝色矩形湖泊，平静海面", (30, 90, 220), "rect"),
    ("green_mountain", "绿色三角形山峰，森林剪影", (30, 170, 70), "triangle"),
    ("yellow_stars", "黄色星形夜空，星光闪烁", (240, 200, 30), "star"),
    ("purple_terminal", "紫色横条纹终端，代码界面", (130, 50, 200), "stripes"),
    ("orange_grid", "橙色棋盘格，数据矩阵", (240, 130, 30), "checker"),
]


def make_png(shape: str, rgb: tuple[int, int, int], size: int = 64) -> bytes:
    """Generate a deterministic self-authored PNG without third-party libs."""
    rows: list[bytes] = []
    for y in range(size):
        row = bytearray(b"\x00")
        for x in range(size):
            on = False
            if shape == "circle":
                on = (x - size / 2) ** 2 + (y - size / 2) ** 2 <= (size * 0.36) ** 2
            elif shape == "rect":
                on = size * 0.18 <= x <= size * 0.82 and size * 0.25 <= y <= size * 0.75
            elif shape == "triangle":
                on = y >= size * 0.2 and abs(x - size / 2) <= (y - size * 0.2) * 0.65
            elif shape == "star":
                dx, dy = x - size / 2, y - size / 2
                r = (dx * dx + dy * dy) ** 0.5
                ang = __import__("math").atan2(dy, dx)
                on = r <= size * (0.20 + 0.14 * abs(__import__("math").cos(2 * ang)))
            elif shape == "stripes":
                on = (y // 8) % 2 == 0
            else:
                on = ((x // 8) + (y // 8)) % 2 == 0
            bg = (245, 245, 245) if shape != "stripes" else (30, 30, 40)
            row.extend(rgb if on else bg)
        rows.append(bytes(row))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(b"".join(rows))) + chunk(b"IEND", b"")


def main() -> int:
    report: dict = {"steps": {}, "status": "done", "model": MODEL, "dimension": DIM}
    logs: list[str] = []
    usage = {"calls": 0, "input_tokens": 0, "image_tokens": 0, "total_tokens": 0}

    def log(line: str) -> None:
        logs.append(line)
        print(line, flush=True)

    def embed(inputs: list[dict]) -> tuple[list[float], dict]:
        r = dashscope.MultiModalEmbedding.call(model=MODEL, input=inputs, dimension=DIM)
        if r.status_code != 200 or not r.output or not r.output.get("embeddings"):
            raise RuntimeError(f"dashscope status={r.status_code} message={r.message}")
        u = r.usage or {}
        usage["calls"] += 1
        for k in ("input_tokens", "image_tokens", "total_tokens"):
            usage[k] += int(u.get(k, 0) or 0)
        return r.output["embeddings"][0]["embedding"], dict(u)

    dashscope.api_key = get_settings().dashscope_api_key
    client = get_client()
    try:
        IMG_DIR.mkdir(parents=True, exist_ok=True)
        rows = []
        dims = {}
        for idx, (name, desc, rgb, shape) in enumerate(SPECS):
            png = make_png(shape, rgb)
            path = IMG_DIR / f"{idx}_{name}.png"
            path.write_bytes(png)
            uri = "data:image/png;base64," + base64.b64encode(png).decode()
            img_vec, u1 = embed([{"image": uri}])
            txt_vec, u2 = embed([{"text": desc}])
            fus_vec, u3 = embed([{"image": uri}, {"text": desc}])
            dims[str(idx)] = {"image": len(img_vec), "text": len(txt_vec), "fusion": len(fus_vec)}
            rows.append({
                "id": idx, "name": name, "desc": desc, "image_path": f"evidence/18/images/{path.name}",
                "image_vector": img_vec, "text_vector": txt_vec, "fusion_vector": fus_vec,
            })
            log(f"[embed:{idx}] {name} dims={dims[str(idx)]} usage={u1.get('total_tokens')}/{u2.get('total_tokens')}/{u3.get('total_tokens')}")
        report["steps"]["embed"] = {"rows": len(rows), "dimension_probe": dims, "usage": dict(usage)}
        report["steps"]["dimension_config_probe"] = {}
        for d in (2560, 2048, 1536, 1024, 768, 512, 256):
            try:
                r = dashscope.MultiModalEmbedding.call(
                    model=MODEL, input=[{"text": "dimension probe"}], dimension=d)
                actual = len(r.output["embeddings"][0]["embedding"]) if r.output and r.output.get("embeddings") else None
                report["steps"]["dimension_config_probe"][str(d)] = {"status": r.status_code, "actual_dim": actual}
            except Exception as exc:
                report["steps"]["dimension_config_probe"][str(d)] = {"error": str(exc)[:160]}
        log(f"[dimension_probe] {report['steps']['dimension_config_probe']}")

        if client.has_collection(COLL):
            client.drop_collection(COLL)
        s = client.create_schema(auto_id=False, enable_dynamic_field=False)
        s.add_field("id", DataType.INT64, is_primary=True)
        s.add_field("name", DataType.VARCHAR, max_length=64)
        s.add_field("desc", DataType.VARCHAR, max_length=256)
        s.add_field("image_path", DataType.VARCHAR, max_length=128)
        for field in ("image_vector", "text_vector", "fusion_vector"):
            s.add_field(field, DataType.FLOAT_VECTOR, dim=DIM)
        idx = IndexParams()
        for field in ("image_vector", "text_vector", "fusion_vector"):
            idx.add_index(field, "AUTOINDEX", metric_type="COSINE")
        client.create_collection(COLL, schema=s, index_params=idx)
        client.insert(COLL, rows)
        client.flush(COLL)
        client.load_collection(COLL)
        report["steps"]["milvus_setup"] = {
            "rows": len(rows), "vector_fields": ["image_vector", "text_vector", "fusion_vector"],
            "dimension": DIM,
        }
        log(f"[milvus_setup] rows={len(rows)}")

        out_fields = ["id", "name", "desc", "image_path"]

        # Scenario 1: text-to-image
        t2i_vec, _ = embed([{"text": "蓝色矩形湖泊，平静海面"}])
        t2i = client.search(COLL, data=[t2i_vec], anns_field="text_vector", limit=3, output_fields=out_fields)
        report["steps"]["text_to_image"] = [
            {"id": h["id"], "name": h["entity"]["name"], "desc": h["entity"]["desc"],
             "image_path": h["entity"]["image_path"], "distance": round(h["distance"], 4)}
            for h in t2i[0]
        ]
        log(f"[text_to_image] top1={report['steps']['text_to_image'][0]}")

        # Scenario 2: image-to-text
        target_png = (IMG_DIR / "2_green_mountain.png").read_bytes()
        target_uri = "data:image/png;base64," + base64.b64encode(target_png).decode()
        i2t_vec, _ = embed([{"image": target_uri}])
        i2t = client.search(COLL, data=[i2t_vec], anns_field="image_vector", limit=3, output_fields=out_fields)
        report["steps"]["image_to_text"] = [
            {"id": h["id"], "name": h["entity"]["name"], "desc": h["entity"]["desc"],
             "image_path": h["entity"]["image_path"], "distance": round(h["distance"], 4)}
            for h in i2t[0]
        ]
        log(f"[image_to_text] top1={report['steps']['image_to_text'][0]}")

        # Scenario 3: image+text hybrid RRF and WeightedRanker
        hybrid_text_vec, _ = embed([{"text": "绿色三角形山峰，森林剪影"}])
        reqs = [
            AnnSearchRequest(data=[hybrid_text_vec], anns_field="text_vector", param={}, limit=5),
            AnnSearchRequest(data=[i2t_vec], anns_field="image_vector", param={}, limit=5),
        ]
        hybrid: dict = {}
        for label, ranker in (
            ("rrf_k60", RRFRanker(k=60)),
            ("weighted_0.7_text", WeightedRanker(0.7, 0.3)),
            ("weighted_0.3_text", WeightedRanker(0.3, 0.7)),
        ):
            r = client.hybrid_search(COLL, reqs=reqs, ranker=ranker, limit=3, output_fields=out_fields)
            hybrid[label] = [
                {"id": h["id"], "name": h["entity"]["name"], "score": round(h["distance"], 6)}
                for h in r[0]
            ]
            log(f"[hybrid:{label}] {hybrid[label]}")
        report["steps"]["hybrid"] = hybrid
        report["steps"]["usage_total"] = dict(usage)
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
        lines = ["# 多模态 RAG 三场景实测汇总", "",
                 f"模型：`{MODEL}`，实测维度 `{DIM}`（自造 6 张 PNG，无外部版权素材）", "",
                 "| 场景 | Top1 | Top2 | Top3 |",
                 "| --- | --- | --- | --- |"]
        for key in ("text_to_image", "image_to_text"):
            v = report["steps"].get(key, [])
            lines.append(f"| {key} | " + " | ".join(f"{x['name']} ({x['distance']})" for x in v[:3]) + " |")
        for key, v in report["steps"].get("hybrid", {}).items():
            lines.append(f"| hybrid:{key} | " + " | ".join(f"{x['name']} ({x['score']})" for x in v[:3]) + " |")
        lines += ["", f"调用次数：{usage['calls']}；total_tokens={usage['total_tokens']}（input_tokens={usage['input_tokens']}，image_tokens={usage['image_tokens']}）"]
        write_text(EVIDENCE / "summary.md", "\n".join(lines))
        write_text(EVIDENCE / "run.log", "\n".join(logs))
        write_json(EVIDENCE / "report.json", report)
        write_sha256sums(EVIDENCE)
    return 0 if report.get("status") == "done" else 1


if __name__ == "__main__":
    raise SystemExit(main())
