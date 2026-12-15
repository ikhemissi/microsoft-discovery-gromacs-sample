"""Reader for GROMACS EDR energy files, through pyedr (no GROMACS installation needed)."""

from __future__ import annotations

from pathlib import Path

from experiment_report.readers.series import Column, Series


def read_edr(path: Path, terms: list[str] | None = None) -> Series:
    import pyedr

    data = pyedr.edr_to_dict(str(path))
    units = pyedr.get_unit_dictionary(str(path))
    time = [float(value) for value in data.pop("Time")]
    names = [name for name in (terms or list(data)) if name in data]
    columns = [Column(name=name, unit=units.get(name) or None, values=[float(v) for v in data[name]]) for name in names]
    return Series(title=Path(path).stem, x_name="Time", x_unit=units.get("Time", "ps"), x=time, columns=columns)
