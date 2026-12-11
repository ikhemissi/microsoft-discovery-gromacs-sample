"""Reader for GROMACS MDP parameter files and a summary of the parameters that define a stage."""

from __future__ import annotations

from pathlib import Path

MINIMIZERS = {"steep", "cg", "l-bfgs"}


def _key(name: str) -> str:
    return name.strip().lower().replace("_", "-")


def read_mdp(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in Path(path).read_text().splitlines():
        line = line.split(";", 1)[0].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[_key(key)] = value.strip()
    return values


def _number(value: str | None) -> float | None:
    try:
        return float(value.split()[0]) if value else None
    except ValueError:
        return None


def summarize(mdp: dict[str, str]) -> dict:
    """Parameters a scientist checks first. Durations are in ps, temperatures in K, pressures in bar."""
    integrator = mdp.get("integrator", "md")
    minimization = integrator in MINIMIZERS
    dt = None if minimization else _number(mdp.get("dt"))
    nsteps = _number(mdp.get("nsteps"))
    tcoupl = mdp.get("tcoupl", "no")
    pcoupl = mdp.get("pcoupl", "no")
    defines = mdp.get("define", "").split()
    return {
        "integrator": integrator,
        "minimization": minimization,
        "dt_ps": dt,
        "nsteps": int(nsteps) if nsteps is not None else None,
        "duration_ps": dt * nsteps if dt is not None and nsteps is not None and nsteps >= 0 else None,
        "tcoupl": tcoupl,
        "ref_t_K": None if minimization or tcoupl.lower() == "no" else _number(mdp.get("ref-t")),
        "pcoupl": pcoupl,
        "ref_p_bar": None if minimization or pcoupl.lower() == "no" else _number(mdp.get("ref-p")),
        "defines": defines,
        "position_restraints": any(define.upper().startswith("-DPOSRES") for define in defines),
        "constraints": mdp.get("constraints", "none"),
        "coulombtype": mdp.get("coulombtype"),
    }
