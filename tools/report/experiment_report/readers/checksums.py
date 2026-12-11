"""Verifies sha256sum-format checksum files without following paths outside the run directory."""

from __future__ import annotations

import hashlib
from pathlib import Path


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def verify(directory: Path, sums_file: str) -> dict:
    root = Path(directory).resolve()
    result = {"file": sums_file, "ok": False, "checked": 0, "failed": [], "missing": []}
    sums_path = root / sums_file
    if not sums_path.is_file():
        result["missing"].append(sums_file)
        return result
    for line in sums_path.read_text().splitlines():
        if not line.strip():
            continue
        expected, _, name = line.partition("  ")
        name = name.strip().lstrip("*")
        target = (root / name).resolve()
        if not name or not target.is_relative_to(root):
            result["failed"].append(name or line)
            continue
        if not target.is_file():
            result["missing"].append(name)
            continue
        result["checked"] += 1
        if sha256(target) != expected.strip().lower():
            result["failed"].append(name)
    result["ok"] = result["checked"] > 0 and not result["failed"] and not result["missing"]
    return result
