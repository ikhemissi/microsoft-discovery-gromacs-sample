"""Summary statistics computed from a series. Every metric returns a value and its unit."""

from __future__ import annotations

import re

import numpy as np

_LAST = re.compile(r"^mean_last_(\d+)pct$")

LABELS = {
    "initial": "Initial value",
    "final": "Final value",
    "mean": "Mean",
    "std": "Standard deviation",
    "min": "Minimum",
    "max": "Maximum",
    "drift": "Linear drift",
}


def label(name: str) -> str:
    if match := _LAST.match(name):
        return f"Mean over the last {match[1]} %"
    return LABELS[name]


def compute(name: str, x: list[float], y: list[float], y_unit: str | None, x_unit: str | None) -> tuple[float, str | None]:
    values = np.asarray(y, dtype=float)
    if values.size == 0:
        raise ValueError("empty series")
    if name == "initial":
        return float(values[0]), y_unit
    if name == "final":
        return float(values[-1]), y_unit
    if name == "mean":
        return float(values.mean()), y_unit
    if name == "std":
        return float(values.std(ddof=1) if values.size > 1 else 0.0), y_unit
    if name == "min":
        return float(values.min()), y_unit
    if name == "max":
        return float(values.max()), y_unit
    if name == "drift":
        times = np.asarray(x, dtype=float)
        if values.size < 2 or np.ptp(times) == 0:
            raise ValueError("drift needs at least two distinct x values")
        if not np.all(np.diff(times) > 0):
            raise ValueError("x values are not strictly increasing (probably rounded in the file), so drift is not computed")
        slope = float(np.polyfit(times, values, 1)[0])
        unit = f"{y_unit or '1'}/{x_unit}" if x_unit else y_unit
        return slope, unit
    if match := _LAST.match(name):
        count = max(1, int(round(values.size * int(match[1]) / 100)))
        return float(values[-count:].mean()), y_unit
    raise ValueError(f"unknown metric {name!r}")
