"""Loads a report profile, resolves `extends` against the built-in base profiles, and validates it."""

from __future__ import annotations

import hashlib
import json
from importlib import resources
from pathlib import Path

import jsonschema
import yaml

_PROFILES = resources.files("experiment_report") / "profiles"


def schema() -> dict:
    return json.loads((_PROFILES / "profile.schema.json").read_text())


def builtin_names() -> list[str]:
    return sorted(entry.name[: -len(".yaml")] for entry in _PROFILES.iterdir() if entry.name.endswith(".yaml"))


def _load_builtin(name: str) -> dict:
    if name not in builtin_names():
        raise ValueError(f"Unknown base profile {name!r}; built-in profiles: {', '.join(builtin_names())}")
    return yaml.safe_load((_PROFILES / f"{name}.yaml").read_text())


def merge(base, child):
    """Child values win. Lists of strings are unioned; lists of objects are merged by id."""
    if isinstance(base, dict) and isinstance(child, dict):
        merged = dict(base)
        for key, value in child.items():
            merged[key] = merge(base[key], value) if key in base else value
        return merged
    if isinstance(base, list) and isinstance(child, list):
        if all(isinstance(item, dict) and "id" in item for item in base + child):
            by_id = {item["id"]: item for item in base}
            for item in child:
                by_id[item["id"]] = merge(by_id[item["id"]], item) if item["id"] in by_id else item
            return list(by_id.values())
        if all(isinstance(item, str) for item in base + child):
            return list(dict.fromkeys(base + child))
    return child


def _validate(profile: dict, source: str, partial: bool = False) -> None:
    rules = schema()
    if partial:
        rules.pop("required")
    errors = sorted(jsonschema.Draft202012Validator(rules).iter_errors(profile), key=lambda e: list(e.path))
    if errors:
        details = "\n".join(f"  {'/'.join(map(str, e.path)) or '(root)'}: {e.message}" for e in errors)
        raise ValueError(f"Invalid report profile {source}:\n{details}")


def load(path: Path) -> tuple[dict, str]:
    """Returns the merged profile and the SHA-256 of the profile file."""
    raw = Path(path).read_bytes()
    profile = yaml.safe_load(raw)
    if not isinstance(profile, dict):
        raise ValueError(f"Invalid report profile {path}: expected a YAML mapping")
    # Required fields may come from the base profile, so they are checked after merging.
    _validate(profile, str(path), partial="extends" in profile)
    if base_name := profile.get("extends"):
        base = _load_builtin(base_name)
        profile = merge(base, {key: value for key, value in profile.items() if key != "extends"})
        profile["extends"] = base_name
        _validate(profile, f"{path} (merged with {base_name})")
    return profile, hashlib.sha256(raw).hexdigest()
