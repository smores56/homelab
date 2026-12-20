"""Discover and validate the grouped unit tree under ``units/``.

Keep these rules in step with the stdlib-only copy in homelab-tooling scope.py
so source-tree CLI invocations work without workspace packages installed.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

SCOPES = frozenset({"machine", "user"})
GROUP_DOCUMENT = "README.md"
MAX_UNIT_DEPTH = 2


def unit_id(repo_root: Path, unit_dir: Path) -> str:
    """Return the canonical repo-relative path of a unit directory."""
    return unit_dir.relative_to(repo_root).as_posix()


def _read_unit_scope(repo_root: Path, unit_dir: Path) -> str:
    manifest = unit_dir / "unit.toml"
    if not manifest.is_file():
        raise ValueError(f"{manifest.relative_to(repo_root)} is missing")
    data = tomllib.loads(manifest.read_text(encoding="utf-8"))
    scope = data.get("scope")
    if not isinstance(scope, str) or scope not in SCOPES:
        raise ValueError(f"{manifest.relative_to(repo_root)} has an invalid scope")
    return scope


def _reject_nested_units(repo_root: Path, unit_dir: Path) -> None:
    own_manifest = unit_dir / "unit.toml"
    for candidate in sorted(unit_dir.rglob("unit.toml")):
        if candidate == own_manifest:
            continue
        nested = candidate.parent
        raise ValueError(
            f"nested unit {unit_id(repo_root, nested)} under {unit_id(repo_root, unit_dir)}; "
            f"units are allowed only at depth one or two (max depth {MAX_UNIT_DEPTH})"
        )


def _validate_group(repo_root: Path, group_dir: Path) -> list[Path]:
    label = unit_id(repo_root, group_dir)
    entries = sorted(group_dir.iterdir(), key=lambda path: path.name)
    missing_manifest = (group_dir / "unit.toml").relative_to(repo_root)
    if not entries:
        raise ValueError(f"empty group {label}: no child units ({missing_manifest} is missing)")
    children: list[Path] = []
    group_scope: str | None = None
    for entry in entries:
        if entry.name == GROUP_DOCUMENT:
            if not entry.is_file():
                raise ValueError(f"group {label}/{GROUP_DOCUMENT} must be a file")
            continue
        if not entry.is_dir():
            raise ValueError(
                f"group {label} may contain only child units and {GROUP_DOCUMENT}: {entry.name}"
            )
        if not (entry / "unit.toml").is_file():
            raise ValueError(
                f"group {label} contains non-unit directory {entry.name}; nested groups and "
                "group config are not allowed"
            )
        _reject_nested_units(repo_root, entry)
        child_scope = _read_unit_scope(repo_root, entry)
        if group_scope is not None and child_scope != group_scope:
            raise ValueError(
                f"group {label} mixes scopes {group_scope!r} and {child_scope!r} at {entry.name}"
            )
        group_scope = child_scope
        children.append(entry)
    if not children:
        raise ValueError(f"empty group {label}: no child units ({missing_manifest} is missing)")
    return children


def discover_unit_directories(repo_root: Path) -> list[Path]:
    """Discover depth-one and depth-two units and validate group containers."""
    units_root = repo_root / "units"
    if not units_root.is_dir():
        raise ValueError(f"{repo_root} has no units/ directory")
    units: list[Path] = []
    for top in sorted(units_root.iterdir(), key=lambda path: path.name):
        if not top.is_dir():
            continue
        if (top / "unit.toml").is_file():
            _reject_nested_units(repo_root, top)
            units.append(top)
        else:
            units.extend(_validate_group(repo_root, top))
    return sorted(units, key=lambda path: unit_id(repo_root, path))


def load_unit_scopes(repo_root: Path) -> dict[str, str]:
    """Load unit scopes keyed by canonical repo-relative unit root path."""
    return {
        unit_id(repo_root, unit_dir): _read_unit_scope(repo_root, unit_dir)
        for unit_dir in discover_unit_directories(repo_root)
    }
