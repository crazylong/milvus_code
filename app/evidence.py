"""Evidence helpers: deterministic writes plus SHA256SUMS generation."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


def ensure_dir(path: str | Path) -> Path:
    p = Path(path)
    p.mkdir(parents=True, exist_ok=True)
    return p


def write_text(path: str | Path, text: str) -> Path:
    p = Path(path)
    ensure_dir(p.parent)
    p.write_text(text if text.endswith("\n") else text + "\n", encoding="utf-8")
    return p


def to_plain(data: Any) -> Any:
    """Convert pymilvus containers (e.g. RepeatedScalarContainer) to JSON-native types."""
    if isinstance(data, dict):
        return {str(k): to_plain(v) for k, v in data.items()}
    if isinstance(data, (list, tuple)):
        return [to_plain(v) for v in data]
    if isinstance(data, (str, int, float, bool)) or data is None:
        return data
    if hasattr(data, "to_dict"):
        return to_plain(data.to_dict())
    try:
        return [to_plain(v) for v in data]
    except TypeError:
        return str(data)


def write_json(path: str | Path, data: Any) -> Path:
    return write_text(path, json.dumps(to_plain(data), ensure_ascii=False, indent=2, sort_keys=True))


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_sha256sums(directory: str | Path) -> Path:
    """Write ``SHA256SUMS`` for every regular file under ``directory``.

    The manifest itself and any nested ``SHA256SUMS`` are skipped; paths are
    relative to ``directory`` and sorted for deterministic output.
    """

    root = Path(directory)
    lines: list[str] = []
    for file in sorted(p for p in root.rglob("*") if p.is_file()):
        if file.name == "SHA256SUMS":
            continue
        rel = file.relative_to(root).as_posix()
        lines.append(f"{sha256_file(file)}  {rel}")
    target = root / "SHA256SUMS"
    target.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return target
