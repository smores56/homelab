"""Validate the minimal unit.toml manifest schema and the units/ tree."""

from __future__ import annotations

import shutil
import tomllib
from pathlib import Path
from typing import Any

import pytest
from homelab.core.units import GROUP_DOCUMENT, discover_unit_directories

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
        "profile",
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
    if kind == "profile" and scope != "user":
        raise ValueError("profile units must have scope 'user'")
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
    if not entries["unit.toml"].is_file():
        raise ValueError(f"unit {unit_dir.name}/unit.toml must be a file")
    manifest = tomllib.loads(entries["unit.toml"].read_text(encoding="utf-8"))
    if manifest.get("kind") == "profile":
        if manifest.get("scope") != "user":
            raise ValueError("profile units must have scope 'user'")
        allowed_files = frozenset({"unit.toml", "README.md"})
        allowed_dirs = frozenset({"state"})
        for name, entry in sorted(entries.items()):
            if name not in allowed_files | allowed_dirs:
                raise ValueError(
                    f"profile unit {unit_dir.name} has non-state top-level entry: {name}"
                )
            if name in allowed_files and not entry.is_file():
                raise ValueError(f"profile unit {unit_dir.name}/{name} must be a file")
            if name in allowed_dirs and not entry.is_dir():
                raise ValueError(f"profile unit {unit_dir.name}/{name} must be a directory")
        state = entries.get("state")
        if state is None:
            raise ValueError(f"profile unit {unit_dir.name} has no state/")
        state_entries = {entry.name: entry for entry in state.iterdir()}
        home = state_entries.get("home")
        if home is None:
            raise ValueError(f"profile unit {unit_dir.name} state has no home/ payload")
        if not home.is_dir():
            raise ValueError(f"profile unit {unit_dir.name}/state/home must be a directory")
        config_name = f"mise.{unit_dir.name}.toml"
        config = state_entries.get(config_name)
        if config is None:
            raise ValueError(f"profile unit {unit_dir.name} state has no {config_name}")
        if not config.is_file():
            raise ValueError(f"profile unit {unit_dir.name}/state/{config_name} must be a file")
        unexpected = sorted(set(state_entries) - {"home", config_name})
        if unexpected:
            raise ValueError(
                f"profile unit {unit_dir.name} state has unexpected entries: {', '.join(unexpected)}"
            )
        return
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


def unit_id(repo_root: Path, unit_dir: Path) -> str:
    """Return the canonical repo-relative path of a unit directory."""
    return unit_dir.relative_to(repo_root).as_posix()


def test_every_unit_tree_uses_only_canonical_slots(repo_root: Path) -> None:
    units = discover_unit_directories(repo_root)
    assert units, "expected at least one unit under units/"
    for unit in units:
        validate_unit_tree(unit)


def test_every_unit_has_a_valid_manifest(repo_root: Path) -> None:
    units = discover_unit_directories(repo_root)
    assert units, "expected at least one unit under units/"
    for unit in units:
        manifest_path = unit / "unit.toml"
        assert manifest_path.is_file(), f"{unit_id(repo_root, unit)} has no unit.toml"
        manifest = tomllib.loads(manifest_path.read_text(encoding="utf-8"))
        validate_manifest(manifest)


def test_every_code_unit_is_a_workspace_member_with_a_manifest(repo_root: Path) -> None:
    code_units = [
        unit_id(repo_root, unit)
        for unit in discover_unit_directories(repo_root)
        if (unit / "pyproject.toml").is_file()
    ]
    assert "units/homelab" in code_units
    for name in code_units:
        assert (repo_root / name / "unit.toml").is_file()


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


def make_bare_unit(tmp_path: Path, name: str = "demo", scope: str = "machine") -> Path:
    unit = tmp_path / "units" / name
    unit.mkdir(parents=True)
    (unit / "unit.toml").write_text(f'kind = "library"\nscope = "{scope}"\n', encoding="utf-8")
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


def test_grouped_units_resolve_by_full_path_and_accept_a_group_readme(tmp_path: Path) -> None:
    first = make_bare_unit(tmp_path, "group-a/shared")
    second = make_bare_unit(tmp_path, "group-b/shared", scope="user")
    flat = make_bare_unit(tmp_path, "flat")
    group = tmp_path / "units" / "group-a"
    (group / GROUP_DOCUMENT).write_text("group docs\n", encoding="utf-8")
    discovered = discover_unit_directories(tmp_path)
    assert discovered == [flat, first, second]
    assert [unit_id(tmp_path, unit) for unit in discovered] == [
        "units/flat",
        "units/group-a/shared",
        "units/group-b/shared",
    ]
    for unit in discovered:
        validate_unit_tree(unit)
        validate_manifest(tomllib.loads((unit / "unit.toml").read_text(encoding="utf-8")))


@pytest.mark.parametrize(
    ("entry", "kind"),
    [
        ("unit.toml", "file"),
        ("mise.toml", "file"),
        ("pyproject.toml", "file"),
        ("state", "dir"),
        ("src", "dir"),
        ("tests", "dir"),
        ("image", "dir"),
        ("shims", "dir"),
        ("notes.txt", "file"),
    ],
)
def test_group_containers_reject_owning_content(tmp_path: Path, entry: str, kind: str) -> None:
    make_bare_unit(tmp_path, "group/demo")
    target = tmp_path / "units" / "group" / entry
    if kind == "dir":
        target.mkdir()
    else:
        target.write_text("group config\n", encoding="utf-8")
    with pytest.raises(ValueError, match="group|nested unit"):
        discover_unit_directories(tmp_path)


def test_group_container_rejects_empty_group_and_empty_readme_only(tmp_path: Path) -> None:
    (tmp_path / "units" / "empty").mkdir(parents=True)
    with pytest.raises(ValueError, match="empty group"):
        discover_unit_directories(tmp_path)

    (tmp_path / "units" / "empty" / GROUP_DOCUMENT).write_text("docs\n", encoding="utf-8")
    with pytest.raises(ValueError, match="empty group"):
        discover_unit_directories(tmp_path)


def test_group_container_rejects_mixed_scopes(tmp_path: Path) -> None:
    make_bare_unit(tmp_path, "group/machine-unit", scope="machine")
    make_bare_unit(tmp_path, "group/user-unit", scope="user")
    with pytest.raises(ValueError, match="mixes scopes"):
        discover_unit_directories(tmp_path)


def test_group_container_rejects_nested_groups(tmp_path: Path) -> None:
    make_bare_unit(tmp_path, "group/subgroup/child")
    with pytest.raises(ValueError, match="nested groups|non-unit"):
        discover_unit_directories(tmp_path)


@pytest.mark.parametrize("relative", ["group/child", "flat"])
def test_unit_discovery_rejects_depth_overflow_inside_canonical_slots(
    tmp_path: Path, relative: str
) -> None:
    nested = make_bare_unit(tmp_path, relative)
    deeper = nested / "state" / "deeper"
    deeper.mkdir(parents=True)
    (deeper / "unit.toml").write_text('kind = "library"\nscope = "machine"\n', encoding="utf-8")
    with pytest.raises(ValueError, match="nested unit"):
        discover_unit_directories(tmp_path)


PROFILE_UNIT_NAMES = ("common", "personal")


def make_profile_unit(
    tmp_path: Path, name: str = "common", *, scope: str = "user", kind: str = "profile"
) -> Path:
    unit = make_bare_unit(tmp_path, f"dotfiles/{name}", scope=scope)
    (unit / "unit.toml").write_text(f'kind = "{kind}"\nscope = "{scope}"\n', encoding="utf-8")
    state = unit / "state"
    (state / "home").mkdir(parents=True)
    (state / f"mise.{name}.toml").write_text("", encoding="utf-8")
    return unit


def test_manifest_validator_accepts_profile_kind_only_for_user_scope() -> None:
    validate_manifest({"kind": "profile", "scope": "user"})
    with pytest.raises(ValueError, match="profile"):
        validate_manifest({"kind": "profile", "scope": "machine"})


def test_profile_unit_validator_accepts_state_only_shape(tmp_path: Path) -> None:
    unit = make_profile_unit(tmp_path)
    (unit / "README.md").write_text("profile\n", encoding="utf-8")
    validate_unit_tree(unit)


def test_profile_unit_validator_rejects_wrong_scope(tmp_path: Path) -> None:
    unit = make_profile_unit(tmp_path, scope="machine")
    with pytest.raises(ValueError, match="profile units must have scope 'user'"):
        validate_unit_tree(unit)


def test_every_dotfiles_profile_unit_uses_the_profile_shape(repo_root: Path) -> None:
    for name in PROFILE_UNIT_NAMES:
        unit = repo_root / "units" / "dotfiles" / name
        assert (unit / "unit.toml").is_file(), name
        manifest = tomllib.loads((unit / "unit.toml").read_text(encoding="utf-8"))
        assert manifest["kind"] == "profile", name
        assert manifest["scope"] == "user", name
        validate_unit_tree(unit)
    work = repo_root / "units" / "hosts" / "work"
    manifest = tomllib.loads((work / "unit.toml").read_text(encoding="utf-8"))
    assert manifest == {"kind": "host", "scope": "machine", "role": "work"}
    validate_unit_tree(work)
    assert discover_unit_directories(repo_root) == sorted(
        discover_unit_directories(repo_root), key=lambda path: path.as_posix()
    )


@pytest.mark.parametrize(
    ("entry", "kind"),
    [
        ("pyproject.toml", "file"),
        ("runbook.md", "file"),
        ("mise.toml", "file"),
        ("notes.txt", "file"),
        ("tests", "dir"),
        ("src", "dir"),
        ("image", "dir"),
        ("shims", "dir"),
    ],
)
def test_profile_unit_validator_rejects_non_state_slots(
    tmp_path: Path, entry: str, kind: str
) -> None:
    unit = make_profile_unit(tmp_path)
    target = unit / entry
    if kind == "dir":
        target.mkdir()
    else:
        target.write_text("not allowed\n", encoding="utf-8")
    with pytest.raises(ValueError, match="profile unit"):
        validate_unit_tree(unit)


@pytest.mark.parametrize(
    ("case", "message"),
    [
        ("missing-state", "has no state/"),
        ("missing-home", "has no home/ payload"),
        ("home-not-dir", "home must be a directory"),
        ("missing-config", "has no mise.common.toml"),
        ("config-not-file", "mise.common.toml must be a file"),
        ("wrong-config-name", "has no mise.common.toml"),
        ("extra-state-entry", "unexpected entries"),
    ],
)
def test_profile_unit_validator_rejects_malformed_state(
    tmp_path: Path, case: str, message: str
) -> None:
    unit = make_profile_unit(tmp_path)
    state = unit / "state"
    if case == "missing-state":
        shutil.rmtree(state)
    elif case == "missing-home":
        shutil.rmtree(state / "home")
    elif case == "home-not-dir":
        shutil.rmtree(state / "home")
        (state / "home").write_text("not a directory\n", encoding="utf-8")
    elif case == "missing-config":
        (state / "mise.common.toml").unlink()
    elif case == "config-not-file":
        (state / "mise.common.toml").unlink()
        (state / "mise.common.toml").mkdir()
    elif case == "wrong-config-name":
        (state / "mise.common.toml").rename(state / "mise.other.toml")
    elif case == "extra-state-entry":
        (state / "extra.txt").write_text("extra\n", encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        validate_unit_tree(unit)
