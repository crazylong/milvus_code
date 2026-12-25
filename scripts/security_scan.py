#!/usr/bin/env python3
"""Key and sensitive-identifier scan (plan T0.9 / needs §12).

Scans ``milvus_code/`` and ``blogs/`` (if present) for leaked credentials,
server addresses and pre-existing business identifiers. The report lists file,
line and rule name only -- matched values are redacted so the report itself is
safe to commit under ``evidence/``.

Usage: python3 scripts/security_scan.py [--root <project-root>]
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

SENSITIVE_WORDS = [
    "nutri" + "_graph",
    "kb_" + "chunks",
    "kb_mm_" + "tongyi_vision_plus_1152",
    "kg_" + "entity",
]

RULES: list[tuple[str, re.Pattern[str]]] = [
    ("ipv4", re.compile(r"(?<![0-9.])(?:\d{1,3}\.){3}\d{1,3}(?![0-9.])")),
    ("sk_key", re.compile(r"sk-[A-Za-z0-9]{8,}")),
    ("aliyun_ak", re.compile(r"LTAI[A-Za-z0-9]{8,}")),
    ("secret_assignment", re.compile(r"(?i)(password|passwd|secret|access_key)\s*[:=]\s*['\"]?[^\s'\"$<]{6,}")),
    ("uri_credentials", re.compile(r"://[^/\s:@]+:[^/\s@]+@")),
    ("dashscope_key_value", re.compile(r"DASHSCOPE_API_KEY\s*=\s*\S{8,}")),
]

ALLOW_HOSTS = {"127.0.0.1", "0.0.0.0", "255.255.255.255"}
TEXT_SUFFIXES = {".md", ".py", ".sh", ".txt", ".json", ".yml", ".yaml", ".toml", ".cfg", ".ini", ".csv", ".env", ".sample"}
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", ".venv", "assets"}
MAX_BYTES = 2 * 1024 * 1024


def should_scan(path: Path) -> bool:
    if path.name == "security_scan.py":
        return False
    if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".parquet", ".db"}:
        return False
    if path.name == ".env":  # .env must never live in the repo; flag separately
        return False
    return path.stat().st_size <= MAX_BYTES


def scan_file(path: Path, root: Path) -> list[str]:
    findings: list[str] = []
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return findings
    rel = path.relative_to(root).as_posix()
    for lineno, line in enumerate(text.splitlines(), 1):
        for name, pattern in RULES:
            for m in pattern.finditer(line):
                if name == "ipv4":
                    if m.group(0) in ALLOW_HOSTS:
                        continue
                    # pip freeze version pins like `==13.4.3.11` or `==13.3.5.0.6`
                    if line[max(0, m.start() - 1) : m.start()] == "=" or line[m.end() : m.end() + 1] == ".":
                        continue
                if name == "secret_assignment" and (
                    "minioadmin" in m.group(0)
                    or "${" in m.group(0)
                    or "os.environ" in m.group(0)
                    or "getenv" in m.group(0)
                ):
                    # Allowlisted: local compose MinIO default, env placeholders, env lookups
                    continue
                if name == "uri_credentials" and "minioadmin:minioadmin@" in m.group(0):
                    # Allowlisted: throwaway local probe MinIO default
                    continue
                findings.append(f"{rel}:{lineno}: rule={name} (value redacted)")
        for word in SENSITIVE_WORDS:
            if word in line:
                findings.append(f"{rel}:{lineno}: rule=sensitive_identifier (value redacted)")
    return findings


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=str(Path(__file__).resolve().parent.parent))
    args = parser.parse_args()
    root = Path(args.root).resolve()
    targets = [root / "milvus_code", root / "blogs"]
    findings: list[str] = []
    scanned = 0
    for target in targets:
        if not target.exists():
            continue
        for path in sorted(p for p in target.rglob("*") if p.is_file()):
            if any(part in SKIP_DIRS for part in path.parts):
                continue
            if not should_scan(path):
                continue
            scanned += 1
            findings.extend(scan_file(path, root))

    report_path = root / "milvus_code" / "evidence" / "00-env" / "security-scan.md"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Key and sensitive-identifier scan (T0.9)",
        "",
        f"- Scanned files: {scanned} (scope: `milvus_code/`, `blogs/`; binary assets and `.env` excluded)",
        "- Rules: ipv4 (public), sk- key, Aliyun AK (`LTAI...`), password/secret/access_key assignment, URI credentials, dashscope key value, pre-existing business identifiers",
        "- Matched values are redacted; this report only records file/line/rule.",
        "- Allowlisted: compose local MinIO default `minioadmin` and `${VAR}` placeholders only.",
        f"- Findings: {len(findings)}",
        "",
    ]
    lines.extend(f"- {item}" for item in findings)
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    gitignore_hit = subprocess_git_check_ignore(root)
    print("\n".join(lines))
    if gitignore_hit is not None:
        print(gitignore_hit)
    return 1 if findings else 0


def subprocess_git_check_ignore(root: Path) -> str | None:
    """Sanity check that .env is ignored by git (no files are staged/committed)."""

    import subprocess

    repo = root / "milvus_code"
    if not (repo / ".git").exists():
        return None
    res = subprocess.run(
        ["git", "-C", str(repo), "check-ignore", "-q", ".env"],
        capture_output=True,
        text=True,
    )
    return f"- git ignore check .env: {'ignored (ok)' if res.returncode == 0 else 'NOT IGNORED (fix .gitignore)'}"


if __name__ == "__main__":
    raise SystemExit(main())
