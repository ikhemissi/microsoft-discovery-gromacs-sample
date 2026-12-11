from pathlib import Path

import pytest
import yaml

from experiment_report import profile
from tests.conftest import REPOSITORY


def write(path: Path, data: dict) -> Path:
    path.write_text(yaml.safe_dump(data))
    return path


def test_extends_merges_lists_by_id_and_keeps_base_defaults(tmp_path):
    merged, _ = profile.load(write(tmp_path / "p.yaml", {
        "schemaVersion": 1, "extends": "gromacs-md", "experiment": "x", "title": "X",
        "gromacs": {"energy": {"terms": ["Temperature"]}},
    }))
    assert merged["gromacs"]["stages"] == "auto"
    assert merged["gromacs"]["energy"]["terms"] == ["Potential", "Temperature", "Pressure", "Density"]
    assert merged["limits"]
    assert profile.merge([{"id": "a", "x": 1}], [{"id": "a", "y": 2}, {"id": "b"}]) == [{"id": "a", "x": 1, "y": 2}, {"id": "b"}]


@pytest.mark.parametrize("change, message", [
    ({"series": [{"id": "r", "file": "../secret.xvg"}]}, "series/0/file"),
    ({"series": [{"id": "r", "file": "a.xvg", "metrics": ["median"]}]}, "series/0/metrics/0"),
    ({"extends": "unknown-base"}, "Unknown base profile"),
    ({"script": "import os"}, "Additional properties"),
])
def test_invalid_profiles_are_rejected(tmp_path, change, message):
    data = {"schemaVersion": 1, "experiment": "x", "title": "X", "limits": "L", **change}
    with pytest.raises(ValueError, match=message):
        profile.load(write(tmp_path / "p.yaml", data))


def test_lysozyme_profile_is_valid():
    path = REPOSITORY / "experiments/lysozyme-water/report/v1/report.yaml"
    if not path.is_file():
        pytest.skip("runs from a repository checkout, not inside the tool image")
    merged, _ = profile.load(path)
    assert merged["extends"] == "gromacs-md"


def test_engine_has_no_experiment_specific_code():
    package = Path(profile.__file__).parent
    offenders = [p.name for p in package.rglob("*") if p.is_file() and p.suffix in {".py", ".yaml", ".json"}
                 and "lysozyme" in p.read_text().lower()]
    assert offenders == []
