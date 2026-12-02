"""Detector de hosts, puertos, buckets y rutas locales embebidos en el código (objetivo 6)."""

from __future__ import annotations

import ast
import re

_PATTERNS = [
    re.compile(r"\blocalhost\b"),
    re.compile(r"\b127\.0\.0\.1\b"),
    re.compile(r"caudal-minio"),
    re.compile(r"\b[a-z0-9][a-z0-9.-]*:\d{2,5}\b"),
    re.compile(r"s3://"),
    re.compile(r"\blanding-drop\b"),
    re.compile(r"\bpartner-exports\b"),
    re.compile(r"^(/home/|/mnt/|/tmp/|[A-Za-z]:\\)"),
]


def find_hardcoding(source: str, filename: str) -> list[str]:
    """Una línea `archivo:línea: literal` por cada string sospechoso."""
    problems = []
    for node in ast.walk(ast.parse(source, filename)):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if any(p.search(node.value) for p in _PATTERNS):
                problems.append(f"{filename}:{node.lineno}: {node.value!r}")
    return problems
