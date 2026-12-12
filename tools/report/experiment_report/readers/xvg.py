"""Reader for XVG files (Grace format) written by GROMACS analysis commands."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from experiment_report.readers.series import Column, Series

_GRACE_SUBSCRIPT = re.compile(r"[\\/]s(.*?)[\\/]N")
_GRACE_ESCAPE = re.compile(r"\\[a-zA-Z0-9]")
_UNIT = re.compile(r"\(([^()]*)\)")


def _clean(text: str) -> str:
    return _GRACE_ESCAPE.sub("", _GRACE_SUBSCRIPT.sub(r"_\1", text)).strip()


def split_label(label: str) -> tuple[str, list[str]]:
    """Split "RMSD (nm)" into ("RMSD", ["nm"]); "(K), (bar)" gives ("", ["K", "bar"])."""
    units = [unit.strip() for unit in _UNIT.findall(label)]
    name = _UNIT.sub("", label).strip(" ,")
    return _clean(name), units


@dataclass
class _Header:
    title: str = ""
    subtitle: str = ""
    x_label: str = ""
    y_label: str = ""


def read_xvg(path: Path) -> Series:
    header = _Header()
    legends: dict[int, str] = {}
    rows: list[list[float]] = []
    for number, raw in enumerate(Path(path).read_text().splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith(("#", "&")):
            continue
        if line.startswith("@"):
            if match := re.match(r'@\s*(title|subtitle)\s+"(.*)"', line):
                setattr(header, match[1], _clean(match[2]))
            elif match := re.match(r'@\s*([xy])axis\s+label\s+"(.*)"', line):
                setattr(header, f"{match[1]}_label", match[2])
            elif match := re.match(r'@\s*s(\d+)\s+legend\s+"(.*)"', line):
                legends[int(match[1])] = _clean(match[2])
            continue
        try:
            rows.append([float(value) for value in line.split()])
        except ValueError as error:
            raise ValueError(f"{path}:{number}: not a numeric row") from error
    if not rows:
        raise ValueError(f"{path}: no data rows")
    width = len(rows[0])
    if width < 2 or any(len(row) != width for row in rows):
        raise ValueError(f"{path}: rows must all have the same number of columns (at least two)")

    count = width - 1
    x_name, x_units = split_label(header.x_label)
    y_name, y_units = split_label(header.y_label)
    if len(y_units) == count:
        units: list[str | None] = list(y_units)
    elif len(y_units) == 1:
        units = y_units * count
    else:
        units = [None] * count

    columns = []
    for index in range(count):
        name = legends.get(index) or (y_name if count == 1 and y_name else None) or header.title or f"y{index}"
        columns.append(Column(name=name, unit=units[index], values=[row[index + 1] for row in rows]))
    return Series(
        title=header.title or y_name or Path(path).stem,
        subtitle=header.subtitle,
        x_name=x_name or "x",
        x_unit=x_units[0] if x_units else None,
        x=[row[0] for row in rows],
        columns=columns,
    )
