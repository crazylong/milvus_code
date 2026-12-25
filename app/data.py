"""Deterministic synthetic data generators shared by experiments.

Every experiment uses a fixed seed and locally generated vectors/text so that
all numbers in the blogs can be reproduced without external data or APIs.
"""

from __future__ import annotations

import random

DEFAULT_SEED = 20261223
CATEGORIES = ("storage", "retrieval", "schema", "governance", "upgrade")


def make_vectors(count: int, dim: int = 128, seed: int = DEFAULT_SEED) -> list[list[float]]:
    """Return ``count`` deterministic unit-normalised float vectors."""

    rng = random.Random(seed)
    vectors: list[list[float]] = []
    for _ in range(count):
        raw = [rng.random() for _ in range(dim)]
        norm = sum(v * v for v in raw) ** 0.5
        vectors.append([round(v / norm, 6) for v in raw])
    return vectors


def make_docs(
    count: int = 1000,
    dim: int = 128,
    seed: int = DEFAULT_SEED,
    prefix: str = "demo",
) -> list[dict]:
    """Return ``count`` rows with a primary key, vector and scalar metadata."""

    vectors = make_vectors(count, dim=dim, seed=seed)
    return [
        {
            "id": i,
            "vec": vectors[i],
            "title": f"{prefix}-doc-{i:04d}",
            "category": CATEGORIES[i % len(CATEGORIES)],
            "score": round((i % 100) / 100.0, 2),
        }
        for i in range(count)
    ]


def make_parquet_rows(
    count: int = 7,
    dim: int = 128,
    seed: int = DEFAULT_SEED,
    bucket_offset: int = 0,
) -> list[dict]:
    """Return rows shaped for an External Collection Parquet file.

    ``__virtual_pk__`` is created automatically by Milvus for external
    collections, so these rows deliberately omit a primary key column.
    """

    vectors = make_vectors(count, dim=dim, seed=seed)
    return [
        {
            "title": f"ext-parquet-{bucket_offset + i:04d}",
            "category": CATEGORIES[(bucket_offset + i) % len(CATEGORIES)],
            "vec": vectors[i],
        }
        for i in range(count)
    ]
