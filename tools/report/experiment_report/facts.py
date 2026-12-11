"""Analysis step: reads a run folder as a profile describes it, and writes facts.json and charts."""

from __future__ import annotations

import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path

from experiment_report import __version__, charts, metrics
from experiment_report import profile as profiles
from experiment_report.readers import checksums, delimited, keyvalue, xvg
from experiment_report.readers.gromacs import edr, logs, mdp
from experiment_report.readers.series import Series

FACTS = "facts.json"
CHARTS = "charts"


def slug(text: str) -> str:
    value = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return value if value and value[0].isalpha() else f"v_{value}"


class Values:
    """Every number a report or a finding may show, addressed by a dotted key such as rmsd.final."""

    def __init__(self) -> None:
        self.items: dict[str, dict] = {}

    def add(self, key: str, value, unit: str | None, label: str) -> None:
        if value is None or isinstance(value, bool):
            return
        if isinstance(value, float) and not math.isfinite(value):
            return
        self.items[key] = {"value": value, "unit": unit, "label": label}


class Analysis:
    def __init__(self, run: Path, profile: dict, output: Path) -> None:
        self.run = run
        self.profile = profile
        self.output = output
        self.values = Values()
        self.problems: list[dict] = []
        self.charts: list[dict] = []

    def problem(self, source: str, error: Exception | str) -> None:
        self.problems.append({"source": source, "message": str(error)})

    def path(self, name: str) -> Path:
        target = (self.run / name).resolve()
        if not target.is_relative_to(self.run):
            raise ValueError(f"{name} is outside the run folder")
        return target

    def chart(self, identifier: str, title: str, caption: str, draw) -> None:
        relative = f"{CHARTS}/{identifier}.svg"
        try:
            draw(self.output / relative)
        except Exception as error:  # a chart failure must not hide the rest of the report
            self.problem(f"chart {identifier}", error)
            return
        self.charts.append({"id": identifier, "file": relative, "title": title, "caption": caption})

    def run_section(self) -> dict:
        spec = self.profile.get("run", {})
        section: dict = {"status": None, "status_expected": None, "status_ok": None, "checksums": [], "missing": [], "provenance": {}}
        if status := spec.get("status"):
            section["status_expected"] = status["expect"]
            try:
                section["status"] = self.path(status["file"]).read_text().strip().splitlines()[0]
            except (OSError, IndexError) as error:
                self.problem(status["file"], error)
            section["status_ok"] = section["status"] == status["expect"]
        for sums in spec.get("checksums", []):
            result = checksums.verify(self.run, sums)
            section["checksums"].append(result)
            self.values.add(f"run.checksums.{slug(sums)}.checked", result["checked"], None, f"Files verified by {sums}")
        for name in spec.get("required", []):
            if not self.path(name).is_file():
                section["missing"].append(name)
        for name in spec.get("provenance", []):
            try:
                section["provenance"][name] = keyvalue.read_key_values(self.path(name))
            except OSError as error:
                self.problem(name, error)

        if section["status_ok"] is False:
            outcome = "failed"
        elif section["missing"] or any(not result["ok"] for result in section["checksums"]):
            outcome = "incomplete"
        elif section["status_ok"] or section["checksums"]:
            outcome = "verified"
        else:
            outcome = "unverified"
        section["outcome"] = outcome
        return section

    def read_series(self, spec: dict) -> Series:
        path = self.path(spec["file"])
        kind = spec.get("format") or path.suffix.lstrip(".").lower()
        if kind == "xvg":
            return xvg.read_xvg(path)
        return delimited.read_series(path, kind, spec.get("x"))

    def series_section(self) -> dict:
        section = {}
        for spec in self.profile.get("series", []):
            identifier = spec["id"]
            try:
                series = self.read_series(spec)
                columns = series.select(spec.get("columns"))
            except Exception as error:
                self.problem(spec["file"], error)
                continue
            title = spec.get("title") or series.title
            increasing = all(b > a for a, b in zip(series.x, series.x[1:]))
            if not increasing:
                self.problem(spec["file"], f"{series.x_name} values are not strictly increasing; they may be rounded in the file")
            entry = {"file": spec["file"], "title": title, "caption": spec.get("caption"), "x_name": series.x_name,
                     "x_unit": series.x_unit, "x_increasing": increasing, "points": len(series.x), "columns": {}}
            for column in columns:
                prefix = identifier if len(columns) == 1 else f"{identifier}.{slug(column.name)}"
                entry["columns"][column.name] = {"unit": column.unit, "key": prefix, "metrics": {}}
                for name in spec.get("metrics", []):
                    try:
                        value, unit = metrics.compute(name, series.x, column.values, column.unit, series.x_unit)
                    except ValueError as error:
                        self.problem(f"{spec['file']} {column.name} {name}", error)
                        continue
                    entry["columns"][column.name]["metrics"][name] = {"value": value, "unit": unit}
                    self.values.add(f"{prefix}.{name}", value, unit, f"{metrics.label(name)} of {column.name}")
            section[identifier] = entry
            if spec.get("chart", True):
                caption = spec.get("caption") or f"{title}, from {spec['file']}."
                self.chart(identifier, title, caption, lambda path, s=series, c=columns, t=title: charts.series_chart(s, c, t, path))
        return section

    def tables_section(self) -> dict:
        section = {}
        for spec in self.profile.get("tables", []):
            try:
                header, rows = delimited.read_table(self.path(spec["file"]), spec.get("format"))
            except Exception as error:
                self.problem(spec["file"], error)
                continue
            section[spec["id"]] = {"file": spec["file"], "caption": spec.get("caption"), "columns": header, "rows": rows}
        return section

    def find(self, pattern, stage: str) -> Path | None:
        for candidate in [pattern] if isinstance(pattern, str) else pattern:
            path = self.path(candidate.format(stage=stage))
            if path.is_file():
                return path
        return None

    def stage_names(self, spec: dict) -> list[str]:
        if spec.get("stages", "auto") != "auto":
            return list(spec["stages"])
        found = []
        for path in sorted(self.run.glob("*.log")):
            if logs.is_mdrun_log(path):
                found.append((logs.read_mdrun_log(path).get("started") or "~", path.stem))
        return [name for _, name in sorted(found)]

    def gromacs_section(self) -> dict | None:
        spec = self.profile.get("gromacs")
        if spec is None:
            return None
        files = spec.get("files", {})
        energy_spec = spec.get("energy", {})
        terms = energy_spec.get("terms", [])
        section: dict = {"version": None, "stages": [], "energy": {}, "messages": {}}
        dynamics: list[tuple[str, Series]] = []
        simulated = 0.0
        for stage in self.stage_names(spec):
            key = f"stages.{slug(stage)}"
            entry: dict = {"name": stage, "files": {}}
            if path := self.find(files.get("mdp", "{stage}.mdp"), stage):
                entry["files"]["mdp"] = path.name
                entry.update(mdp.summarize(mdp.read_mdp(path)))
            else:
                self.problem(stage, "no MDP file found")
            if path := self.find(files.get("log", "{stage}.log"), stage):
                entry["files"]["log"] = path.name
                log = logs.read_mdrun_log(path)
                section["version"] = section["version"] or log["gromacs_version"]
                entry.update({k: log[k] for k in ("started", "finished", "ns_per_day", "wall_time_s", "algorithm")})
                if log["minimization"]:
                    entry["minimization_result"] = log["minimization"]
            else:
                entry["finished"] = False
                self.problem(stage, "no mdrun log found")
            if files.get("preprocess") and (path := self.find(files["preprocess"], stage)):
                section["messages"][stage] = logs.count_messages(path)

            for field, name, unit, label in (("dt_ps", "dt", "ps", "Time step"), ("nsteps", "nsteps", None, "Number of steps"),
                                             ("duration_ps", "duration", "ps", "Duration"),
                                             ("ref_t_K", "ref_t", "K", "Reference temperature"),
                                             ("ref_p_bar", "ref_p", "bar", "Reference pressure"),
                                             ("ns_per_day", "ns_per_day", "ns/day", "Performance"),
                                             ("wall_time_s", "wall_time", "s", "Wall time")):
                self.values.add(f"{key}.{name}", entry.get(field), unit, f"{label} of stage {stage}")
            if result := entry.get("minimization_result"):
                self.values.add(f"{key}.steps", result["steps"], None, f"Minimization steps of stage {stage}")
                self.values.add(f"{key}.potential", result["potential_kJ_mol"], "kJ/mol", f"Final potential energy of stage {stage}")
                self.values.add(f"{key}.max_force", result["max_force_kJ_mol_nm"], "kJ/mol/nm", f"Final maximum force of stage {stage}")
            if entry.get("finished") and entry.get("duration_ps"):
                simulated += entry["duration_ps"]
            section["stages"].append(entry)

            path = self.find(files.get("edr", "{stage}.edr"), stage)
            if not path:
                continue
            entry["files"]["edr"] = path.name
            try:
                energy = edr.read_edr(path, terms)
            except Exception as error:
                self.problem(path.name, error)
                continue
            if entry.get("minimization"):
                if any(column.name == "Potential" for column in energy.columns):
                    self.chart(f"{slug(stage)}_potential", f"Potential energy during {stage}",
                               f"Potential energy at each {stage} step, from {path.name}.",
                               lambda p, s=energy, t=stage: charts.minimization_chart(s, "Potential", f"Potential energy during {t}", p))
                continue
            dynamics.append((stage, energy))
            section["energy"][stage] = {}
            for column in energy.columns:
                section["energy"][stage][column.name] = {"unit": column.unit, "metrics": {}}
                for name in energy_spec.get("metrics", []):
                    try:
                        value, unit = metrics.compute(name, energy.x, column.values, column.unit, energy.x_unit)
                    except ValueError as error:
                        self.problem(f"{path.name} {column.name} {name}", error)
                        continue
                    section["energy"][stage][column.name]["metrics"][name] = {"value": value, "unit": unit}
                    self.values.add(f"energy.{slug(stage)}.{slug(column.name)}.{name}", value, unit,
                                    f"{metrics.label(name)} of {column.name} during {stage}")
        self.values.add("gromacs.simulated_time", simulated, "ps", "Simulated time across completed dynamics stages")
        if dynamics and terms:
            stage_list = ", ".join(stage for stage, _ in dynamics)
            self.chart("energy", "Energy terms across stages", f"{', '.join(terms)} across the {stage_list} stages, from their EDR files.",
                       lambda p: charts.staged_chart(dynamics, terms, "Energy terms across stages", p))
        return section


def analyse(run: Path, profile_path: Path, output: Path) -> dict:
    run = Path(run).resolve()
    if not run.is_dir():
        raise ValueError(f"Run folder {run} does not exist")
    output = Path(output)
    profile, profile_sha256 = profiles.load(profile_path)
    output.mkdir(parents=True, exist_ok=False)
    analysis = Analysis(run, profile, output)
    facts = {
        "schemaVersion": 1,
        "engine": {"name": "experiment-report", "version": __version__},
        "generated_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "experiment": profile["experiment"],
        "title": profile["title"],
        "description": profile.get("description"),
        "profile": {"file": Path(profile_path).name, "sha256": profile_sha256, "extends": profile.get("extends"), "merged": profile},
        "run": analysis.run_section(),
        "series": analysis.series_section(),
        "tables": analysis.tables_section(),
        "gromacs": analysis.gromacs_section(),
        "limits": profile["limits"].strip(),
        "references": profile.get("references", []),
        "knowledgeBase": profile.get("knowledgeBase"),
    }
    facts["charts"] = analysis.charts
    facts["values"] = analysis.values.items
    facts["problems"] = analysis.problems
    (output / FACTS).write_text(json.dumps(facts, indent=2) + "\n")
    return facts
