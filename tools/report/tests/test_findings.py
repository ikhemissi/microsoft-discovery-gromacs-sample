import pytest

from experiment_report.findings import FindingsError, check, format_number, substitute

VALUES = {
    "rmsd.final": {"value": 0.0541026, "unit": "nm", "label": "Final value of RMSD"},
    "energy.md.density.mean": {"value": 1012.2785, "unit": "kg/m^3", "label": "Mean density"},
    "stages.md.nsteps": {"value": 1000, "unit": None, "label": "Steps"},
}


def test_placeholders_are_replaced_with_formatted_values():
    text = "RMSD ends at [[ rmsd.final ]]; density [[energy.md.density.mean]] over [[ stages.md.nsteps ]] steps (@fig-rmsd)."
    assert substitute(text, VALUES) == "RMSD ends at 0.0541 nm; density 1012 kg/m³ over 1000 steps (@fig-rmsd)."


def test_numbers_must_come_from_placeholders():
    problems = check("RMSD reaches 0.12 nm after 2 ps, about 5 %.", VALUES)
    assert any("0.12" in p for p in problems)
    assert any("2 ps" in p or "5 %" in p for p in problems)


def test_years_counts_and_dois_are_allowed():
    assert check("Four stages ran, as in Wang et al. (2015), https://doi.org/10.1371/journal.pone.0129846.", VALUES) == []


@pytest.mark.parametrize("text", [
    "{{< include /etc/passwd >}}",
    "```{python}\nimport os\n```",
    "`x`{=html}",
    "<script>alert(1)</script>",
    "![leak](/etc/hostname)",
    "[local](file:///etc/hostname)",
    "Intro\n\n---\nformat: docx\n---\n",
])
def test_unsafe_markdown_is_rejected(text):
    with pytest.raises(FindingsError):
        substitute(text, VALUES)


def test_unknown_placeholders_are_rejected():
    with pytest.raises(FindingsError, match="unknown placeholder"):
        substitute("[[ rmsd.median ]]", VALUES)


def test_number_formatting():
    assert format_number(-404145.69) == "-404,146"
    assert format_number(0.0005054) == "5.054 × 10⁻⁴"
    assert format_number(50000) == "50,000"


def test_gzip_findings_are_read_as_text(tmp_path):
    import gzip

    from experiment_report.findings import read

    path = tmp_path / "findings.md"
    path.write_bytes(gzip.compress("RMSD ends at [[ rmsd.final ]].".encode()))
    assert read(path) == "RMSD ends at [[ rmsd.final ]]."
    path.write_bytes(b"\xff\xfe\x00")
    with pytest.raises(FindingsError, match="not UTF-8"):
        read(path)
