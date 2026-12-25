"""MilvusClient factory bound to settings from ``app.config``."""

from __future__ import annotations

from pymilvus import MilvusClient

from .config import get_settings


def get_client(uri: str | None = None, db_name: str | None = None) -> MilvusClient:
    """Create a MilvusClient.

    ``db_name`` defaults to ``MILVUS_DB`` (``demo_blog``). Pass an empty string
    to connect to the default database (needed when creating ``demo_blog``
    itself or when probing a temporary instance).
    """

    settings = get_settings()
    return MilvusClient(
        uri=uri or settings.milvus_uri,
        db_name=settings.milvus_db if db_name is None else db_name,
    )
