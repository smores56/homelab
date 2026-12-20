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

# Canonical unit slots. `shims/` is the existing thin-command-shim slot used
# by units/tooling, whose Containerfiles install those scripts into /usr/libexec.
ALLOWED_TOP_LEVEL_FILES = frozenset(
    {"unit.toml", "mise.toml", "pyproject.toml", "README.md", "runbook.md"}
)
ALLOWED_TOP_LEVEL_DIRS = frozenset({"src", "tests", "state", "image", "shims"})
ALLOWED_TOP_LEVEL_ENTRIES = ALLOWED_TOP_LEVEL_FILES | ALLOWED_TOP_LEVEL_DIRS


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


def validate_unit_tree(unit_dir: Path) -> None:
    """Reject stray entries, slot type mismatches and inconsistent code slots."""
    if not unit_dir.is_dir():
        raise ValueError(f"unit {unit_dir.name} is not a directory")
    entries = {entry.name: entry for entry in unit_dir.iterdir()}
    if "unit.toml" not in entries:
        raise ValueError(f"unit {unit_dir.name} has no unit.toml")
    for name, entry in sorted(entries.items()):
        if name not in ALLOWED_TOP_LEVEL_ENTRIES:
            raise ValueError(f"unknown top-level entry in unit {unit_dir.name}: {name}")
        if name in ALLOWED_TOP_LEVEL_FILES and not entry.is_file():
            raise ValueError(f"unit {unit_dir.name}/{name} must be a file")
        if name in ALLOWED_TOP_LEVEL_DIRS and not entry.is_dir():
            raise ValueError(f"unit {unit_dir.name}/{name} must be a directory")
    has_pyproject = (unit_dir / "pyproject.toml").is_file()
    has_src = (unit_dir / "src").is_dir()
    has_tests = (unit_dir / "tests").is_dir()
    if has_pyproject and not has_src:
        raise ValueError(f"code unit {unit_dir.name} has pyproject.toml without src/")
    if has_pyproject and not has_tests:
        raise ValueError(f"code unit {unit_dir.name} has pyproject.toml without tests/")
    if has_src and not has_pyproject:
        raise ValueError(f"code unit {unit_dir.name} has src/ without pyproject.toml")
    if has_tests and not has_pyproject:
        raise ValueError(f"code unit {unit_dir.name} has tests/ without pyproject.toml")


def unit_directories(repo_root: Path) -> list[Path]:
    units = repo_root / "units"
    return sorted(path for path in units.iterdir() if path.is_dir())


def test_every_unit_tree_uses_only_canonical_slots(repo_root: Path) -> None:
    units = unit_directories(repo_root)
    assert units, "expected at least one unit under units/"
    for unit in units:
        validate_unit_tree(unit)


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


def make_bare_unit(tmp_path: Path, name: str = "demo") -> Path:
    unit = tmp_path / "units" / name
    unit.mkdir(parents=True)
    (unit / "unit.toml").write_text('kind = "library"\nscope = "machine"\n', encoding="utf-8")
    return unit


def test_unit_tree_validator_accepts_code_and_non_code_units(tmp_path: Path) -> None:
    code_unit = make_bare_unit(tmp_path, "code")
    (code_unit / "pyproject.toml").write_text(
        '[project]\nname = "homelab-code"\n', encoding="utf-8"
    )
    (code_unit / "src").mkdir()
    (code_unit / "tests").mkdir()
    (code_unit / "README.md").write_text("code\n", encoding="utf-8")
    (code_unit / "mise.toml").write_text("[tasks.test]\n", encoding="utf-8")
    validate_unit_tree(code_unit)

    non_code_unit = make_bare_unit(tmp_path, "image-unit")
    (non_code_unit / "image").mkdir()
    (non_code_unit / "README.md").write_text("image\n", encoding="utf-8")
    validate_unit_tree(non_code_unit)


def test_unit_tree_validator_requires_a_manifest(tmp_path: Path) -> None:
    unit = tmp_path / "units" / "missing"
    unit.mkdir(parents=True)
    with pytest.raises(ValueError, match="has no unit.toml"):
        validate_unit_tree(unit)


@pytest.mark.parametrize(
    ("entry", "kind"),
    [
        ("notes.txt", "file"),
        ("cache", "dir"),
        (".hidden", "file"),
    ],
)
def test_unit_tree_validator_rejects_stray_top_level_entries(
    tmp_path: Path, entry: str, kind: str
) -> None:
    unit = make_bare_unit(tmp_path)
    target = unit / entry
    if kind == "dir":
        target.mkdir()
    else:
        target.write_text("stray\n", encoding="utf-8")
    with pytest.raises(ValueError, match="unknown top-level entry") as excinfo:
        validate_unit_tree(unit)
    assert entry in str(excinfo.value)


@pytest.mark.parametrize(
    ("entry", "kind"),
    [
        ("README.md", "dir"),
        ("mise.toml", "dir"),
        ("pyproject.toml", "dir"),
        ("unit.toml", "dir"),
        ("src", "file"),
        ("tests", "file"),
        ("state", "file"),
        ("image", "file"),
        ("shims", "file"),
    ],
)
def test_unit_tree_validator_rejects_slot_type_mismatches(
    tmp_path: Path, entry: str, kind: str
) -> None:
    unit = make_bare_unit(tmp_path)
    target = unit / entry
    if target.is_file():
        target.unlink()
    if kind == "dir":
        target.mkdir()
        expected = "must be a file"
    else:
        target.write_text("not a directory\n", encoding="utf-8")
        expected = "must be a directory"
    with pytest.raises(ValueError, match=expected):
        validate_unit_tree(unit)


@pytest.mark.parametrize(
    ("missing", "message"),
    [
        ("pyproject.toml", "without pyproject.toml"),
        ("src", "without src/"),
        ("tests", "without tests/"),
    ],
)
def test_unit_tree_validator_requires_consistent_code_slots(
    tmp_path: Path, missing: str, message: str
) -> None:
    unit = make_bare_unit(tmp_path, "code")
    if missing != "pyproject.toml":
        (unit / "pyproject.toml").write_text('[project]\nname = "homelab-code"\n', encoding="utf-8")
    if missing != "src":
        (unit / "src").mkdir()
    if missing != "tests":
        (unit / "tests").mkdir()
    with pytest.raises(ValueError, match=message):
        validate_unit_tree(unit)
