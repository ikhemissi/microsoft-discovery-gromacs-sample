"""Matplotlib charts written as SVG (text converted to paths, so HTML and PDF render identically)."""

from __future__ import annotations

import re
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402

from experiment_report.readers.series import Column, Series  # noqa: E402

plt.rcParams.update(
    {
        "svg.fonttype": "path",
        "svg.hashsalt": "experiment-report",
        "figure.dpi": 100,
        "font.size": 9,
        "axes.grid": True,
        "grid.alpha": 0.3,
        "axes.spines.top": False,
        "axes.spines.right": False,
    }
)
WIDTH = 7.0


def axis_label(name: str, unit: str | None) -> str:
    if unit:
        unit = re.sub(r"\^(-?\d+)", r"$^{\1}$", unit)
    return f"{name} ({unit})" if unit else name


def _save(figure, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    figure.tight_layout()
    figure.savefig(path, format="svg", metadata={"Date": None})
    plt.close(figure)


def series_chart(series: Series, columns: list[Column], title: str, path: Path) -> None:
    """One panel when all columns share a unit, otherwise one stacked panel per column."""
    shared = len({column.unit for column in columns}) == 1
    panels = 1 if shared else len(columns)
    figure, axes = plt.subplots(panels, 1, figsize=(WIDTH, 2.6 if shared else 1.9 * panels), sharex=True, squeeze=False)
    for index, column in enumerate(columns):
        axis = axes[0 if shared else index][0]
        axis.plot(series.x, column.values, linewidth=1.2, label=column.name)
        if shared:
            axis.set_ylabel(axis_label(columns[0].name if len(columns) == 1 else "", column.unit).strip())
        else:
            axis.set_ylabel(axis_label(column.name, column.unit))
    if shared and len(columns) > 1:
        axes[0][0].legend(frameon=False, ncols=min(4, len(columns)))
    axes[-1][0].set_xlabel(axis_label(series.x_name, series.x_unit))
    axes[0][0].set_title(title)
    _save(figure, path)


def staged_chart(stages: list[tuple[str, Series]], terms: list[str], title: str, path: Path) -> None:
    """Puts consecutive stages end to end on one time axis, with a dashed line at each boundary."""
    present = [term for term in terms if any(term in {c.name for c in series.columns} for _, series in stages)]
    if not present:
        raise ValueError("none of the requested terms are present")
    columns = 2 if len(present) > 2 else 1
    rows = -(-len(present) // columns)
    figure, grid = plt.subplots(rows, columns, figsize=(WIDTH, (2.3 if columns == 2 else 1.9) * rows), sharex=True, squeeze=False)
    cells = list(grid.flatten())
    for spare in cells[len(present):]:
        spare.set_visible(False)
    axes = [[axis] for axis in cells[: len(present)]]
    offset = 0.0
    boundaries = []
    unit = stages[0][1].x_unit
    # One colour per stage across all panels, even where a stage lacks a term (NVT has no density).
    colours = {stage: f"C{index}" for index, (stage, _) in enumerate(stages)}
    for stage, series in stages:
        times = [offset + t - series.x[0] for t in series.x]
        by_name = {column.name: column for column in series.columns}
        for index, term in enumerate(present):
            if term in by_name:
                axes[index][0].plot(times, by_name[term].values, linewidth=1.1, label=stage, color=colours[stage])
        boundaries.append((offset, stage))
        offset = times[-1] if times else offset
    for index, term in enumerate(present):
        column_unit = next((c.unit for _, s in stages for c in s.columns if c.name == term), None)
        axis = axes[index][0]
        axis.set_ylabel(axis_label(term, column_unit))
        for start, _ in boundaries[1:]:
            axis.axvline(start, color="grey", linestyle="--", linewidth=0.8)
    handles = [Line2D([], [], color=colour, linewidth=1.1, label=stage) for stage, colour in colours.items()]
    axes[0][0].legend(handles=handles, frameon=False, ncols=len(stages), fontsize=8)
    for axis in axes[-columns:]:
        axis[0].set_xlabel(axis_label("Time across stages", unit))
        axis[0].xaxis.set_tick_params(labelbottom=True)
    figure.suptitle(title)
    _save(figure, path)


def minimization_chart(series: Series, term: str, title: str, path: Path) -> None:
    column = series.select([term])[0]
    figure, axis = plt.subplots(figsize=(WIDTH, 2.4))
    axis.plot(series.x, column.values, linewidth=1.2)
    axis.set_xlabel("Step")
    axis.set_ylabel(axis_label(term, column.unit))
    axis.set_title(title)
    _save(figure, path)
