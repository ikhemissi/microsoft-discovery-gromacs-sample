"""Readers for GROMACS mdrun logs (.log) and grompp output (notes and warnings)."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

_STARTED = re.compile(r"^Started (.+?) on rank \d+ (.+)$", re.MULTILINE)
_FINISHED = re.compile(r"^Finished mdrun on rank \d+", re.MULTILINE)
_VERSION = re.compile(r"^GROMACS version:\s+(\S+)", re.MULTILINE)
_PERFORMANCE = re.compile(r"^Performance:\s+([\d.eE+-]+)\s+([\d.eE+-]+)", re.MULTILINE)
_WALL = re.compile(r"^\s+Time:\s+([\d.eE+-]+)\s+([\d.eE+-]+)", re.MULTILINE)
_CONVERGED = re.compile(r"converged to Fmax < (\S+) in (\d+) steps")
_NOT_CONVERGED = re.compile(r"did not converge to Fmax < (\S+) in (\d+) steps")
_POTENTIAL = re.compile(r"^Potential Energy\s+=\s+(\S+)", re.MULTILINE)
_MAX_FORCE = re.compile(r"^Maximum force\s+=\s+(\S+)", re.MULTILINE)
_MESSAGE = re.compile(r"^(NOTE|WARNING|ERROR) \d+ \[", re.MULTILINE)


def is_mdrun_log(path: Path) -> bool:
    try:
        with open(path, errors="replace") as handle:
            head = handle.read(4096)
    except OSError:
        return False
    return "gmx mdrun" in head


def _timestamp(text: str) -> str | None:
    try:
        return datetime.strptime(text.strip(), "%a %b %d %H:%M:%S %Y").isoformat()
    except ValueError:
        return None


def read_mdrun_log(path: Path) -> dict:
    text = Path(path).read_text(errors="replace")
    started = _STARTED.search(text)
    result: dict = {
        "gromacs_version": (match[1] if (match := _VERSION.search(text)) else None),
        "algorithm": started[1] if started else None,
        "started": _timestamp(started[2]) if started else None,
        "finished": bool(_FINISHED.search(text)) or bool(_CONVERGED.search(text) or _NOT_CONVERGED.search(text)),
        "ns_per_day": None,
        "wall_time_s": None,
        "minimization": None,
    }
    if match := _PERFORMANCE.search(text):
        result["ns_per_day"] = float(match[1])
    if match := _WALL.search(text):
        result["wall_time_s"] = float(match[2])
    converged = _CONVERGED.search(text)
    not_converged = _NOT_CONVERGED.search(text)
    if converged or not_converged:
        match = converged or not_converged
        result["minimization"] = {
            "converged": bool(converged),
            "fmax_target_kJ_mol_nm": float(match[1]),
            "steps": int(match[2]),
            "potential_kJ_mol": float(m[1]) if (m := _POTENTIAL.search(text)) else None,
            "max_force_kJ_mol_nm": float(m[1]) if (m := _MAX_FORCE.search(text)) else None,
        }
    return result


def count_messages(path: Path) -> dict[str, int]:
    """Counts numbered grompp NOTE, WARNING and ERROR blocks."""
    counts = {"notes": 0, "warnings": 0, "errors": 0}
    text = Path(path).read_text(errors="replace")
    for kind in _MESSAGE.findall(text):
        counts[{"NOTE": "notes", "WARNING": "warnings", "ERROR": "errors"}[kind]] += 1
    return counts
