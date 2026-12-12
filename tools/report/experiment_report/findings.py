"""Checks agent-written findings and replaces their [[ key ]] placeholders with computed values.

Findings are model-generated text, so they are treated as untrusted data: every number with a
unit must come from a placeholder, and Markdown features that could run code, read files or
change the document's settings are rejected.
"""

from __future__ import annotations

import gzip
import re
from pathlib import Path

PLACEHOLDER = re.compile(r"\[\[\s*([A-Za-z0-9_.]+)\s*\]\]")
_FORBIDDEN = [
    (re.compile(r"\{\{\s*[<%]"), "Quarto shortcodes ({{< >}})"),
    (re.compile(r"(`{3,}|~{3,})\s*\{"), "executable or raw code blocks"),
    (re.compile(r"\{=[A-Za-z]+\}"), "raw output blocks ({=html}, {=typst})"),
    (re.compile(r"<\s*/?\s*[A-Za-z!?]"), "raw HTML or autolinks"),
    (re.compile(r"^\s*-{3,}\s*$", re.MULTILINE), "lines of dashes (YAML metadata blocks)"),
    (re.compile(r"!\["), "images (charts come from the profile)"),
    (re.compile(r"\]\(\s*(?!https?://|#)"), "links other than http(s) or #anchors"),
    (re.compile(r"^\s*\[[^\]]+\]:\s*(?!https?://)", re.MULTILINE), "reference links other than http(s)"),
]
_URL = re.compile(r"https?://\S+|\bdoi:\S+|\b10\.\d{4,9}/\S+")
_CROSS_REFERENCE = re.compile(r"@(?:fig|tbl|sec)-[A-Za-z0-9_-]+")
_DECIMAL = re.compile(r"(?<![\w.])[-+]?\d+(?:[.,]\d+)?[eE][-+]?\d+|(?<![\w.])[-+]?\d*\.\d+")
_SUPERSCRIPTS = str.maketrans("0123456789-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁻")


class FindingsError(ValueError):
    def __init__(self, problems: list[str]) -> None:
        super().__init__("Findings rejected:\n" + "\n".join(f"  - {problem}" for problem in problems))
        self.problems = problems


def read(path) -> str:
    """Reads UTF-8 findings, also when gzip-compressed (Discovery's documented inline-file encoding)."""
    data = Path(path).read_bytes()
    if data[:2] == b"\x1f\x8b":
        data = gzip.decompress(data)
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise FindingsError([f"{path} is not UTF-8 text or gzip-compressed UTF-8 text"]) from error


def format_unit(unit: str | None) -> str:
    if not unit:
        return ""
    return re.sub(r"\^(-?\d+)", lambda match: match[1].translate(_SUPERSCRIPTS), unit)


def format_number(value) -> str:
    if isinstance(value, int):
        return f"{value:,}" if abs(value) >= 10000 else str(value)
    if value == 0:
        return "0"
    magnitude = abs(value)
    if magnitude >= 1e5:
        return f"{value:,.0f}"
    if magnitude < 1e-3:
        mantissa, exponent = f"{value:.3e}".split("e")
        return f"{mantissa} × 10{str(int(exponent)).translate(_SUPERSCRIPTS)}"
    return f"{value:.4g}"


def format_value(entry: dict) -> str:
    unit = format_unit(entry.get("unit"))
    return f"{format_number(entry['value'])} {unit}".strip()


def _unit_pattern(values: dict) -> re.Pattern | None:
    units = {entry["unit"] for entry in values.values() if entry.get("unit")}
    words = sorted({part for unit in units for part in re.split(r"[/^\d\s-]+", unit) if part} | {"%"}, key=len, reverse=True)
    if not words:
        return None
    alternatives = "|".join(re.escape(word) for word in words)
    return re.compile(rf"(?<![\w.])[-+]?\d+\s*(?:{alternatives})(?![A-Za-z])")


def check(text: str, values: dict) -> list[str]:
    problems = [f"contains {reason}" for pattern, reason in _FORBIDDEN if pattern.search(text)]
    unknown = sorted({key for key in PLACEHOLDER.findall(text) if key not in values})
    problems += [f"unknown placeholder [[ {key} ]]" for key in unknown]
    prose = _CROSS_REFERENCE.sub(" ", _URL.sub(" ", PLACEHOLDER.sub(" ", text)))
    if numbers := _DECIMAL.findall(prose):
        problems.append(f"contains numbers that are not placeholders: {', '.join(sorted(set(numbers)))}")
    if (pattern := _unit_pattern(values)) and (quantities := pattern.findall(prose)):
        problems.append(f"contains quantities that are not placeholders: {', '.join(sorted(set(quantities)))}")
    return problems


def substitute(text: str, values: dict) -> str:
    problems = check(text, values)
    if problems:
        raise FindingsError(problems)
    return PLACEHOLDER.sub(lambda match: format_value(values[match[1]]), text)
