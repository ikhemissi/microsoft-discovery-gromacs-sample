import json

import pytest

from experiment_report.facts import analyse
from tests.conftest import FIXTURES


def run_analysis(run, tmp_path, name="gromacs-profile.yaml"):
    return analyse(run, FIXTURES / name, tmp_path / "analysis")


def test_gromacs_run_is_verified_with_native_energy_values(gromacs_run, tmp_path):
    facts = run_analysis(gromacs_run, tmp_path)
    assert facts["run"]["outcome"] == "verified"
    assert [stage["name"] for stage in facts["gromacs"]["stages"]] == ["em", "nvt", "npt", "md"]
    assert facts["values"]["energy.md.temperature.mean"]["unit"] == "K"
    assert facts["values"]["stages.npt.ref_p"] == {"value": 1.0, "unit": "bar", "label": "Reference pressure of stage npt"}
    assert facts["values"]["gromacs.simulated_time"]["value"] == pytest.approx(6.0)
    assert {chart["id"] for chart in facts["charts"]} == {"rmsd", "rg", "em_potential", "energy"}
    assert all((tmp_path / "analysis" / chart["file"]).is_file() for chart in facts["charts"])
    assert json.loads((tmp_path / "analysis" / "facts.json").read_text())["values"] == facts["values"]


def test_rounded_times_are_reported_instead_of_a_wrong_drift(gromacs_run, tmp_path):
    facts = run_analysis(gromacs_run, tmp_path)
    assert "rg.drift" not in facts["values"] and "rmsd.drift" in facts["values"]
    assert any(p["source"] == "radius-of-gyration.xvg" and "strictly increasing" in p["message"] for p in facts["problems"])


@pytest.mark.parametrize("damage, outcome", [
    (lambda run: (run / "run-status.txt").write_text("failed\n"), "failed"),
    (lambda run: (run / "protocol-summary.tsv").write_text("changed\n"), "incomplete"),
    (lambda run: (run / "backbone-rmsd.xvg").unlink(), "incomplete"),
])
def test_damaged_runs_still_produce_facts(gromacs_run, tmp_path, damage, outcome):
    damage(gromacs_run)
    facts = run_analysis(gromacs_run, tmp_path)
    assert facts["run"]["outcome"] == outcome


def test_missing_files_become_problems_not_crashes(gromacs_run, tmp_path):
    (gromacs_run / "md.edr").unlink()
    (gromacs_run / "radius-of-gyration.xvg").unlink()
    facts = run_analysis(gromacs_run, tmp_path)
    assert "md" not in facts["gromacs"]["energy"]
    assert any(p["source"] == "radius-of-gyration.xvg" for p in facts["problems"])


def test_existing_output_is_never_overwritten(gromacs_run, tmp_path):
    (tmp_path / "analysis").mkdir()
    with pytest.raises(FileExistsError):
        run_analysis(gromacs_run, tmp_path)


def test_non_gromacs_experiment(csv_run, tmp_path):
    facts = run_analysis(csv_run, tmp_path, "csv-profile.yaml")
    assert facts["run"]["outcome"] == "verified" and facts["gromacs"] is None
    assert facts["values"]["signal.signal.final"]["unit"] == "mV"
    assert facts["values"]["signal.signal.drift"]["unit"] == "mV/s"
    assert facts["tables"]["samples"]["rows"][1] == ["B", "treated", "1"]


def test_energy_chart_keeps_one_colour_per_stage(gromacs_run, tmp_path, monkeypatch):
    from experiment_report import charts

    figures = {}
    monkeypatch.setattr(charts, "_save", lambda figure, path: figures.setdefault(path.stem, figure))
    run_analysis(gromacs_run, tmp_path)
    density = next(axis for axis in figures["energy"].axes if axis.get_ylabel().startswith("Density"))
    # NVT has no density, so NPT and md must keep their own colours rather than shift to NVT's.
    assert [(line.get_label(), line.get_color()) for line in density.get_lines() if not line.get_linestyle() == "--"] == [
        ("npt", "C1"), ("md", "C2")]
