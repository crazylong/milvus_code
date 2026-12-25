#!/usr/bin/env python3
"""Minimal connectivity self-check for S0 (T0.4 / T0.10).

This script is *not* article-01 evidence: it only verifies that the base
environment can load .env, connect to Milvus and print server version plus
database list. Article 01's H1 comparison lives in
``experiments/01_hello_milvus.py``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.client import get_client  # noqa: E402
from app.config import get_settings  # noqa: E402


def main() -> int:
    settings = get_settings()
    client = get_client()
    try:
        payload = {
            "milvus_uri": settings.milvus_uri,
            "database": settings.milvus_db,
            "server_version": client.get_server_version(),
            "databases": client.list_databases(),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    finally:
        if hasattr(client, "close"):
            client.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
