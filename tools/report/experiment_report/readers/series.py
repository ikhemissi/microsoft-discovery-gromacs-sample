"""Format-independent representation of a data series: one x axis and one or more y columns."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Column:
    name: str
    unit: str | None
    values: list[float]


@dataclass
class Series:
    title: str
    x_name: str
    x_unit: str | None
    x: list[float]
    columns: list[Column] = field(default_factory=list)
    subtitle: str = ""

    def select(self, names: list[str] | None) -> list[Column]:
        if not names:
            return list(self.columns)
        by_name = {column.name: column for column in self.columns}
        missing = [name for name in names if name not in by_name]
        if missing:
            available = ", ".join(by_name)
            raise ValueError(f"Unknown column(s) {', '.join(missing)}; available: {available}")
        return [by_name[name] for name in names]
