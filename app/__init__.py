"""Public helpers shared by all experiment scripts.

Submodules are imported lazily so pure-local helpers (``app.data``,
``app.evidence``) can be imported for static checks without installing
``pymilvus`` or ``python-dotenv`` on the authoring machine.
"""

from __future__ import annotations

from importlib import import_module
from typing import Any

__all__ = [
    "ROOT",
    "Settings",
    "get_settings",
    "get_client",
    "ensure_dir",
    "sha256_file",
    "write_json",
    "write_text",
    "write_sha256sums",
    "DEFAULT_SEED",
    "CATEGORIES",
    "make_vectors",
    "make_docs",
    "make_parquet_rows",
]

_MODULE_FOR = {
    "ROOT": "config",
    "Settings": "config",
    "get_settings": "config",
    "get_client": "client",
    "ensure_dir": "evidence",
    "sha256_file": "evidence",
    "write_json": "evidence",
    "write_text": "evidence",
    "write_sha256sums": "evidence",
    "DEFAULT_SEED": "data",
    "CATEGORIES": "data",
    "make_vectors": "data",
    "make_docs": "data",
    "make_parquet_rows": "data",
}


def __getattr__(name: str) -> Any:
    module = _MODULE_FOR.get(name)
    if module is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    return getattr(import_module(f".{module}", __name__), name)
