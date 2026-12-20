"""The machine/user scope boundary stays one-way and home-free.

Scanning rules:
- Every ``units/*/unit.toml`` supplies its kind and scope. Machine-scope units
  are the enforcement target; user-scope units may depend on shared machine
  core units and may use home paths.
- Dependency edges are derived from unit ``pyproject.toml`` metadata and the
  root uv workspace members/excludes. A machine unit may not declare a
  dependency on a user unit distribution through ``project.dependencies``,
  ``project.optional-dependencies``, ``dependency-groups`` or a
  ``tool.uv.sources`` ``workspace``/``path`` edge, and may not import a module
  owned by a user unit's ``src`` tree.
- Runtime/config source slots of machine units are scanned as text for home
  path references: ``unit.toml``, ``pyproject.toml``, ``src/**``, ``state/**``,
  ``image/**`` and the thin ``shims/**`` directory. Full-line ``#`` comments
  are documentation, not runtime reads, and are skipped. Tests and docs
  (``tests/**``, ``README.md``, ``runbook.md``) plus ``mise.toml`` are not
  runtime/config slots: tests contain deliberate fixture literals and docs are
  not executed. Patterns are ``$HOME``, ``${HOME}``, HOME environment reads,
  ``Path.home()``, ``expanduser(``, ``~/`` and ``/home/`` (as a path root, not
  the ``/var/home`` prefix).
- User-dir names are derived from every manifest with ``scope = "user"`` plus
  the legacy top-level ``user`` directory. A repo-relative path literal that
  points into a user unit (for example ``units/user/...``,
  ``../units/user/...``, other user-scoped unit dirs, legacy ``user/...``, or a
  Python ``Path("units") / "user"`` construction) fails in
  machine units and in root machine configuration. SOPS policy regexes and git
  pathspec exclusions (such as ``:(exclude)units/user/**``) are policy strings,
  not filesystem reads, and are ignored. The public bootstrap redirect in
  ``units/materia/state/components/gateway/Caddyfile`` is the one documented
  exception.
- Root machine configuration (``mise.toml``, ``pyproject.toml``, ``.sops.yaml``,
  ``.githooks/pre-push`` and machine workflows) must not read user paths either;
  workspace exclude entries and policy regexes are exempt. ``ci.yml`` runs with
  ``MISE_SCOPE: machine`` and never names a user unit, while ``user.yml`` is the
  only workflow that runs user-scope tests with ``MISE_SCOPE: user``.
"""

from __future__ import annotations

import ast
import fnmatch
import re
import subprocess
import tomllib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

MACHINE_SCOPE = "machine"
USER_SCOPE = "user"
SCOPES = frozenset({MACHINE_SCOPE, USER_SCOPE})

HOME_SCAN_FILES = ("unit.toml", "pyproject.toml")
HOME_SCAN_DIRS = ("src", "state", "image", "shims")

HOME_REFERENCE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("$HOME", re.compile(r"\$HOME\b")),
    ("${HOME}", re.compile(r"\$\{HOME\}")),
    (
        "HOME env",
        re.compile(
            r"""\b(?:(?:environ(?:\.get)?|getenv)\s*\(\s*["']HOME["']|environ\[\s*["']HOME["'])"""
        ),
    ),
    ("Path.home()", re.compile(r"\bPath\.home\s*\(")),
    ("expanduser(", re.compile(r"\bexpanduser\s*\(")),
    ("~/", re.compile(r"~/")),
    ("/home/", re.compile(r"(?<![\w/])/home/")),
)

USER_PATH_MAGIC = frozenset("*?[]{}()|^$\\")
CADDY_BOOTSTRAP_REDIRECT = (
    "redir https://raw.githubusercontent.com/smores56/homelab/main/"
    "units/user/state/scripts/bootstrap.sh 302"
)
ROOT_MACHINE_FILES = ("mise.toml", "pyproject.toml", ".sops.yaml", ".githooks/pre-push")
USER_ONLY_WORKFLOWS = frozenset({"user.yml"})


@dataclass(frozen=True)
class Unit:
    name: str
    path: Path
    kind: str
    scope: str


def load_units(repo_root: Path) -> dict[str, Unit]:
    """Parse every top-level unit manifest into its non-inferable facts."""
    units_dir = repo_root / "units"
    if not units_dir.is_dir():
        raise ValueError(f"{repo_root} has no units/ directory")
    units: dict[str, Unit] = {}
    for unit_dir in sorted(path for path in units_dir.iterdir() if path.is_dir()):
        manifest_path = unit_dir / "unit.toml"
        if not manifest_path.is_file():
            raise ValueError(f"{unit_dir.relative_to(repo_root)} has no unit.toml")
        manifest = tomllib.loads(manifest_path.read_text(encoding="utf-8"))
        kind = manifest.get("kind")
        scope = manifest.get("scope")
        if not isinstance(kind, str) or not kind.strip():
            raise ValueError(f"{manifest_path.relative_to(repo_root)} has an invalid kind")
        if not isinstance(scope, str) or scope not in SCOPES:
            raise ValueError(f"{manifest_path.relative_to(repo_root)} has an invalid scope")
        units[unit_dir.name] = Unit(unit_dir.name, unit_dir, kind, scope)
    return units


def _normalize_distribution(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _dependency_name(spec: Any) -> str | None:
    if not isinstance(spec, str):
        return None
    match = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", spec)
    return _normalize_distribution(match.group(1)) if match else None


def _pyproject(unit: Unit) -> dict[str, Any]:
    path = unit.path / "pyproject.toml"
    if not path.is_file():
        return {}
    return tomllib.loads(path.read_text(encoding="utf-8"))


def _project_distribution(pyproject: dict[str, Any]) -> str | None:
    project = pyproject.get("project")
    if not isinstance(project, dict):
        return None
    name = project.get("name")
    return _normalize_distribution(name) if isinstance(name, str) and name else None


def _module_name(pyproject: dict[str, Any]) -> str | None:
    tool = pyproject.get("tool")
    if not isinstance(tool, dict):
        return None
    uv = tool.get("uv")
    if not isinstance(uv, dict):
        return None
    backend = uv.get("build-backend")
    if not isinstance(backend, dict):
        return None
    name = backend.get("module-name")
    return name if isinstance(name, str) and name else None


def workspace_member_names(repo_root: Path, units: dict[str, Unit]) -> set[str]:
    """Return the units selected by the root uv workspace members/excludes."""
    root_pyproject = repo_root / "pyproject.toml"
    if not root_pyproject.is_file():
        return {name for name, unit in units.items() if (unit.path / "pyproject.toml").is_file()}
    data = tomllib.loads(root_pyproject.read_text(encoding="utf-8"))
    tool = data.get("tool")
    uv = tool.get("uv") if isinstance(tool, dict) else None
    workspace = uv.get("workspace") if isinstance(uv, dict) else None
    if not isinstance(workspace, dict):
        return set()
    members = [item for item in workspace.get("members", []) if isinstance(item, str)]
    excludes = [item for item in workspace.get("exclude", []) if isinstance(item, str)]
    selected: set[str] = set()
    for name, unit in units.items():
        relative = unit.path.relative_to(repo_root).as_posix()
        included = any(fnmatch.fnmatchcase(relative, pattern) for pattern in members)
        excluded = any(fnmatch.fnmatchcase(relative, pattern) for pattern in excludes)
        if included and not excluded:
            selected.add(name)
    return selected


def _workspace_distribution_owners(
    units: dict[str, Unit], workspace_members: set[str]
) -> dict[str, str]:
    owners: dict[str, str] = {}
    for name in sorted(workspace_members):
        unit = units.get(name)
        if unit is None:
            continue
        distribution = _project_distribution(_pyproject(unit))
        if distribution is not None:
            owners[distribution] = unit.name
    return owners


def _user_distribution_owners(units: dict[str, Unit]) -> dict[str, str]:
    owners: dict[str, str] = {}
    for unit in units.values():
        if unit.scope != USER_SCOPE:
            continue
        distribution = _project_distribution(_pyproject(unit))
        if distribution is not None:
            owners[distribution] = unit.name
    return owners


def _dependency_locations(pyproject: dict[str, Any]) -> Iterator[tuple[str, Any]]:
    project = pyproject.get("project")
    if isinstance(project, dict):
        for spec in project.get("dependencies") or []:
            yield "project.dependencies", spec
        optional = project.get("optional-dependencies")
        if isinstance(optional, dict):
            for group, specs in optional.items():
                for spec in specs or []:
                    yield f"project.optional-dependencies.{group}", spec
    groups = pyproject.get("dependency-groups")
    if isinstance(groups, dict):
        for group, entries in groups.items():
            for entry in entries or []:
                if isinstance(entry, str):
                    yield f"dependency-groups.{group}", entry


def _uv_sources(pyproject: dict[str, Any]) -> dict[str, Any]:
    tool = pyproject.get("tool")
    uv = tool.get("uv") if isinstance(tool, dict) else None
    sources = uv.get("sources") if isinstance(uv, dict) else None
    return sources if isinstance(sources, dict) else {}


def _iter_source_specs(spec: Any) -> Iterator[Any]:
    if isinstance(spec, list):
        yield from spec
    else:
        yield spec


def _user_unit_at_path(path: Path, user_paths: dict[str, Path]) -> str | None:
    for name, user_path in user_paths.items():
        if path == user_path or path.is_relative_to(user_path):
            return name
    return None


def user_unit_names(units: dict[str, Unit]) -> frozenset[str]:
    """Basenames of user-scoped unit dirs plus the retired top-level user/ name."""
    names = {unit.name for unit in units.values() if unit.scope == USER_SCOPE}
    names.add("user")
    return frozenset(names)


def user_unit_relpaths(repo_root: Path, units: dict[str, Unit]) -> tuple[str, ...]:
    return tuple(
        sorted(
            unit.path.relative_to(repo_root).as_posix()
            for unit in units.values()
            if unit.scope == USER_SCOPE
        )
    )


def _scope_patterns(
    units: dict[str, Unit],
) -> tuple[re.Pattern[str], re.Pattern[str], frozenset[str]]:
    names = user_unit_names(units)
    alternation = "|".join(re.escape(name) for name in sorted(names))
    suffix = r"(?:/[^\s\"'`,;:()\[\]{}]*)?(?=$|[\s\"'`,;:)\]}])"
    explicit = re.compile(rf"(?<![\w.-])units/(?:{alternation}){suffix}")
    local = re.compile(rf"(?<![\w./-])(?:(?:\.\./)+|\./)?(?:{alternation}){suffix}")
    return explicit, local, names


def _line_user_tokens(line: str, patterns: tuple[re.Pattern[str], re.Pattern[str]]) -> list[str]:
    tokens: list[str] = []
    for pattern in patterns:
        for match in pattern.finditer(line):
            token = match.group(0)
            if _user_domain_reference(token) and token not in tokens:
                tokens.append(token)
    return tokens


def _caddy_bootstrap_redirect_exception(relative: str, line: str) -> bool:
    return (
        relative == "units/materia/state/components/gateway/Caddyfile"
        and line.strip() == CADDY_BOOTSTRAP_REDIRECT
    )


def dependency_edge_violations(repo_root: Path, units: dict[str, Unit]) -> list[str]:
    """Find machine pyproject dependency or uv source edges into user units."""
    violations: list[str] = []
    workspace_members = workspace_member_names(repo_root, units)
    workspace_owners = _workspace_distribution_owners(units, workspace_members)
    user_distributions = _user_distribution_owners(units)
    user_paths = {
        unit.name: unit.path.resolve() for unit in units.values() if unit.scope == USER_SCOPE
    }
    for unit in units.values():
        if unit.scope != MACHINE_SCOPE:
            continue
        pyproject_path = unit.path / "pyproject.toml"
        if not pyproject_path.is_file():
            continue
        relative = pyproject_path.relative_to(repo_root).as_posix()
        try:
            pyproject = _pyproject(unit)
        except tomllib.TOMLDecodeError as error:
            violations.append(f"{relative}: cannot parse pyproject.toml: {error}")
            continue
        for location, spec in _dependency_locations(pyproject):
            dependency = _dependency_name(spec)
            if dependency in user_distributions:
                owner = user_distributions[dependency]
                violations.append(
                    f"{relative}: machine unit {unit.name!r} declares {location} "
                    f"dependency {dependency!r} on user unit {owner!r}"
                )
        for dependency_name, source_spec in _uv_sources(pyproject).items():
            normalized = _normalize_distribution(dependency_name)
            owner = user_distributions.get(normalized)
            workspace_owner = workspace_owners.get(normalized)
            if workspace_owner and units[workspace_owner].scope == USER_SCOPE:
                owner = owner or workspace_owner
            if owner:
                violations.append(
                    f"{relative}: machine unit {unit.name!r} declares tool.uv.sources "
                    f"edge {dependency_name!r} on user unit {owner!r}"
                )
            for source in _iter_source_specs(source_spec):
                if not isinstance(source, dict):
                    continue
                if source.get("workspace") is True and owner:
                    violations.append(
                        f"{relative}: machine unit {unit.name!r} declares workspace "
                        f"source {dependency_name!r} on user unit {owner!r}"
                    )
                path_value = source.get("path")
                if isinstance(path_value, str):
                    resolved = (unit.path / path_value).resolve()
                    user_target = _user_unit_at_path(resolved, user_paths)
                    if user_target:
                        violations.append(
                            f"{relative}: machine unit {unit.name!r} declares tool.uv.sources "
                            f"path edge {dependency_name!r} -> {path_value!r} into user unit "
                            f"{user_target!r}"
                        )
    return violations


def _python_module_prefixes(unit: Unit) -> set[str]:
    prefixes: set[str] = set()
    src = unit.path / "src"
    if not src.is_dir():
        return prefixes
    for path in sorted(src.rglob("*.py")):
        parts = list(path.relative_to(src).with_suffix("").parts)
        if parts and parts[-1] == "__init__":
            parts = parts[:-1]
        if parts:
            prefixes.add(".".join(parts))
    return prefixes


def _user_module_owners(units: dict[str, Unit]) -> dict[str, str]:
    owners: dict[str, str] = {}
    module_claims: dict[str, set[str]] = {}
    for unit in units.values():
        module_name = _module_name(_pyproject(unit))
        if module_name:
            module_claims.setdefault(module_name, set()).add(unit.name)
    for unit in units.values():
        if unit.scope != USER_SCOPE:
            continue
        for prefix in _python_module_prefixes(unit):
            owners[prefix] = unit.name
        module_name = _module_name(_pyproject(unit))
        if module_name and "." in module_name and len(module_claims.get(module_name, set())) == 1:
            owners[module_name] = unit.name
    return owners


class _ImportCollector(ast.NodeVisitor):
    def __init__(self) -> None:
        self.imports: list[tuple[int, str]] = []

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            self.imports.append((node.lineno, alias.name))

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.level == 0 and node.module:
            self.imports.append((node.lineno, node.module))


def import_edge_violations(repo_root: Path, units: dict[str, Unit]) -> list[str]:
    """Find machine Python imports of modules owned by user units."""
    violations: list[str] = []
    owners = _user_module_owners(units)
    if not owners:
        return violations
    for unit in units.values():
        if unit.scope != MACHINE_SCOPE:
            continue
        for folder in ("src", "tests"):
            root = unit.path / folder
            if not root.is_dir():
                continue
            for path in sorted(root.rglob("*.py")):
                relative = path.relative_to(repo_root).as_posix()
                try:
                    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
                except (SyntaxError, UnicodeDecodeError) as error:
                    violations.append(f"{relative}: cannot parse Python source: {error}")
                    continue
                collector = _ImportCollector()
                collector.visit(tree)
                for lineno, imported in collector.imports:
                    for prefix, owner in owners.items():
                        if imported == prefix or imported.startswith(prefix + "."):
                            violations.append(
                                f"{relative}:{lineno}: machine unit {unit.name!r} imports "
                                f"user-owned module {imported!r} from user unit {owner!r}"
                            )
                            break
    return violations


def _scanned_source_files(unit: Unit) -> list[Path]:
    files: list[Path] = []
    for filename in HOME_SCAN_FILES:
        path = unit.path / filename
        if path.is_file():
            files.append(path)
    for dirname in HOME_SCAN_DIRS:
        root = unit.path / dirname
        if root.is_dir():
            files.extend(path for path in sorted(root.rglob("*")) if path.is_file())
    return sorted(files)


def _read_text_file(path: Path) -> str | None:
    data = path.read_bytes()
    if b"\0" in data:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _user_domain_reference(token: str) -> bool:
    if "/" not in token:
        return False
    if any(char in USER_PATH_MAGIC for char in token):
        return False
    return not token.startswith(":(")


def _python_user_path_violations(
    path: Path,
    text: str,
    relative: str,
    unit_name: str,
    patterns: tuple[re.Pattern[str], re.Pattern[str]],
    names: frozenset[str],
) -> list[str]:
    try:
        tree = ast.parse(text, filename=str(path))
    except SyntaxError as error:
        return [f"{relative}: cannot parse Python source: {error}"]
    parents: dict[ast.AST, ast.AST] = {}
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            parents[child] = parent
    violations: list[str] = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
            continue
        if CADDY_BOOTSTRAP_REDIRECT in node.value:
            continue
        for token in _line_user_tokens(node.value, patterns):
            violations.append(
                f"{relative}:{node.lineno}: machine unit {unit_name!r} references "
                f"user-domain path {token!r}"
            )
        if node.value not in names:
            continue
        parent = parents.get(node)
        path_call = False
        if isinstance(parent, ast.Call):
            func = parent.func
            name = (
                func.id
                if isinstance(func, ast.Name)
                else func.attr
                if isinstance(func, ast.Attribute)
                else ""
            )
            path_call = name in {"Path", "PurePath", "PosixPath", "WindowsPath"}
        elif isinstance(parent, ast.BinOp) and isinstance(parent.op, ast.Div):
            path_call = True
        if path_call:
            violations.append(
                f"{relative}:{node.lineno}: machine unit {unit_name!r} constructs a "
                f"user-domain path from literal {node.value!r}"
            )
    return violations


def source_path_violations(repo_root: Path, units: dict[str, Unit]) -> list[str]:
    """Find home-directory and user-domain path references in machine sources."""
    violations: list[str] = []
    explicit, local, names = _scope_patterns(units)
    patterns = (explicit, local)
    for unit in units.values():
        if unit.scope != MACHINE_SCOPE:
            continue
        for path in _scanned_source_files(unit):
            text = _read_text_file(path)
            if text is None:
                continue
            relative = path.relative_to(repo_root).as_posix()
            for lineno, line in enumerate(text.splitlines(), start=1):
                if line.lstrip().startswith("#"):
                    continue
                for label, pattern in HOME_REFERENCE_PATTERNS:
                    if pattern.search(line):
                        violations.append(
                            f"{relative}:{lineno}: machine unit {unit.name!r} references "
                            f"home path ({label}): {line.strip()[:120]}"
                        )
                if path.suffix == ".py":
                    continue
                if _caddy_bootstrap_redirect_exception(relative, line):
                    continue
                for token in _line_user_tokens(line, patterns):
                    violations.append(
                        f"{relative}:{lineno}: machine unit {unit.name!r} references "
                        f"user-domain path {token!r}"
                    )
            if path.suffix == ".py":
                violations.extend(
                    _python_user_path_violations(path, text, relative, unit.name, patterns, names)
                )
    return violations


def root_config_violations(repo_root: Path, units: dict[str, Unit]) -> list[str]:
    """Find user-domain path reads in root machine configuration."""
    violations: list[str] = []
    explicit, local, _ = _scope_patterns(units)
    patterns = (explicit, local)
    excluded_workspace_entries: set[str] = set()
    root_pyproject = repo_root / "pyproject.toml"
    if root_pyproject.is_file():
        try:
            data = tomllib.loads(root_pyproject.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError:
            data = {}
        workspace = data.get("tool", {}).get("uv", {}).get("workspace", {})
        if isinstance(workspace, dict):
            excluded_workspace_entries = {
                str(entry).rstrip("/")
                for entry in workspace.get("exclude", [])
                if isinstance(entry, str)
            }
    candidates = [repo_root / relative for relative in ROOT_MACHINE_FILES]
    workflows = repo_root / ".github" / "workflows"
    if workflows.is_dir():
        candidates.extend(
            path for path in sorted(workflows.glob("*.yml")) if path.name not in USER_ONLY_WORKFLOWS
        )
    for path in candidates:
        if not path.is_file():
            continue
        text = _read_text_file(path)
        if text is None:
            continue
        relative = path.relative_to(repo_root).as_posix()
        for lineno, line in enumerate(text.splitlines(), start=1):
            if line.lstrip().startswith("#"):
                continue
            for token in _line_user_tokens(line, patterns):
                if relative == "pyproject.toml" and token.rstrip("/") in excluded_workspace_entries:
                    continue
                violations.append(
                    f"{relative}:{lineno}: root machine config references "
                    f"user-domain path {token!r}"
                )
    return violations


def _active_text(text: str) -> str:
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))


def workflow_scope_violations(repo_root: Path, units: dict[str, Unit]) -> list[str]:
    """Prove machine CI excludes user units and only user.yml runs user tests."""
    violations: list[str] = []
    workflows = repo_root / ".github" / "workflows"
    ci = workflows / "ci.yml"
    user = workflows / "user.yml"
    prepush = repo_root / ".githooks" / "pre-push"
    user_paths = user_unit_relpaths(repo_root, units)
    forbiddens = (
        (r"\bCHECK_FULL\b", "CHECK_FULL"),
        (r"\bGATE_FULL\b", "GATE_FULL"),
        (r"\bcheck:all\b", "check:all"),
    )
    if not ci.is_file():
        violations.append("missing .github/workflows/ci.yml")
    else:
        active = _active_text(ci.read_text(encoding="utf-8"))
        if re.search(r"(?m)^\s*MISE_SCOPE:\s*machine\s*$", active) is None:
            violations.append("ci.yml: missing MISE_SCOPE: machine")
        if re.search(r"(?m)^\s*MISE_SCOPE:\s*(?!machine\s*$)\S+", active):
            violations.append("ci.yml: sets a non-machine MISE_SCOPE")
        if re.search(r"(?m)^\s*(?:schedule|workflow_dispatch)\s*:", active):
            violations.append("ci.yml: has a schedule/workflow_dispatch trigger")
        for pattern, label in forbiddens:
            if re.search(pattern, active):
                violations.append(f"ci.yml: contains {label}")
        for rel in user_paths:
            if re.search(rf"(?<![\w-]){re.escape(rel)}(?=$|[\s/:'\"`])", active):
                violations.append(f"ci.yml: references user unit path {rel}")
        if re.search(r"//units/(?:[^:\s]+):test", active) and any(
            f"//{rel}:test" in active for rel in user_paths
        ):
            violations.append("ci.yml: runs a user-scope unit test task")
    if not user.is_file():
        violations.append("missing .github/workflows/user.yml")
    else:
        active = _active_text(user.read_text(encoding="utf-8"))
        if re.search(r"(?m)^\s*MISE_SCOPE:\s*user\s*$", active) is None:
            violations.append("user.yml: missing MISE_SCOPE: user")
        if re.search(r"(?m)^\s*MISE_SCOPE:\s*(?!user\s*$)\S+", active):
            violations.append("user.yml: sets a non-user MISE_SCOPE")
        if re.search(r"(?m)^\s*(?:schedule|workflow_dispatch)\s*:", active):
            violations.append("user.yml: has a schedule/workflow_dispatch trigger")
        for pattern, label in forbiddens:
            if re.search(pattern, active):
                violations.append(f"user.yml: contains {label}")
        if "mise run check" not in active:
            violations.append("user.yml: does not call mise run check")
        if "MISE_AFFECTED_BASE: ${{ needs.decide.outputs.base }}" not in active:
            violations.append("user.yml: check does not receive the decide base")
        if "MISE_AFFECTED_HEAD: HEAD" not in active:
            violations.append("user.yml: check does not set the head")
        for rel in user_paths:
            if f"{rel}/" not in active:
                violations.append(f"user.yml: path selection misses {rel}/")
        if "units/user/state/global" not in active:
            violations.append("user.yml: locked job does not link units/user/state/global")
        if "units/user/tests/apply-lane.sh" not in active:
            violations.append("user.yml: apply-linux does not run units/user/tests/apply-lane.sh")
    if prepush.is_file():
        active = _active_text(prepush.read_text(encoding="utf-8"))
        if "mise run check" not in active:
            violations.append("pre-push: does not call mise run check")
        for pattern, label in forbiddens:
            if re.search(pattern, active):
                violations.append(f"pre-push: contains {label}")
    return violations


def scope_boundary_violations(repo_root: Path) -> list[str]:
    """Return every machine/user boundary violation in a repository tree."""
    units = load_units(repo_root)
    return [
        *dependency_edge_violations(repo_root, units),
        *import_edge_violations(repo_root, units),
        *source_path_violations(repo_root, units),
    ]


def assert_scope_boundary(repo_root: Path) -> None:
    violations = scope_boundary_violations(repo_root)
    assert not violations, "machine/user scope boundary violations:\n" + "\n".join(violations)


def test_the_machine_tree_keeps_the_user_scope_boundary(repo_root: Path) -> None:
    units = load_units(repo_root)
    assert any(unit.scope == MACHINE_SCOPE for unit in units.values())
    assert any(unit.scope == USER_SCOPE for unit in units.values())
    assert_scope_boundary(repo_root)
    assert root_config_violations(repo_root, units) == []
    assert workflow_scope_violations(repo_root, units) == []


def _write_unit(
    repo_root: Path,
    name: str,
    *,
    scope: str,
    kind: str = "tooling",
    pyproject: str | None = None,
    files: dict[str, str] | None = None,
) -> Path:
    unit_dir = repo_root / "units" / name
    unit_dir.mkdir(parents=True, exist_ok=True)
    (unit_dir / "unit.toml").write_text(f'kind = "{kind}"\nscope = "{scope}"\n', encoding="utf-8")
    if pyproject is not None:
        (unit_dir / "pyproject.toml").write_text(pyproject, encoding="utf-8")
    for relative, content in (files or {}).items():
        destination = unit_dir / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(content, encoding="utf-8")
    return unit_dir


def _make_boundary_fixture(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "pyproject.toml").write_text(
        '[tool.uv.workspace]\nmembers = ["units/*"]\n', encoding="utf-8"
    )
    _write_unit(
        repo,
        "core",
        scope="machine",
        kind="library",
        pyproject="""\
[project]
name = "homelab-core"
dependencies = []

[tool.uv.build-backend]
module-name = "homelab.core"
""",
        files={"src/homelab/core/__init__.py": ""},
    )
    _write_unit(
        repo,
        "user-app",
        scope="user",
        kind="app",
        pyproject="""\
[project]
name = "homelab-user-app"
dependencies = ["homelab-core"]

[tool.uv.build-backend]
module-name = "homelab.user_app"

[tool.uv.sources]
homelab-core = { workspace = true }
""",
        files={"src/homelab/user_app/__init__.py": "THING = 1\n"},
    )
    _write_unit(
        repo,
        "tool",
        scope="machine",
        kind="tooling",
        pyproject="""\
[project]
name = "homelab-tool"
dependencies = ["homelab-core"]

[tool.uv.build-backend]
module-name = "homelab.tool"

[tool.uv.sources]
homelab-core = { workspace = true }
""",
        files={"src/homelab/tool/__init__.py": ""},
    )
    return repo


def test_user_unit_may_depend_on_shared_machine_core(tmp_path: Path) -> None:
    repo = _make_boundary_fixture(tmp_path)
    assert_scope_boundary(repo)


@pytest.mark.parametrize(
    "tool_pyproject",
    [
        pytest.param(
            """\
[project]
name = "homelab-tool"
dependencies = ["homelab-user-app"]

[tool.uv.build-backend]
module-name = "homelab.tool"
""",
            id="project-dependencies",
        ),
        pytest.param(
            """\
[project]
name = "homelab-tool"
dependencies = []

[project.optional-dependencies]
extra = ["homelab-user-app>=1"]

[tool.uv.build-backend]
module-name = "homelab.tool"
""",
            id="optional-dependencies",
        ),
        pytest.param(
            """\
[project]
name = "homelab-tool"
dependencies = []

[dependency-groups]
dev = ["homelab-user-app"]

[tool.uv.build-backend]
module-name = "homelab.tool"
""",
            id="dependency-groups",
        ),
        pytest.param(
            """\
[project]
name = "homelab-tool"
dependencies = []

[tool.uv.build-backend]
module-name = "homelab.tool"

[tool.uv.sources]
homelab-user-app = { workspace = true }
""",
            id="uv-sources-workspace",
        ),
        pytest.param(
            """\
[project]
name = "homelab-tool"
dependencies = []

[tool.uv.build-backend]
module-name = "homelab.tool"

[tool.uv.sources]
alias = { path = "../user-app" }
""",
            id="uv-sources-path",
        ),
    ],
)
def test_machine_unit_dependency_or_source_edge_to_user_unit_fails(
    tmp_path: Path, tool_pyproject: str
) -> None:
    repo = _make_boundary_fixture(tmp_path)
    (repo / "units/tool/pyproject.toml").write_text(tool_pyproject, encoding="utf-8")
    with pytest.raises(AssertionError, match="machine unit 'tool'.*user unit 'user-app'"):
        assert_scope_boundary(repo)


def test_machine_unit_import_of_user_owned_module_fails(tmp_path: Path) -> None:
    repo = _make_boundary_fixture(tmp_path)
    (repo / "units/tool/src/homelab/tool/__init__.py").write_text(
        "from homelab.user_app import THING\n", encoding="utf-8"
    )
    with pytest.raises(AssertionError, match="imports user-owned module 'homelab.user_app'"):
        assert_scope_boundary(repo)


@pytest.mark.parametrize(
    ("path", "content", "label"),
    [
        (
            "src/homelab/tool/bad.py",
            'VALUE = "$HOME"\n',
            "$HOME",
        ),
        (
            "src/homelab/tool/bad.py",
            'VALUE = "${HOME}"\n',
            "${HOME}",
        ),
        (
            "src/homelab/tool/bad.py",
            'import os\nVALUE = os.environ["HOME"]\n',
            "HOME env",
        ),
        (
            "src/homelab/tool/bad.py",
            "from pathlib import Path\nVALUE = Path.home()\n",
            "Path.home()",
        ),
        (
            "src/homelab/tool/bad.py",
            'from pathlib import Path\nVALUE = Path("~").expanduser()\n',
            "expanduser(",
        ),
        (
            "src/homelab/tool/bad.py",
            'VALUE = "~/config"\n',
            "~/",
        ),
        (
            "src/homelab/tool/bad.py",
            'VALUE = "/home/alice/config"\n',
            "/home/",
        ),
    ],
)
def test_machine_unit_home_reference_fails(
    tmp_path: Path, path: str, content: str, label: str
) -> None:
    repo = _make_boundary_fixture(tmp_path)
    destination = repo / "units/tool" / path
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(content, encoding="utf-8")
    with pytest.raises(AssertionError, match=re.escape(label)):
        assert_scope_boundary(repo)


@pytest.mark.parametrize(
    "slot_path",
    [
        "unit.toml",
        "pyproject.toml",
        "state/config.txt",
        "image/Containerfile",
        "shims/echo-home.sh",
    ],
)
def test_machine_unit_home_reference_is_scanned_across_runtime_slots(
    tmp_path: Path, slot_path: str
) -> None:
    repo = _make_boundary_fixture(tmp_path)
    destination = repo / "units/tool" / slot_path
    if destination.exists():
        addition = 'home = "$HOME"\n' if destination.suffix == ".toml" else 'echo "$HOME"\n'
        destination.write_text(
            destination.read_text(encoding="utf-8") + "\n" + addition, encoding="utf-8"
        )
    else:
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text('echo "$HOME"\n', encoding="utf-8")
    with pytest.raises(AssertionError, match=re.escape("$HOME")):
        assert_scope_boundary(repo)


def test_machine_comment_mentions_of_home_paths_are_not_runtime_reads(tmp_path: Path) -> None:
    repo = _make_boundary_fixture(tmp_path)
    (repo / "units/tool/image").mkdir(parents=True)
    (repo / "units/tool/image/Containerfile").write_text(
        "# installs under $HOME and ~/.config\nFROM scratch\n", encoding="utf-8"
    )
    assert_scope_boundary(repo)


def test_machine_tests_docs_and_user_unit_home_references_are_not_runtime_sources(
    tmp_path: Path,
) -> None:
    repo = _make_boundary_fixture(tmp_path)
    (repo / "units/tool/tests").mkdir(parents=True)
    (repo / "units/tool/tests/test_fixture.py").write_text('VALUE = "$HOME"\n', encoding="utf-8")
    (repo / "units/tool/README.md").write_text("operator uses $HOME\n", encoding="utf-8")
    (repo / "units/tool/runbook.md").write_text("run with /home/alice\n", encoding="utf-8")
    (repo / "units/tool/mise.toml").write_text('# "$HOME"\n', encoding="utf-8")
    (repo / "units/user-app/src/homelab/user_app/home.py").write_text(
        'VALUE = Path.home()\nPATH = "/home/alice"\n', encoding="utf-8"
    )
    assert_scope_boundary(repo)


@pytest.mark.parametrize(
    ("path", "content"),
    [
        (
            "src/homelab/tool/bad.py",
            'from pathlib import Path\nPATH = Path("../user/config.toml")\n',
        ),
        (
            "src/homelab/tool/bad.py",
            'from pathlib import Path\nPATH = Path("user")\n',
        ),
        (
            "src/homelab/tool/bad.py",
            'from pathlib import Path\nPATH = Path("units") / "user"\n',
        ),
        (
            "src/homelab/tool/bad.py",
            'from pathlib import Path\nPATH = Path("units/user/state/config.toml")\n',
        ),
        (
            "src/homelab/tool/bad.py",
            'from pathlib import Path\nPATH = Path("../units/user/state/config.toml")\n',
        ),
        (
            "src/homelab/tool/bad.py",
            'from pathlib import Path\nPATH = Path("../user-app/README.md")\n',
        ),
        (
            "src/homelab/tool/bad.py",
            'from pathlib import Path\nPATH = Path("units/user-app/VERSION")\n',
        ),
        (
            "state/script.sh",
            "cp ../user/runbook.md /tmp/copy\n",
        ),
        (
            "state/script.sh",
            "cp units/user/state/config.toml /tmp/copy\n",
        ),
        (
            "state/script.sh",
            "cp ../units/user/state/config.toml /tmp/copy\n",
        ),
        (
            "state/script.sh",
            "cat units/user-app/VERSION\n",
        ),
    ],
)
def test_machine_unit_user_domain_path_reference_fails(
    tmp_path: Path, path: str, content: str
) -> None:
    repo = _make_boundary_fixture(tmp_path)
    destination = repo / "units/tool" / path
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(content, encoding="utf-8")
    with pytest.raises(
        AssertionError, match="references user-domain path|constructs a user-domain path"
    ):
        assert_scope_boundary(repo)


def test_policy_regex_and_pathspec_exclusion_are_not_user_domain_reads(tmp_path: Path) -> None:
    repo = _make_boundary_fixture(tmp_path)
    (repo / "units/tool/src/homelab/tool/policy.py").write_text(
        "import re\n"
        'PATTERN = re.compile(r"units/user/state/secrets/.*\\.json$")\n'
        'EXCLUDE = ":(exclude)units/user/**"\n'
        'EXCLUDE_EXTRA = ":(exclude)units/user-app/**"\n',
        encoding="utf-8",
    )
    assert_scope_boundary(repo)


def test_the_caddy_bootstrap_redirect_is_the_only_documented_path_exception(
    tmp_path: Path,
) -> None:
    repo = _make_boundary_fixture(tmp_path)
    _write_unit(repo, "materia", scope="machine", kind="materia")
    caddy = repo / "units/materia/state/components/gateway/Caddyfile"
    caddy.parent.mkdir(parents=True)
    caddy.write_text(
        "bootstrap.sammohr.dev {\n"
        "\tredir https://raw.githubusercontent.com/smores56/homelab/main/"
        "units/user/state/scripts/bootstrap.sh 302\n"
        "}\n",
        encoding="utf-8",
    )
    assert_scope_boundary(repo)
    caddy.write_text(
        "bootstrap.sammohr.dev {\n"
        "\tredir https://raw.githubusercontent.com/smores56/homelab/main/"
        "units/user/state/scripts/other.sh 302\n"
        "}\n",
        encoding="utf-8",
    )
    with pytest.raises(
        AssertionError, match="references user-domain path 'units/user/state/scripts/other.sh'"
    ):
        assert_scope_boundary(repo)


def test_root_machine_config_reads_of_user_paths_fail_with_policy_exemptions(
    tmp_path: Path,
) -> None:
    repo = _make_boundary_fixture(tmp_path)
    root_pyproject = repo / "pyproject.toml"
    root_pyproject.write_text(
        '[tool.uv.workspace]\nmembers = ["units/*"]\nexclude = ["units/user-app"]\n',
        encoding="utf-8",
    )
    (repo / ".sops.yaml").write_text(
        "creation_rules:\n  - path_regex: units/user/state/secrets/.*\\.json$\n",
        encoding="utf-8",
    )
    workflows = repo / ".github" / "workflows"
    workflows.mkdir(parents=True)
    ci = workflows / "ci.yml"
    ci.write_text(
        "jobs:\n"
        "  check:\n"
        "    steps:\n"
        "      - env:\n"
        "          MISE_SCOPE: machine\n"
        "        run: mise run check\n",
        encoding="utf-8",
    )
    units = load_units(repo)
    assert root_config_violations(repo, units) == []
    ci.write_text(
        "jobs:\n"
        "  check:\n"
        "    steps:\n"
        "      - run: cp units/user/state/secrets/dotfiles.json /tmp/leak\n",
        encoding="utf-8",
    )
    violations = root_config_violations(repo, units)
    assert any("root machine config references user-domain path" in item for item in violations)
    assert any("units/user/state/secrets/dotfiles.json" in item for item in violations)


def _copy_workflow_scope_fixture(repo_root: Path, tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    for relative in (
        ".github/workflows/ci.yml",
        ".github/workflows/user.yml",
        ".githooks/pre-push",
    ):
        source = repo_root / relative
        destination = repo / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    _write_unit(repo, "user", scope="user", kind="user-env")
    return repo


def test_workflow_scope_keeps_user_tests_in_the_user_workflow_only(
    tmp_path: Path, repo_root: Path
) -> None:
    repo = _copy_workflow_scope_fixture(repo_root, tmp_path)
    units = load_units(repo)
    assert workflow_scope_violations(repo, units) == []
    ci = repo / ".github/workflows/ci.yml"
    ci.write_text(ci.read_text(encoding="utf-8") + "\n      - run: mise run //units/user:test\n")
    violations = workflow_scope_violations(repo, units)
    assert any("references user unit path units/user" in item for item in violations)
    assert any("runs a user-scope unit test task" in item for item in violations)


@pytest.mark.parametrize(
    ("relative", "mutation", "expected"),
    [
        (
            ".github/workflows/ci.yml",
            ("MISE_SCOPE: machine", "MISE_SCOPE: user"),
            "sets a non-machine MISE_SCOPE",
        ),
        (
            ".github/workflows/ci.yml",
            ("env:", "schedule:\n  - cron: '0 0 * * *'\nenv:"),
            "has a schedule/workflow_dispatch trigger",
        ),
        (
            ".github/workflows/user.yml",
            ("MISE_SCOPE: user", "MISE_SCOPE: machine"),
            "sets a non-user MISE_SCOPE",
        ),
        (
            ".github/workflows/user.yml",
            ("MISE_SCOPE: user", "MISE_SCOPE: user\n          CHECK_FULL: 1"),
            "contains CHECK_FULL",
        ),
        (
            ".github/workflows/user.yml",
            ("units/user/", "units/legacy-user/"),
            "path selection misses units/user/",
        ),
        (
            ".github/workflows/user.yml",
            ("units/user/state/global", "units/legacy-user/state/global"),
            "locked job does not link units/user/state/global",
        ),
        (
            ".githooks/pre-push",
            ("exec mise run check", "GATE_FULL=1 exec mise run check"),
            "pre-push: contains GATE_FULL",
        ),
    ],
)
def test_workflow_scope_mutations_are_detected(
    tmp_path: Path,
    repo_root: Path,
    relative: str,
    mutation: tuple[str, str],
    expected: str,
) -> None:
    repo = _copy_workflow_scope_fixture(repo_root, tmp_path)
    path = repo / relative
    text = path.read_text(encoding="utf-8")
    old, new = mutation
    assert old in text, f"fixture mutation {old!r} not found in {relative}"
    path.write_text(text.replace(old, new), encoding="utf-8")
    units = load_units(repo)
    violations = workflow_scope_violations(repo, units)
    assert any(expected in item for item in violations), violations


def test_retired_owner_ceremony_tokens_are_absent(repo_root: Path) -> None:
    # Split the token so this guard does not match its own source or filename.
    needle = b"kan" + b"bei"
    listed = subprocess.check_output(["git", "-C", str(repo_root), "ls-files", "-z"]).split(b"\0")
    hits = []
    for raw in listed:
        if not raw:
            continue
        relative = raw.decode("utf-8")
        if needle in raw.lower():
            hits.append(relative)
            continue
        path = repo_root / relative
        if path.is_file() and needle in path.read_bytes().lower():
            hits.append(relative)
    assert hits == [], f"retired owner ceremony tokens remain: {hits}"
