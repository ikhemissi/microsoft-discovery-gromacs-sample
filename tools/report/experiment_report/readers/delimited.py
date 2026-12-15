"""Readers for CSV and TSV files: as a table, or as a numeric series."""

from __future__ import annotations

import csv
from pathlib import Path

from experiment_report.readers.series import Column, Series
from experiment_report.readers.xvg import split_label


def _delimiter(path: Path, format: str | None) -> str:
    kind = (format or Path(path).suffix.lstrip(".")).lower()
    if kind == "tsv":
        return "\t"
    if kind == "csv":
        return ","
    raise ValueError(f"{path}: unsupported table format {kind!r} (use csv or tsv)")


def read_table(path: Path, format: str | None = None) -> tuple[list[str], list[list[str]]]:
    with open(path, newline="") as handle:
        rows = [row for row in csv.reader(handle, delimiter=_delimiter(path, format)) if row]
    if not rows:
        raise ValueError(f"{path}: empty table")
    header, body = rows[0], rows[1:]
    width = len(header)
    return header, [row + [""] * (width - len(row)) for row in body]


def read_series(path: Path, format: str | None = None, x: str | None = None) -> Series:
    """Header cells may carry units in parentheses, for example "time (ps)"."""
    header, body = read_table(path, format)
    x_index = header.index(x) if x else 0
    try:
        numeric = [[float(cell) for cell in row] for row in body]
    except ValueError as error:
        raise ValueError(f"{path}: series files must be fully numeric") from error
    x_name, x_units = split_label(header[x_index])
    columns = []
    for index, label in enumerate(header):
        if index == x_index:
            continue
        name, units = split_label(label)
        columns.append(Column(name=name, unit=units[0] if units else None, values=[row[index] for row in numeric]))
    return Series(
        title=Path(path).stem,
        x_name=x_name,
        x_unit=x_units[0] if x_units else None,
        x=[row[x_index] for row in numeric],
        columns=columns,
    )
