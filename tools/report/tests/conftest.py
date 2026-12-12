import shutil
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"
REPOSITORY = Path(__file__).resolve().parents[3]


@pytest.fixture
def gromacs_run(tmp_path) -> Path:
    """A writable copy, so tests can tamper with files."""
    return Path(shutil.copytree(FIXTURES / "gromacs-run", tmp_path / "run"))


@pytest.fixture
def csv_run(tmp_path) -> Path:
    return Path(shutil.copytree(FIXTURES / "csv-run", tmp_path / "run"))
