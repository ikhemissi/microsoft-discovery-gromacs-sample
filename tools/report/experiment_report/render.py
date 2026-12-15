"""Build step: turns facts.json, charts and checked findings into report.qmd, then renders it with Quarto."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from experiment_report import __version__, metrics
from experiment_report.facts import CHARTS, FACTS
from experiment_report.findings import format_number, format_unit, format_value, substitute
from experiment_report.findings import read as read_findings

_SPECIAL = re.compile(r"([\\`*_{}\[\]<>#|$@~^!])")
_LINK = re.compile(r"https?://[^\s<>\"]+[^\s<>\".,;)]")
OUTCOMES = {
    "verified": ("callout-note", "Run verified"),
    "unverified": ("callout-warning", "Run not verified"),
    "incomplete": ("callout-warning", "Run incomplete"),
    "failed": ("callout-important", "Run failed"),
}


def escape(text) -> str:
    """Escapes data read from run files so that Quarto shows it verbatim."""
    value = _SPECIAL.sub(r"\\\1", str(text)).replace("\n", " ")
    return re.sub(r"^([-+]|\d+\.)(\s)", r"\\\1\2", value)


def escape_with_links(text: str) -> str:
    parts, last = [], 0
    for match in _LINK.finditer(text):
        parts.append(escape(text[last:match.start()]))
        parts.append(f"<{match[0]}>")
        last = match.end()
    parts.append(escape(text[last:]))
    return "".join(parts)


def paragraphs(text: str) -> str:
    return "\n\n".join(escape(" ".join(block.split())) for block in re.split(r"\n\s*\n", text.strip()) if block.strip())


def table(header: list[str], rows: list[list], caption: str | None = None, identifier: str | None = None) -> str:
    def cell(value) -> str:
        return "" if value is None or value == "" else escape(value)

    lines = ["| " + " | ".join(cell(h) for h in header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    lines += ["| " + " | ".join(cell(v) for v in row) + " |" for row in rows]
    if caption:
        lines += ["", f": {escape(caption)}" + (f" {{#tbl-{identifier}}}" if identifier else "")]
    return "\n".join(lines)


def quantity(value, unit: str | None = None) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (int, float)):
        return format_value({"value": value, "unit": unit})
    return str(value)


def figure(chart: dict) -> str:
    return f"![{escape(chart['caption'])}]({chart['file']}){{#fig-{chart['id'].replace('_', '-')}}}"


class Document:
    def __init__(self, facts: dict, findings: str | None) -> None:
        self.facts = facts
        self.findings = findings
        self.charts = {chart["id"]: chart for chart in facts.get("charts", [])}
        self.parts: list[str] = []

    def add(self, *blocks: str) -> None:
        self.parts.extend(block for block in blocks if block)

    def front_matter(self) -> None:
        facts = self.facts
        header = {
            "title": facts["title"],
            "subtitle": f"Experiment report: {facts['experiment']}",
            "date": facts["generated_utc"],
            "format": {
                "html": {"embed-resources": True, "format-links": False, "toc": True, "toc-depth": 2, "number-sections": True, "theme": "default",
                         "fig-align": "center"},
                "typst": {"toc": True, "toc-depth": 2, "number-sections": True, "papersize": "a4", "margin": {"x": "2cm", "y": "2cm"}},
            },
        }
        self.add("---\n" + json.dumps(header, indent=2, ensure_ascii=False) + "\n---")

    def summary(self) -> None:
        facts, run = self.facts, self.facts["run"]
        style, title = OUTCOMES[run["outcome"]]
        details = []
        if run.get("status_expected") is not None:
            details.append(f"status `{escape(run.get('status') or 'missing')}` (expected `{escape(run['status_expected'])}`)")
        for result in run.get("checksums", []):
            details.append(f"{result['checked']} files verified by {escape(result['file'])}, "
                           f"{len(result['failed'])} failed, {len(result['missing'])} missing")
        if run.get("missing"):
            details.append("missing required files: " + ", ".join(escape(name) for name in run["missing"]))
        self.add("# Summary", f"::: {{.{style}}}\n## {title}\n\n" + ("; ".join(details) or "No run status or checksums are configured.") + ".\n:::")
        if facts.get("description"):
            self.add(paragraphs(facts["description"]))
        rows = [["Experiment", facts["experiment"]], ["Run outcome", run["outcome"]]]
        if facts.get("gromacs"):
            gromacs = facts["gromacs"]
            rows.append(["GROMACS version", gromacs.get("version") or "unknown"])
            rows.append(["Stages", ", ".join(stage["name"] for stage in gromacs["stages"])])
            if (total := facts["values"].get("gromacs.simulated_time")) is not None:
                rows.append(["Simulated time", format_value(total)])
        if facts.get("knowledgeBase"):
            rows.append(["Knowledge base", facts["knowledgeBase"]])
        self.add(table(["Item", "Value"], rows))
        if facts.get("problems"):
            items = "\n".join(f"- **{escape(p['source'])}**: {escape(p['message'])}" for p in facts["problems"])
            self.add(f"::: {{.callout-warning}}\n## Problems found while reading the run\n\n{items}\n:::")

    def findings_section(self) -> None:
        self.add("# Findings")
        if self.findings:
            self.add(self.findings.strip())
        else:
            self.add("::: {.callout-note}\nNo findings were provided. The sections below report computed results only.\n:::")

    def results(self) -> None:
        if not self.facts.get("series"):
            return
        self.add("# Results")
        for identifier, series in self.facts["series"].items():
            self.add(f"## {escape(series['title'])} {{#sec-{identifier.replace('_', '-')}}}")
            if identifier in self.charts:
                self.add(figure(self.charts[identifier]))
            rows = []
            for name, column in series["columns"].items():
                for metric, result in column["metrics"].items():
                    rows.append([name, metrics.label(metric), quantity(result["value"], result["unit"])])
            if rows:
                self.add(table(["Column", "Metric", "Value"], rows, f"Metrics computed from {series['file']}.", identifier))

    def gromacs(self) -> None:
        gromacs = self.facts.get("gromacs")
        if not gromacs:
            return
        self.add("# Simulation stages", f"GROMACS {escape(gromacs.get('version') or 'version unknown')}. "
                 "Parameters come from each stage's MDP file as processed by grompp.")
        rows = []
        for stage in gromacs["stages"]:
            rows.append([stage["name"], stage.get("integrator"), quantity(stage.get("dt_ps")), quantity(stage.get("nsteps")),
                         quantity(stage.get("duration_ps")), quantity(stage.get("ref_t_K")), stage.get("pcoupl"),
                         quantity(stage.get("ref_p_bar")), quantity(stage.get("position_restraints")),
                         quantity(stage.get("finished")), quantity(stage.get("ns_per_day"))])
        self.add(table(["Stage", "Integrator", "dt (ps)", "Steps", "Length (ps)", "T (K)",
                        "P coupling", "P (bar)", "Restraints", "Finished", "ns/day"],
                       rows, "Stage parameters and execution. T and P are reference values; restraints come from -DPOSRES.", "stages"))
        for stage in gromacs["stages"]:
            if result := stage.get("minimization_result"):
                state = "converged" if result["converged"] else "did not converge"
                self.add(f"## Minimization: {escape(stage['name'])}",
                         f"{escape(stage.get('algorithm') or 'Minimization')} {state} to a maximum force below "
                         f"{quantity(result['fmax_target_kJ_mol_nm'], 'kJ/mol/nm')} in {quantity(result['steps'])} steps. "
                         f"Final potential energy {quantity(result['potential_kJ_mol'], 'kJ/mol')}, "
                         f"maximum force {quantity(result['max_force_kJ_mol_nm'], 'kJ/mol/nm')}.")
                if (chart := self.charts.get(f"{stage['name']}_potential")) is not None:
                    self.add(figure(chart))
        if gromacs.get("energy"):
            self.add("## Energy terms")
            if "energy" in self.charts:
                self.add(figure(self.charts["energy"]))
            rows = []
            for stage, terms in gromacs["energy"].items():
                for term, data in terms.items():
                    found = data["metrics"]
                    rows.append([stage, term] + [quantity(found[m]["value"], found[m]["unit"]) if m in found else ""
                                                 for m in ("mean", "std", "drift")])
            self.add(table(["Stage", "Term", "Mean", "Standard deviation", "Linear drift"], rows,
                           "Energy terms per stage, from the EDR files.", "energy"))
        if gromacs.get("messages"):
            rows = [[stage, counts["notes"], counts["warnings"], counts["errors"]] for stage, counts in gromacs["messages"].items()]
            self.add("## Preprocessing messages",
                     table(["Stage", "Notes", "Warnings", "Errors"], rows, "grompp notes, warnings and errors per stage.", "messages"))

    def tables(self) -> None:
        if not self.facts.get("tables"):
            return
        self.add("# Tables")
        for identifier, data in self.facts["tables"].items():
            self.add(table(data["columns"], data["rows"], data.get("caption") or data["file"], identifier))

    def integrity(self) -> None:
        run = self.facts["run"]
        self.add("# Integrity and provenance")
        if run.get("checksums"):
            rows = [[r["file"], r["checked"], ", ".join(r["failed"]) or "none", ", ".join(r["missing"]) or "none", quantity(r["ok"])]
                    for r in run["checksums"]]
            self.add(table(["Checksum file", "Files verified", "Failed", "Missing", "Passed"], rows,
                           "Output checksums verified by the report engine.", "checksums"))
        for name, values in run.get("provenance", {}).items():
            self.add(table(["Key", "Value"], [[key, value] for key, value in values.items()], f"Provenance from {name}.",
                           f"provenance-{re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')}"))

    def limits(self) -> None:
        self.add("# Limits", f"::: {{.callout-important}}\n## Read before interpreting\n\n{paragraphs(self.facts['limits'])}\n:::")

    def references(self) -> None:
        if self.facts.get("references"):
            self.add("# References", "\n".join(f"{index}. {escape_with_links(reference)}"
                                               for index, reference in enumerate(self.facts["references"], start=1)))

    def about(self) -> None:
        facts = self.facts
        profile = facts["profile"]
        rows = [["Engine", f"{facts['engine']['name']} {facts['engine']['version']}"],
                ["Profile", profile["file"] + (f" (extends {profile['extends']})" if profile.get("extends") else "")],
                ["Profile SHA-256", f"{profile['sha256'][:16]}… (full value in facts.json)"],
                ["Generated (UTC)", facts["generated_utc"]]]
        self.add("# About this report", table(["Item", "Value"], rows, "Report provenance.", "about"),
                 "Every value in this report is computed by the engine and stored in facts.json; findings refer to "
                 "these values through placeholders.")

    def render(self) -> str:
        self.front_matter()
        self.summary()
        self.findings_section()
        self.results()
        self.gromacs()
        self.tables()
        self.integrity()
        self.limits()
        self.references()
        self.about()
        return "\n\n".join(self.parts) + "\n"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def quarto_version(quarto: str) -> str:
    return subprocess.run([quarto, "--version"], check=True, capture_output=True, text=True).stdout.strip()


def build(analysis: Path, output: Path, findings: Path | None = None, quarto: str = "quarto") -> dict:
    analysis, output = Path(analysis), Path(output)
    facts = json.loads((analysis / FACTS).read_text())
    raw_findings = read_findings(findings) if findings else None
    findings_text = substitute(raw_findings, facts["values"]) if findings else None
    version = quarto_version(quarto)

    if output.resolve() != analysis.resolve():
        output.mkdir(parents=True, exist_ok=False)
        shutil.copy2(analysis / FACTS, output / FACTS)
        if (analysis / CHARTS).is_dir():
            shutil.copytree(analysis / CHARTS, output / CHARTS)
    if findings:
        (output / "findings.md").write_text(raw_findings)
    (output / "report.qmd").write_text(Document(facts, findings_text).render())

    environment = {**os.environ, "QUARTO_PRINT_STACK": "true"}
    for target in ("html", "typst"):
        subprocess.run([quarto, "render", "report.qmd", "--to", target], cwd=output, check=True, env=environment)
    shutil.rmtree(output / ".quarto", ignore_errors=True)
    for name in ("report.html", "report.pdf"):
        if not (output / name).is_file():
            raise RuntimeError(f"Quarto did not produce {name}")

    provenance = {
        "engine": f"experiment-report {__version__}",
        "quarto": version,
        "generated_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "experiment": facts["experiment"],
        "run_outcome": facts["run"]["outcome"],
        "profile_sha256": facts["profile"]["sha256"],
        "facts_sha256": _sha256(output / FACTS),
        "findings_sha256": _sha256(output / "findings.md") if findings else "none",
    }
    (output / "report-provenance.txt").write_text("".join(f"{key}={value}\n" for key, value in provenance.items()))
    files = sorted(path for path in output.rglob("*") if path.is_file() and path.name != "report-SHA256SUMS")
    (output / "report-SHA256SUMS").write_text("".join(f"{_sha256(path)}  {path.relative_to(output)}\n" for path in files))
    return {"output": str(output), "outcome": facts["run"]["outcome"], "files": [str(path.relative_to(output)) for path in files]}


def values_table(facts: dict) -> str:
    """Lists the placeholders a findings author can use."""
    lines = ["| Placeholder | Value | Meaning |", "|---|---|---|"]
    for key, entry in facts["values"].items():
        lines.append(f"| `[[ {key} ]]` | {escape(format_value(entry))} | {escape(entry['label'])} |")
    return "\n".join(lines) + "\n"


__all__ = ["build", "values_table", "escape", "format_number", "format_unit"]
