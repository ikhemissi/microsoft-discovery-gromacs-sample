from experiment_report.metrics import compute
from experiment_report.readers.checksums import verify
from experiment_report.readers.gromacs.logs import read_mdrun_log
from experiment_report.readers.gromacs.mdp import read_mdp, summarize
from experiment_report.readers.xvg import read_xvg

import pytest


def test_xvg_reads_units_per_column_and_grace_subscripts(gromacs_run):
    series = read_xvg(gromacs_run / "radius-of-gyration.xvg")
    assert (series.x_name, series.x_unit) == ("Time", "ns")
    assert [(c.name, c.unit) for c in series.columns] == [("Rg", "nm"), ("Rg_X", "nm"), ("Rg_Y", "nm"), ("Rg_Z", "nm")]


def test_xvg_rejects_ragged_rows(tmp_path):
    path = tmp_path / "bad.xvg"
    path.write_text('@    xaxis  label "Time (ps)"\n0 1 2\n1 2\n')
    with pytest.raises(ValueError, match="same number of columns"):
        read_xvg(path)


def test_mdp_summary_detects_restraints_and_duration(gromacs_run):
    nvt = summarize(read_mdp(gromacs_run / "nvt-effective.mdp"))
    md = summarize(read_mdp(gromacs_run / "md-effective.mdp"))
    assert nvt["position_restraints"] and not md["position_restraints"]
    assert md["duration_ps"] == pytest.approx(2.0)
    assert summarize(read_mdp(gromacs_run / "em-effective.mdp"))["duration_ps"] is None


def test_minimization_log_reports_convergence(gromacs_run):
    log = read_mdrun_log(gromacs_run / "em.log")
    assert log["minimization"]["converged"] and log["minimization"]["steps"] == 388


def test_checksums_detect_changes_and_paths_outside_the_run(gromacs_run):
    assert verify(gromacs_run, "run-SHA256SUMS")["ok"]
    with open(gromacs_run / "backbone-rmsd.xvg", "a") as handle:
        handle.write("\n")
    assert verify(gromacs_run, "run-SHA256SUMS")["failed"] == ["backbone-rmsd.xvg"]
    (gromacs_run / "escape-SUMS").write_text(f"{'0' * 64}  ../outside.txt\n")
    assert verify(gromacs_run, "escape-SUMS")["failed"] == ["../outside.txt"]


def test_drift_refuses_rounded_x_values():
    with pytest.raises(ValueError, match="not strictly increasing"):
        compute("drift", [0.0, 0.0, 0.001, 0.001], [1, 2, 3, 4], "nm", "ns")
    assert compute("drift", [0, 1, 2], [1, 3, 5], "nm", "ns") == (pytest.approx(2.0), "nm/ns")
    assert compute("mean_last_50pct", [0, 1, 2, 3], [1, 1, 3, 5], "nm", "ns")[0] == pytest.approx(4.0)
