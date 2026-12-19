"""Validate the minimal unit.toml manifest schema and the units/ tree."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

import pytest

ALLOWED_KINDS = frozenset(
    {
        "host",
        "app",
        "library",
        "base-image",
        "image",
        "materia",
        "state",
        "tooling",
        "user-env",
    }
)
ALLOWED_SCOPES = frozenset({"machine", "user"})
REQUIRED_KEYS = frozenset({"kind", "scope"})
OPTIONAL_KEYS = frozenset({"role", "publish", "hosts"})
ALLOWED_KEYS = REQUIRED_KEYS | OPTIONAL_KEYS


def validate_manifest(manifest: dict[str, Any]) -> None:
    """Reject a manifest outside the minimal non-inferable unit schema."""
    unknown = set(manifest) - ALLOWED_KEYS
    if unknown:
        raise ValueError(f"unknown unit.toml fields: {', '.join(sorted(unknown))}")
    missing = REQUIRED_KEYS - set(manifest)
    if missing:
        raise ValueError(f"missing required unit.toml fields: {', '.join(sorted(missing))}")
    kind = manifest["kind"]
    if not isinstance(kind, str) or kind not in ALLOWED_KINDS:
        raise ValueError(f"unit.toml kind must be one of {sorted(ALLOWED_KINDS)}, got {kind!r}")
    scope = manifest["scope"]
    if not isinstance(scope, str) or scope not in ALLOWED_SCOPES:
        raise ValueError(f"unit.toml scope must be one of {sorted(ALLOWED_SCOPES)}, got {scope!r}")
    if "role" in manifest:
        role = manifest["role"]
        if not isinstance(role, str) or not role.strip():
            raise ValueError("unit.toml role must be a non-empty string")
    if "publish" in manifest:
        publish = manifest["publish"]
        if not isinstance(publish, bool) and (not isinstance(publish, str) or not publish.strip()):
            raise ValueError("unit.toml publish must be a boolean or a non-empty string")
    if "hosts" in manifest:
        hosts = manifest["hosts"]
        if not isinstance(hosts, list) or not hosts:
            raise ValueError("unit.toml hosts must be a non-empty list of host names")
        if any(not isinstance(host, str) or not host.strip() for host in hosts):
            raise ValueError("unit.toml hosts entries must be non-empty strings")
        if len(set(hosts)) != len(hosts):
            raise ValueError("unit.toml hosts must not contain duplicates")


def unit_directories(repo_root: Path) -> list[Path]:
    units = repo_root / "units"
    return sorted(path for path in units.iterdir() if path.is_dir())


def test_every_top_level_unit_has_a_valid_manifest(repo_root: Path) -> None:
    units = unit_directories(repo_root)
    assert units, "expected at least one unit under units/"
    for unit in units:
        manifest_path = unit / "unit.toml"
        assert manifest_path.is_file(), f"{unit.name} has no unit.toml"
        manifest = tomllib.loads(manifest_path.read_text(encoding="utf-8"))
        validate_manifest(manifest)


def test_every_code_unit_is_a_workspace_member_with_a_manifest(repo_root: Path) -> None:
    code_units = [
        unit.name for unit in unit_directories(repo_root) if (unit / "pyproject.toml").is_file()
    ]
    assert "homelab" in code_units
    for name in code_units:
        assert (repo_root / "units" / name / "unit.toml").is_file()


def test_manifest_validator_accepts_optional_host_and_publish_metadata() -> None:
    validate_manifest(
        {
            "kind": "host",
            "scope": "machine",
            "role": "server",
            "publish": True,
            "hosts": ["smortress"],
        }
    )
    validate_manifest({"kind": "library", "scope": "user", "publish": "wheel"})


@pytest.mark.parametrize(
    ("manifest", "message"),
    [
        ({"scope": "machine"}, "missing required"),
        ({"kind": "library"}, "missing required"),
        ({"kind": "library", "scope": "machine", "owner": "x"}, "unknown"),
        ({"kind": "mystery", "scope": "machine"}, "kind"),
        ({"kind": "library", "scope": "global"}, "scope"),
        ({"kind": "library", "scope": "machine", "role": " "}, "role"),
        ({"kind": "library", "scope": "machine", "publish": " "}, "publish"),
        ({"kind": "library", "scope": "machine", "publish": 1}, "publish"),
        ({"kind": "library", "scope": "machine", "hosts": []}, "hosts"),
        ({"kind": "library", "scope": "machine", "hosts": ["server", "server"]}, "hosts"),
        ({"kind": "library", "scope": "machine", "hosts": [1]}, "hosts"),
    ],
)
def test_manifest_validator_rejects_invalid_manifests(
    manifest: dict[str, Any], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        validate_manifest(manifest)
