"""Command line: analyse a run, build a report from an analysis, or both in one call."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from experiment_report import __version__, profile
from experiment_report.facts import analyse
from experiment_report.findings import FindingsError, check
from experiment_report.findings import read as read_findings
from experiment_report.render import build, values_table

VALUES = "values.md"


def _analyse(arguments) -> dict:
    facts = analyse(arguments.run, arguments.profile, arguments.output)
    (Path(arguments.output) / VALUES).write_text(values_table(facts))
    return {"output": str(arguments.output), "outcome": facts["run"]["outcome"], "problems": facts["problems"],
            "values": len(facts["values"]), "charts": [chart["file"] for chart in facts["charts"]]}


def _build(arguments) -> dict:
    return build(arguments.analysis, arguments.output, arguments.findings, arguments.quarto)


def _render(arguments) -> dict:
    summary = _analyse(arguments)
    result = build(arguments.output, arguments.output, arguments.findings, arguments.quarto)
    return {**result, "problems": summary["problems"]}


def _check_findings(arguments) -> dict:
    values = json.loads((Path(arguments.analysis) / "facts.json").read_text())["values"]
    problems = check(read_findings(arguments.findings), values)
    if problems:
        raise FindingsError(problems)
    return {"findings": str(arguments.findings), "ok": True}


def _validate(arguments) -> dict:
    merged, sha256 = profile.load(arguments.profile)
    return {"profile": str(arguments.profile), "sha256": sha256, "extends": merged.get("extends"), "valid": True}


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="experiment-report", description=__doc__)
    root.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = root.add_subparsers(dest="command", required=True)

    def run_options(command):
        command.add_argument("--run", type=Path, required=True, help="Run output folder (read only).")
        command.add_argument("--profile", type=Path, required=True, help="Report profile (report.yaml).")
        command.add_argument("--output", type=Path, required=True, help="New folder; must not exist.")

    def build_options(command):
        command.add_argument("--findings", type=Path, help="Markdown findings with [[ key ]] placeholders.")
        command.add_argument("--quarto", default="quarto", help="Quarto executable.")

    command = commands.add_parser("analyse", help="Write facts.json, values.md and charts.")
    run_options(command)
    command.set_defaults(handler=_analyse)

    command = commands.add_parser("build", help="Render report.html and report.pdf from an analysis folder.")
    command.add_argument("--analysis", type=Path, required=True, help="Folder written by analyse.")
    command.add_argument("--output", type=Path, required=True, help="New folder; must not exist.")
    build_options(command)
    command.set_defaults(handler=_build)

    command = commands.add_parser("render", help="analyse and build in one call.")
    run_options(command)
    build_options(command)
    command.set_defaults(handler=_render)

    command = commands.add_parser("check-findings", help="Check findings against an analysis without rendering.")
    command.add_argument("--analysis", type=Path, required=True)
    command.add_argument("--findings", type=Path, required=True)
    command.set_defaults(handler=_check_findings)

    command = commands.add_parser("validate", help="Validate a report profile.")
    command.add_argument("--profile", type=Path, required=True)
    command.set_defaults(handler=_validate)
    return root


def main(argv: list[str] | None = None) -> int:
    arguments = parser().parse_args(argv)
    try:
        result = arguments.handler(arguments)
    except (FindingsError, ValueError, FileExistsError, FileNotFoundError) as error:
        print(f"experiment-report: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0
