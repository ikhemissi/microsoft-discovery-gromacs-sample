import re
import shutil
import subprocess
from urllib.parse import unquote

import pytest

from experiment_report.cli import main
from tests.conftest import FIXTURES

pytestmark = [pytest.mark.render, pytest.mark.skipif(shutil.which("quarto") is None, reason="quarto is not installed")]


def test_render_produces_self_contained_html_and_pdf(gromacs_run, tmp_path):
    findings = tmp_path / "findings.md"
    findings.write_text("Backbone RMSD ends at [[ rmsd.final ]] (@fig-rmsd).\n")
    output = tmp_path / "report"
    assert main(["render", "--run", str(gromacs_run), "--profile", str(FIXTURES / "gromacs-profile.yaml"),
                 "--output", str(output), "--findings", str(findings)]) == 0

    html = (output / "report.html").read_text()
    assert "Backbone RMSD ends at" in html and "[[" not in html
    assert not re.search(r'<(?:script|link|img)[^>]+(?:src|href)="(?!data:|#)', html), "HTML must embed its resources"
    styles = "".join(unquote(css) for css in re.findall(r'href="data:text/css[^,]*,([^"]+)"', html))
    assert "@import" not in styles and "url(http" not in styles, "HTML must not fetch fonts or styles when opened"
    assert (output / "report.pdf").read_bytes().startswith(b"%PDF")
    subprocess.run(["sha256sum", "--check", "--strict", "--quiet", "report-SHA256SUMS"], cwd=output, check=True)
    assert "run_outcome=verified" in (output / "report-provenance.txt").read_text()


def test_rejected_findings_stop_before_rendering(gromacs_run, tmp_path, capsys):
    analysis = tmp_path / "analysis"
    assert main(["analyse", "--run", str(gromacs_run), "--profile", str(FIXTURES / "gromacs-profile.yaml"),
                 "--output", str(analysis)]) == 0
    findings = tmp_path / "findings.md"
    findings.write_text("RMSD is 0.05 nm.\n")
    assert main(["build", "--analysis", str(analysis), "--output", str(tmp_path / "report"), "--findings", str(findings)]) == 1
    assert "not placeholders" in capsys.readouterr().err
    assert not (tmp_path / "report").exists()
