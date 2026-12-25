"""Centralised environment configuration.

Values are read from process environment first, then from ``.env`` at the repo
root (never committed). Only variable names and placeholders live in
``.env.sample``.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    milvus_uri: str
    milvus_db: str
    dashscope_api_key: str

    @property
    def has_dashscope_key(self) -> bool:
        return bool(self.dashscope_api_key)


def get_settings() -> Settings:
    """Load .env (without overriding existing env vars) and return settings."""

    load_dotenv(ROOT / ".env", override=False)
    return Settings(
        milvus_uri=os.getenv("MILVUS_URI", "http://127.0.0.1:19530"),
        milvus_db=os.getenv("MILVUS_DB", "demo_blog"),
        dashscope_api_key=os.getenv("DASHSCOPE_API_KEY", ""),
    )
