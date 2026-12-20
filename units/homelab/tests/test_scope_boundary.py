"""The machine/user scope boundary stays one-way and home-free.

Scanning rules:
- Every leaf unit's ``unit.toml`` (at ``units/<unit>/`` or
  ``units/<group>/<unit>/``) supplies its kind and scope. Machine-scope units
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
- User-unit paths are derived from every manifest with ``scope = "user"`` plus
  the legacy top-level ``units/user`` alias. A repo-relative path literal that
  points into a user unit (for example ``units/user/...``, ``units/dotfiles/work/...``,
  ``../units/user/...``, an explicit relative path that resolves against the
  machine unit root into a user unit, or a Python ``Path("units") / "user"``
  construction) fails in machine units and in root machine configuration.
  Bare leaf tokens such as ``work/...`` or shell ``$work/...`` variables are not
  user-domain references. SOPS policy regexes and git pathspec exclusions (such
  as ``:(exclude)units/user/**``) are policy strings, not filesystem reads, and
  are ignored. The public bootstrap redirect in
  ``units/materia/state/components/gateway/Caddyfile`` is the one documented
  exception.
- Root machine configuration (``mise.toml``, ``pyproject.toml``, ``.sops.yaml``,
  ``.githooks/pre-push``, machine workflows and local actions) must not read
  user paths either; inline comments are ignored, while only ``.sops.yaml``
  policy regexes, workspace member/exclude entries and mise config roots are
  exempt. ``ci.yml`` runs with ``MISE_SCOPE: machine`` and no machine workflow
  names a user unit, while ``user.yml`` is the only workflow that runs
  user-scope tests with ``MISE_SCOPE: user``.
"""

from __future__ import annotations

import ast
import fnmatch
import posixpath
import re
import subprocess
import tomllib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

import pytest
from homelab.core.units import discover_unit_directories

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
    "units/dotfiles/engine/state/scripts/bootstrap.sh 302"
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
    """Parse every leaf unit manifest into its non-inferable facts by full path."""
    units: dict[str, Unit] = {}
    for unit_dir in discover_unit_directories(repo_root):
        manifest_path = unit_dir / "unit.toml"
        manifest = tomllib.loads(manifest_path.read_text(encoding="utf-8"))
        kind = manifest.get("kind")
        scope = manifest.get("scope")
        if not isinstance(kind, str) or not kind.strip():
            raise ValueError(f"{manifest_path.relative_to(repo_root)} has an invalid kind")
        if not isinstance(scope, str) or scope not in SCOPES:
            raise ValueError(f"{manifest_path.relative_to(repo_root)} has an invalid scope")
        unit_id = unit_dir.relative_to(repo_root).as_posix()
        units[unit_id] = Unit(unit_id, unit_dir, kind, scope)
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


def _uv_glob_matches(relative: str, pattern: str) -> bool:
    """Match a repo-relative path with uv's slash-aware workspace globs."""
    path_parts = tuple(part for part in PurePosixPath(relative).parts if part not in {"", "."})
    pattern_parts = tuple(
        part for part in PurePosixPath(pattern.rstrip("/")).parts if part not in {"", "."}
    )

    def match(path_index: int, pattern_index: int) -> bool:
        if pattern_index == len(pattern_parts):
            return path_index == len(path_parts)
        part = pattern_parts[pattern_index]
        if part == "**":
            return match(path_index, pattern_index + 1) or (
                path_index < len(path_parts) and match(path_index + 1, pattern_index)
            )
        if path_index == len(path_parts):
            return False
        return fnmatch.fnmatchcase(path_parts[path_index], part) and match(
            path_index + 1, pattern_index + 1
        )

    return match(0, 0)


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
        included = any(_uv_glob_matches(relative, pattern) for pattern in members)
        excluded = any(_uv_glob_matches(relative, pattern) for pattern in excludes)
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


LEGACY_USER_ALIAS = "units/user"


def user_unit_relpaths(repo_root: Path, units: dict[str, Unit]) -> tuple[str, ...]:
    return tuple(
        sorted(
            unit.path.relative_to(repo_root).as_posix()
            for unit in units.values()
            if unit.scope == USER_SCOPE
        )
    )


def user_boundary_paths(repo_root: Path, units: dict[str, Unit]) -> tuple[str, ...]:
    return tuple(sorted({*user_unit_relpaths(repo_root, units), LEGACY_USER_ALIAS}))


PATH_TOKEN = re.compile(r"(?<![\w./$%+@-])([^\s\"'`;:()\[\]]+)")
PATHSPEC_PREFIX = re.compile(r":\([^)]*\)$")
UNITS_PATH_MARKER = re.compile(r"(?<![\w.-])units/")
OPTION_PREFIX = re.compile(r"-[A-Za-z]+?(?=units/|\.\.?/|/)")
SHELL_COMMAND_SEPARATOR = re.compile(r"(?:&&|\|\||;)")
SHELL_ENV_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")


def _brace_expand(pattern: str) -> list[str]:
    start = pattern.find("{")
    if start == -1:
        return [pattern]
    depth = 0
    end = -1
    for index in range(start, len(pattern)):
        char = pattern[index]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                end = index
                break
    if end == -1:
        return [pattern]
    body = pattern[start + 1 : end]
    parts: list[str] = []
    part_start = 0
    depth = 0
    for index, char in enumerate(body):
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
        elif char == "," and depth == 0:
            parts.append(body[part_start:index])
            part_start = index + 1
    parts.append(body[part_start:])
    if len(parts) == 1:
        return [pattern]
    expanded: list[str] = []
    for part in parts:
        for replacement in _brace_expand(pattern[:start] + part + pattern[end + 1 :]):
            if replacement not in expanded:
                expanded.append(replacement)
    return expanded


def _user_group_roots(user_paths: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(
        sorted(
            {
                "/".join(path.split("/")[:2])
                for path in user_paths
                if len(path.split("/")) == 3 and path.startswith("units/")
            }
        )
    )


def _matches_user_path(normalized: str, user_paths: tuple[str, ...]) -> bool:
    group_roots = _user_group_roots(user_paths)
    for alternate in _brace_expand(normalized):
        candidate = posixpath.normpath(alternate)
        if any(candidate == path or candidate.startswith(f"{path}/") for path in user_paths):
            return True
        if any(candidate == root or candidate.startswith(f"{root}/") for root in group_roots):
            return True
        if not any(char in candidate for char in "*?["):
            continue
        parts = candidate.split("/")
        if parts[0] != "units":
            continue
        for target in (*user_paths, *group_roots):
            target_parts = target.split("/")
            shared = min(len(parts), len(target_parts))
            if all(
                fnmatch.fnmatchcase(target_part, pattern_part)
                for pattern_part, target_part in zip(
                    parts[:shared], target_parts[:shared], strict=True
                )
            ):
                return True
    return False


def _candidate_user_token(
    candidate: str, base_unit_id: str, user_paths: tuple[str, ...]
) -> str | None:
    option = OPTION_PREFIX.match(candidate)
    if option is not None:
        candidate = candidate[option.end() :]
    for match in UNITS_PATH_MARKER.finditer(candidate):
        fragment = candidate[match.start() :]
        if _matches_user_path(posixpath.normpath(fragment), user_paths):
            return fragment
    if candidate.startswith(("/", "$", "~")) or "://" in candidate:
        return None
    normalized = posixpath.normpath(posixpath.join(base_unit_id, candidate))
    if _matches_user_path(normalized, user_paths):
        return candidate
    return None


def _user_domain_reference(token: str) -> bool:
    return "/" in token and not token.startswith(":(")


def _normalize_shell_line(line: str) -> str:
    # Shell escaping and quote concatenation can hide path boundaries from a
    # token scan; removing escapes and quotes recovers the path the shell
    # actually passes while preserving the rest of the line.
    return line.replace("\\", "").replace("'", "").replace('"', "")


def _units_path_suffix(target: str) -> str | None:
    normalized = posixpath.normpath(target)
    parts = [part for part in normalized.split("/") if part not in ("", ".")]
    for index, part in enumerate(parts):
        if part == "units":
            return "/".join(parts[index:])
    return None


def _segment_base_after(segment: str, current: str) -> str:
    words = segment.split()
    while words and SHELL_ENV_ASSIGNMENT.match(words[0]):
        words.pop(0)
    if not words or words[0] not in {"cd", "pushd"}:
        return current
    args = [word for word in words[1:] if not word.startswith("-")]
    if not args:
        return current
    target = args[0]
    if "://" in target:
        return current
    if target.startswith(("/", "$", "~")):
        suffix = _units_path_suffix(target)
        if suffix is not None:
            return suffix
        return target
    normalized_target = posixpath.normpath(target)
    if normalized_target == "units" or normalized_target.startswith("units/"):
        return normalized_target
    return posixpath.normpath(posixpath.join(current, target))


def _line_user_tokens_with_base(
    line: str,
    user_paths: tuple[str, ...],
    *,
    base_unit_id: str,
) -> tuple[list[str], str]:
    tokens: list[str] = []
    normalized = _normalize_shell_line(line)
    base = base_unit_id
    for segment in SHELL_COMMAND_SEPARATOR.split(normalized):
        for match in PATH_TOKEN.finditer(segment):
            before = segment[: match.start()]
            raw = match.group(1)
            if PATHSPEC_PREFIX.search(before):
                continue
            if before.endswith(":") and raw[:1] in {"!", "^"}:
                continue
            if "=" in raw:
                pieces = [raw, *(part for part in raw.split("=")[1:] if part)]
            else:
                pieces = [raw]
            for piece in pieces:
                if "/" not in piece or not _user_domain_reference(piece):
                    continue
                token = _candidate_user_token(piece, base, user_paths)
                if token is None or token in tokens:
                    continue
                tokens.append(token)
        base = _segment_base_after(segment, base)
    return tokens, base


def _line_user_tokens(
    line: str,
    user_paths: tuple[str, ...],
    *,
    base_unit_id: str,
) -> list[str]:
    tokens, _ = _line_user_tokens_with_base(line, user_paths, base_unit_id=base_unit_id)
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


def _call_name(func: ast.expr) -> str:
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return ""


PATH_CALL_NAMES = {
    "Path",
    "PurePath",
    "PosixPath",
    "WindowsPath",
    "PurePosixPath",
    "PureWindowsPath",
    "join",
    "joinpath",
}


def _is_path_call(node: ast.Call) -> bool:
    return _call_name(node.func) in PATH_CALL_NAMES


def _constant_string_sequence(node: ast.expr) -> list[str] | None:
    if not isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return None
    values: list[str] = []
    for element in node.elts:
        if isinstance(element, ast.Starred):
            return None
        value = _constant_string(element)
        if value is None:
            return None
        values.append(value)
    return values


def _constant_string(node: ast.expr) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = _constant_string(node.left)
        right = _constant_string(node.right)
        if left is None or right is None:
            return None
        return left + right
    if isinstance(node, ast.JoinedStr):
        pieces: list[str] = []
        for value in node.values:
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                pieces.append(value.value)
            elif isinstance(value, ast.FormattedValue) and value.format_spec is None:
                inner = _constant_string(value.value)
                if inner is None:
                    return None
                pieces.append(str(inner))
            else:
                return None
        return "".join(pieces)
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "format"
    ):
        template = _constant_string(node.func.value)
        if template is None:
            return None
        args: list[str] = []
        for arg in node.args:
            if isinstance(arg, ast.Starred):
                sequence = _constant_string_sequence(arg.value)
                if sequence is None:
                    return None
                args.extend(sequence)
                continue
            value = _constant_string(arg)
            if value is None:
                return None
            args.append(value)
        kwargs: dict[str, str] = {}
        for keyword in node.keywords:
            if keyword.arg is None:
                return None
            value = _constant_string(keyword.value)
            if value is None:
                return None
            kwargs[keyword.arg] = value
        try:
            return template.format(*args, **kwargs)
        except (IndexError, KeyError, ValueError):
            return None
    return None


def _extend_constant_path_args(parts: list[str], args: list[ast.expr]) -> None:
    for arg in args:
        if isinstance(arg, ast.Starred):
            sequence = _constant_string_sequence(arg.value)
            if sequence is not None:
                parts.extend(sequence)
            continue
        value = _constant_path_parts(arg)
        if value is not None:
            parts.extend(value)


def _constant_path_parts(node: ast.expr) -> list[str] | None:
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        left = _constant_path_parts(node.left)
        right = _constant_path_parts(node.right)
        if left is None:
            return right
        if right is None:
            return left
        return [*left, *right]
    text = _constant_string(node)
    if text is not None:
        return [text]
    if isinstance(node, ast.Call):
        name = _call_name(node.func)
        if name == "joinpath":
            base = (
                _constant_path_parts(node.func.value)
                if isinstance(node.func, ast.Attribute)
                else None
            )
            parts = list(base or [])
            _extend_constant_path_args(parts, node.args)
            return parts or None
        if name in PATH_CALL_NAMES:
            parts: list[str] = []
            _extend_constant_path_args(parts, node.args)
            return parts
    return None


POLICY_DICT_KEYS = frozenset({"rule", "must", "exclude", "path_regex"})
POLICY_LIST_TARGET_SUFFIXES = ("exclude", "excludes", "ignore", "ignores")


def _is_policy_constant(value: str, node: ast.AST, parents: dict[ast.AST, ast.AST]) -> bool:
    stripped = value.strip()
    if stripped.startswith((":(", ":!", ":^")):
        return True
    current: ast.AST = node
    while current in parents:
        parent = parents[current]
        if isinstance(parent, ast.Call) and _call_name(parent.func) == "compile":
            return True
        if isinstance(parent, ast.Dict):
            for key, item in zip(parent.keys, parent.values, strict=False):
                if (
                    item is current
                    and isinstance(key, ast.Constant)
                    and key.value in POLICY_DICT_KEYS
                ):
                    return True
        if isinstance(parent, ast.Assign) and isinstance(current, (ast.List, ast.Tuple, ast.Set)):
            for target in parent.targets:
                if isinstance(target, ast.Name) and target.id.lower().endswith(
                    POLICY_LIST_TARGET_SUFFIXES
                ):
                    return True
        current = parent
    return False


def _python_user_path_violations(
    path: Path,
    text: str,
    relative: str,
    unit_id: str,
    user_paths: tuple[str, ...],
) -> list[str]:
    try:
        tree = ast.parse(text, filename=str(path))
    except SyntaxError as error:
        return [f"{relative}: cannot parse Python source: {error}"]
    violations: list[str] = []
    parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if CADDY_BOOTSTRAP_REDIRECT in node.value:
                continue
            parent = parents.get(node)
            in_path_expression = (
                isinstance(parent, ast.BinOp) and isinstance(parent.op, ast.Div)
            ) or (isinstance(parent, ast.Call) and _is_path_call(parent))
            if not in_path_expression and _is_policy_constant(node.value, node, parents):
                continue
            for token in _line_user_tokens(
                node.value.replace("\\", "/"), user_paths, base_unit_id=unit_id
            ):
                violations.append(
                    f"{relative}:{node.lineno}: machine unit {unit_id!r} references "
                    f"user-domain path {token!r}"
                )
            continue
        is_path_expression = (isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div)) or (
            isinstance(node, ast.Call) and _is_path_call(node)
        )
        if is_path_expression:
            parts = _constant_path_parts(node)
            if not parts:
                continue
            candidate = "/".join(part.replace("\\", "/").strip("/") for part in parts if part)
            for token in _line_user_tokens(candidate, user_paths, base_unit_id=unit_id):
                violations.append(
                    f"{relative}:{node.lineno}: machine unit {unit_id!r} constructs a "
                    f"user-domain path from literal {candidate!r} ({token!r})"
                )
            continue
        if isinstance(node, (ast.BinOp, ast.JoinedStr, ast.Call)):
            value = _constant_string(node)
            if value is None or CADDY_BOOTSTRAP_REDIRECT in value:
                continue
            if _is_policy_constant(value, node, parents):
                continue
            for token in _line_user_tokens(
                value.replace("\\", "/"), user_paths, base_unit_id=unit_id
            ):
                violations.append(
                    f"{relative}:{node.lineno}: machine unit {unit_id!r} references "
                    f"user-domain path {token!r}"
                )
    return violations


def source_path_violations(repo_root: Path, units: dict[str, Unit]) -> list[str]:
    """Find home-directory and user-domain path references in machine sources."""
    violations: list[str] = []
    user_paths = user_boundary_paths(repo_root, units)
    for unit in units.values():
        if unit.scope != MACHINE_SCOPE:
            continue
        for path in _scanned_source_files(unit):
            text = _read_text_file(path)
            if text is None:
                continue
            relative = path.relative_to(repo_root).as_posix()
            base_unit_id = unit.name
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
                tokens, base_unit_id = _line_user_tokens_with_base(
                    line, user_paths, base_unit_id=base_unit_id
                )
                for token in tokens:
                    violations.append(
                        f"{relative}:{lineno}: machine unit {unit.name!r} references "
                        f"user-domain path {token!r}"
                    )
            if path.suffix == ".py":
                violations.extend(
                    _python_user_path_violations(path, text, relative, unit.name, user_paths)
                )
    return violations


def _strip_inline_comment(line: str) -> str:
    quote: str | None = None
    escaped = False
    for index, char in enumerate(line):
        if escaped:
            escaped = False
            continue
        if char == "\\" and quote != "'":
            escaped = True
            continue
        if quote is not None:
            if char == quote:
                quote = None
            continue
        if char in {"'", '"'}:
            quote = char
            continue
        if char == "#" and (index == 0 or line[index - 1].isspace()):
            return line[:index]
    return line


def _machine_workflow_files(repo_root: Path) -> list[Path]:
    workflows = repo_root / ".github" / "workflows"
    if not workflows.is_dir():
        return []
    return sorted(
        path
        for path in workflows.iterdir()
        if path.is_file()
        and path.suffix in {".yml", ".yaml"}
        and path.name not in USER_ONLY_WORKFLOWS
    )


def _machine_action_files(repo_root: Path) -> list[Path]:
    actions = repo_root / ".github" / "actions"
    if not actions.is_dir():
        return []
    return sorted(path for path in actions.rglob("*") if path.is_file())


def _root_config_entries(repo_root: Path) -> dict[str, set[str]]:
    entries: dict[str, set[str]] = {"pyproject.toml": set(), "mise.toml": set()}
    root_pyproject = repo_root / "pyproject.toml"
    if root_pyproject.is_file():
        try:
            data = tomllib.loads(root_pyproject.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError:
            data = {}
        tool = data.get("tool")
        uv = tool.get("uv") if isinstance(tool, dict) else None
        workspace = uv.get("workspace") if isinstance(uv, dict) else None
        if isinstance(workspace, dict):
            for key in ("members", "exclude"):
                for entry in workspace.get(key, []) or []:
                    if isinstance(entry, str):
                        entries["pyproject.toml"].add(entry.rstrip("/"))
    root_mise = repo_root / "mise.toml"
    if root_mise.is_file():
        try:
            data = tomllib.loads(root_mise.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError:
            data = {}
        monorepo = data.get("monorepo")
        if isinstance(monorepo, dict):
            for entry in monorepo.get("config_roots", []) or []:
                if isinstance(entry, str):
                    entries["mise.toml"].add(entry.rstrip("/"))
    return entries


def root_config_violations(repo_root: Path, units: dict[str, Unit]) -> list[str]:
    """Find user-domain path reads in root machine configuration."""
    violations: list[str] = []
    user_paths = user_boundary_paths(repo_root, units)
    allowed_entries = _root_config_entries(repo_root)
    candidates = [repo_root / relative for relative in ROOT_MACHINE_FILES]
    candidates.extend(_machine_workflow_files(repo_root))
    candidates.extend(_machine_action_files(repo_root))
    seen: set[Path] = set()
    for path in candidates:
        if not path.is_file():
            continue
        resolved = path.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        text = _read_text_file(path)
        if text is None:
            continue
        relative = path.relative_to(repo_root).as_posix()
        for lineno, line in enumerate(text.splitlines(), start=1):
            content = _strip_inline_comment(line)
            if not content.strip():
                continue
            if relative == ".sops.yaml" and re.search(r"\bpath_regex\s*:", content):
                continue
            for token in _line_user_tokens(content, user_paths, base_unit_id="."):
                if token.rstrip("/,") in allowed_entries.get(relative, set()):
                    continue
                violations.append(
                    f"{relative}:{lineno}: root machine config references "
                    f"user-domain path {token!r}"
                )
    return violations


def _active_text(text: str) -> str:
    lines: list[str] = []
    for line in text.splitlines():
        content = _strip_inline_comment(line).strip()
        if content:
            lines.append(content)
    return "\n".join(lines)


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
    for workflow in _machine_workflow_files(repo_root):
        active_workflow = _active_text(workflow.read_text(encoding="utf-8"))
        for rel in user_paths:
            if re.search(rf"(?<![\w-]){re.escape(rel)}(?=$|[\s/:'\"`])", active_workflow):
                violations.append(f"{workflow.name}: references user unit path {rel}")
        if re.search(r"//units/(?:[^:\s]+):test", active_workflow) and any(
            f"//{rel}:test" in active_workflow for rel in user_paths
        ):
            violations.append(f"{workflow.name}: runs a user-scope unit test task")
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
        selection = re.search(r"grep -Eq '([^']+)'", active)
        if selection is None:
            violations.append("user.yml: missing path selection regex")
        else:
            pattern = selection.group(1)
            for rel in user_paths:
                if re.search(pattern, f"{rel}/probe") is None:
                    violations.append(f"user.yml: path selection misses {rel}/")
        if "units/dotfiles/engine/state/global" not in active:
            violations.append(
                "user.yml: locked job does not link units/dotfiles/engine/state/global"
            )
        if "units/dotfiles/engine/tests/apply-lane.sh" not in active:
            violations.append(
                "user.yml: apply-linux does not run units/dotfiles/engine/tests/apply-lane.sh"
            )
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
        "profile-app",
        scope="user",
        kind="app",
        pyproject="""\
[project]
name = "homelab-profile-app"
dependencies = ["homelab-core"]

[tool.uv.build-backend]
module-name = "homelab.profile_app"

[tool.uv.sources]
homelab-core = { workspace = true }
""",
        files={"src/homelab/profile_app/__init__.py": "THING = 1\n"},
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
dependencies = ["homelab-profile-app"]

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
extra = ["homelab-profile-app>=1"]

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
dev = ["homelab-profile-app"]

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
homelab-profile-app = { workspace = true }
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
alias = { path = "../profile-app" }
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
    with pytest.raises(
        AssertionError, match="machine unit 'units/tool'.*user unit 'units/profile-app'"
    ):
        assert_scope_boundary(repo)


def test_machine_unit_import_of_user_owned_module_fails(tmp_path: Path) -> None:
    repo = _make_boundary_fixture(tmp_path)
    (repo / "units/tool/src/homelab/tool/__init__.py").write_text(
        "from homelab.profile_app import THING\n", encoding="utf-8"
    )
    with pytest.raises(AssertionError, match="imports user-owned module 'homelab.profile_app'"):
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
    (repo / "units/profile-app/src/homelab/profile_app/home.py").write_text(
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
            'from pathlib import Path\nPATH = Path("../profile-app/README.md")\n',
        ),
        (
            "src/homelab/tool/bad.py",
            'from pathlib import Path\nPATH = Path("units/profile-app/VERSION")\n',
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
            "cat units/profile-app/VERSION\n",
        ),
        (
            "state/script.sh",
            "cat units/./user/state/config.toml\n",
        ),
        (
            "state/script.sh",
            "cat units//user/state/config.toml\n",
        ),
        (
            "state/script.sh",
            "cat units/foo/../user/state/config.toml\n",
        ),
        (
            "state/script.sh",
            "cp units/user/state/* /tmp/copy\n",
        ),
        (
            "state/script.sh",
            "cat units/user/$FILE\n",
        ),
        (
            "src/homelab/tool/bad.py",
            'from pathlib import Path\nPATH = Path("units").joinpath("user")\n',
        ),
        (
            "src/homelab/tool/bad.py",
            'from pathlib import PurePosixPath\nPATH = PurePosixPath("units") / "user"\n',
        ),
        (
            "src/homelab/tool/bad.py",
            'from pathlib import PurePosixPath\nPATH = PurePosixPath("units", "profile-app")\n',
        ),
        (
            "src/homelab/tool/bad.py",
            'from pathlib import PureWindowsPath\nPATH = PureWindowsPath("units", "profile-app")\n',
        ),
        (
            "src/homelab/tool/bad.py",
            'from pathlib import Path\nPATH = Path("units/user/state/*")\n',
        ),
        (
            "src/homelab/tool/bad.py",
            'from pathlib import Path\nPATH = Path.cwd() / "units" / "user"\n',
        ),
        (
            "src/homelab/tool/bad.py",
            'from pathlib import PureWindowsPath\nPATH = PureWindowsPath("units\\\\profile-app")\n',
        ),
        (
            "src/homelab/tool/bad.py",
            'PATH = "units/user/state/*"\n',
        ),
        (
            "src/homelab/tool/bad.py",
            'from pathlib import Path\nPATH = Path("units/" + "user/state/secrets")\n',
        ),
        (
            "src/homelab/tool/bad.py",
            'from pathlib import Path\nPATH = Path("units/{}/state".format("user"))\n',
        ),
        (
            "src/homelab/tool/bad.py",
            'from pathlib import Path\nPATH = Path("units").joinpath(*["user"])\n',
        ),
        (
            "src/homelab/tool/bad.py",
            'PATH = "units/" + "user/state/secrets"\n',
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


@pytest.mark.parametrize(
    "line",
    [
        'cat "$ROOT/units/user/state/config.toml"\n',
        "cat $ROOT/units/user/state/config.toml\n",
        "cat units/user/state/.*\n",
        "cat units/user/state/file\\ name\n",
        "cat state/../../user/state/file\n",
        "SRC=state/../../user/state/file\n",
        "cat units\\/user/state/file\n",
        "cat units/us\\er/state/file\n",
        "cat units/'user'/state\n",
        "cat -Iunits/user/state\n",
        "git ls-files :(exclude) units/user/state/file\n",
    ],
)
def test_normalized_glob_variable_and_interior_relative_paths_fail(
    tmp_path: Path, line: str
) -> None:
    repo = _make_boundary_fixture(tmp_path)
    destination = repo / "units/tool/state/script.sh"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(line, encoding="utf-8")
    with pytest.raises(AssertionError, match="user-domain path"):
        assert_scope_boundary(repo)


@pytest.mark.parametrize(
    "line",
    [
        "cat units/{user,hosts}/state/file\n",
        "cat units/us?r/state/file\n",
        "cd units && cat user/state/file\n",
        "cp units/*/state/file /tmp/copy\n",
        "cat units/*/*/state/file\n",
    ],
)
def test_shell_braces_globs_and_cd_changes_cannot_hide_user_paths(
    tmp_path: Path, line: str
) -> None:
    repo = _make_boundary_fixture(tmp_path)
    destination = repo / "units/tool/state/script.sh"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(line, encoding="utf-8")
    with pytest.raises(AssertionError, match="user-domain path"):
        assert_scope_boundary(repo)


@pytest.mark.parametrize(
    "content",
    [
        "cd units\ncat user/state/file\n",
        'cd "$REPO/units" && cat user/state/file\n',
    ],
)
def test_cross_line_and_variable_cd_changes_cannot_hide_user_paths(
    tmp_path: Path, content: str
) -> None:
    repo = _make_boundary_fixture(tmp_path)
    destination = repo / "units/tool/state/script.sh"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(content, encoding="utf-8")
    with pytest.raises(AssertionError, match="user-domain path"):
        assert_scope_boundary(repo)


def test_brace_expansion_does_not_truncate_user_alternative(tmp_path: Path) -> None:
    repo = _make_boundary_fixture(tmp_path)
    alternatives = ",".join([*(f"a{index}" for index in range(40)), "user"])
    destination = repo / "units/tool/state/script.sh"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        f"cat units/{{{alternatives}}}/state/file\n",
        encoding="utf-8",
    )
    with pytest.raises(AssertionError, match="user-domain path"):
        assert_scope_boundary(repo)


@pytest.mark.parametrize(
    "line",
    [
        "cp units/dotfiles/*/state/file /tmp/copy\n",
        "cp -r units/dotfiles /tmp/copy\n",
    ],
)
def test_grouped_user_globs_and_group_root_references_fail(tmp_path: Path, line: str) -> None:
    repo = _make_boundary_fixture(tmp_path)
    _write_unit(repo, "dotfiles/work", scope="user", kind="user-env")
    destination = repo / "units/tool/state/script.sh"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(line, encoding="utf-8")
    with pytest.raises(AssertionError, match="user-domain path"):
        assert_scope_boundary(repo)


def test_nested_user_boundary_ignores_leaf_tokens_and_shell_variables(tmp_path: Path) -> None:
    repo = _make_boundary_fixture(tmp_path)
    _write_unit(repo, "dotfiles/work", scope="user", kind="user-env")
    _write_unit(repo, "hosts/server", scope="machine", kind="host")
    (repo / "units/tool/state").mkdir()
    (repo / "units/tool/state/script.sh").write_text(
        'echo "$work/state/file"\ncat work/state/file\ncp work/other/thing /tmp/copy\n'
        "cat foo.units/work/state/file\ncat foo-units/work/state/file\n"
        "cat foo.units/user/state/file\ncat foo-units/user/state/file\n",
        encoding="utf-8",
    )
    (repo / "units/hosts/server/state").mkdir(parents=True)
    (repo / "units/hosts/server/state/script.sh").write_text(
        'echo "$work/state/file"\n', encoding="utf-8"
    )
    (repo / "units/tool/src/homelab/tool/paths.py").write_text(
        'from pathlib import Path\nPATH = Path("work/state/file")\nOTHER = "work/state/file"\n',
        encoding="utf-8",
    )
    assert_scope_boundary(repo)


@pytest.mark.parametrize(
    ("relative_unit", "relative_file", "content", "expected"),
    [
        (
            "tool",
            "state/script.sh",
            "cp units/dotfiles/work/state/file /tmp/copy\n",
            "references user-domain path 'units/dotfiles/work/state/file'",
        ),
        (
            "tool",
            "state/script.sh",
            "cp ../dotfiles/work/state/file /tmp/copy\n",
            "references user-domain path",
        ),
        (
            "tool",
            "state/script.sh",
            "cp ../units/dotfiles/work/state/file /tmp/copy\n",
            "references user-domain path",
        ),
        (
            "hosts/server",
            "state/script.sh",
            "cp ../../dotfiles/work/state/file /tmp/copy\n",
            "references user-domain path",
        ),
        (
            "tool",
            "src/homelab/tool/bad.py",
            'from pathlib import Path\nPATH = Path("units") / "dotfiles" / "work"\n',
            "constructs a user-domain path",
        ),
        (
            "tool",
            "src/homelab/tool/bad.py",
            'from pathlib import Path\nPATH = Path("../dotfiles/work/state/file")\n',
            "references user-domain path",
        ),
        (
            "tool",
            "state/script.sh",
            "SRC=../dotfiles/work/state/file\n",
            "references user-domain path",
        ),
        (
            "tool",
            "state/script.sh",
            "cp ../dotfiles//work/state/file /tmp/copy\n",
            "references user-domain path",
        ),
        (
            "tool",
            "state/script.sh",
            "cat units/dotfiles/./work/state/file\n",
            "references user-domain path",
        ),
        (
            "tool",
            "state/script.sh",
            "cat state/../../dotfiles/work/state/file\n",
            "references user-domain path",
        ),
        (
            "hosts/server",
            "state/script.sh",
            "SRC=state/../../../dotfiles/work/state/file\n",
            "references user-domain path",
        ),
        (
            "tool",
            "state/script.sh",
            "cat state/../../dotfiles/work/state/.*\n",
            "references user-domain path",
        ),
    ],
)
def test_full_path_and_resolved_relative_references_to_nested_user_unit_fail(
    tmp_path: Path,
    relative_unit: str,
    relative_file: str,
    content: str,
    expected: str,
) -> None:
    repo = _make_boundary_fixture(tmp_path)
    _write_unit(repo, "dotfiles/work", scope="user", kind="user-env")
    if relative_unit != "tool":
        _write_unit(repo, relative_unit, scope="machine", kind="host")
    destination = repo / "units" / relative_unit / relative_file
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(content, encoding="utf-8")
    with pytest.raises(AssertionError, match=re.escape(expected)):
        assert_scope_boundary(repo)


def test_policy_regex_and_pathspec_exclusion_are_not_user_domain_reads(tmp_path: Path) -> None:
    repo = _make_boundary_fixture(tmp_path)
    (repo / "units/tool/src/homelab/tool/policy.py").write_text(
        "import re\n"
        'PATTERN = re.compile(r"units/user/state/private/.*\\.json$")\n'
        'PATTERN_CLASS = re.compile(r"units/profile-app/state/secrets/foo[0-9]+\\.json$")\n'
        'suffix = "state"\n'
        'PATTERN_CONCAT = re.compile("units/user/" + suffix)\n'
        'EXCLUDE = ":(exclude)units/user/**"\n'
        'EXCLUDE_EXTRA = ":(exclude)units/profile-app/**"\n'
        'EXCLUDE_SHORT = ":!units/user/**"\n'
        'EXCLUDE_SHORT_CARET = ":^units/profile-app/**"\n',
        encoding="utf-8",
    )
    (repo / "units/tool/state").mkdir()
    (repo / "units/tool/state/exclude.sh").write_text(
        "git ls-files -- ':!units/user/**'\ngit ls-files -- ':^units/profile-app/**'\n",
        encoding="utf-8",
    )
    assert_scope_boundary(repo)


@pytest.mark.parametrize(
    "content",
    [
        'import glob\nPATHS = glob.glob("units/user/state/.*")\n',
        'GLOB = "units/user/state/.*"\n',
        'GLOB = "units/user/**"\n',
        'GLOB = "units\\\\user\\\\state"\n',
    ],
)
def test_non_policy_glob_and_generic_string_constants_fail(tmp_path: Path, content: str) -> None:
    repo = _make_boundary_fixture(tmp_path)
    destination = repo / "units/tool/src/homelab/tool/bad.py"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(content, encoding="utf-8")
    with pytest.raises(AssertionError, match="user-domain path"):
        assert_scope_boundary(repo)


def test_the_caddy_bootstrap_redirect_is_the_only_documented_path_exception(
    tmp_path: Path,
) -> None:
    repo = _make_boundary_fixture(tmp_path)
    _write_unit(repo, "materia", scope="machine", kind="materia")
    _write_unit(repo, "dotfiles/engine", scope="user", kind="user-env")
    caddy = repo / "units/materia/state/components/gateway/Caddyfile"
    caddy.parent.mkdir(parents=True)
    caddy.write_text(
        "bootstrap.sammohr.dev {\n"
        "\tredir https://raw.githubusercontent.com/smores56/homelab/main/"
        "units/dotfiles/engine/state/scripts/bootstrap.sh 302\n"
        "}\n",
        encoding="utf-8",
    )
    assert_scope_boundary(repo)
    caddy.write_text(
        "bootstrap.sammohr.dev {\n"
        "\tredir https://raw.githubusercontent.com/smores56/homelab/main/"
        "units/dotfiles/engine/state/scripts/other.sh 302\n"
        "}\n",
        encoding="utf-8",
    )
    with pytest.raises(
        AssertionError,
        match="references user-domain path 'units/dotfiles/engine/state/scripts/other.sh'",
    ):
        assert_scope_boundary(repo)


def test_root_machine_config_reads_of_user_paths_fail_with_policy_exemptions(
    tmp_path: Path,
) -> None:
    repo = _make_boundary_fixture(tmp_path)
    root_pyproject = repo / "pyproject.toml"
    root_pyproject.write_text(
        '[tool.uv.workspace]\nmembers = ["units/*"]\nexclude = ["units/profile-app"]\n',
        encoding="utf-8",
    )
    (repo / ".sops.yaml").write_text(
        "creation_rules:\n"
        "  - path_regex: units/user/state/private/.*\\.json$\n"
        "  - path_regex: units/profile-app/state/secrets/foo[0-9]+\\.json$\n",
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
        "      - run: cp units/user/state/private/token.json /tmp/leak\n",
        encoding="utf-8",
    )
    violations = root_config_violations(repo, units)
    assert any("root machine config references user-domain path" in item for item in violations)
    assert any("units/user/state/private/token.json" in item for item in violations)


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
    _write_unit(repo, "dotfiles/engine", scope="user", kind="user-env")
    return repo


def test_root_workspace_excludes_allow_trailing_commas(tmp_path: Path) -> None:
    repo = _make_boundary_fixture(tmp_path)
    _write_unit(repo, "dotfiles/common", scope="user", kind="profile")
    (repo / "pyproject.toml").write_text(
        '[tool.uv.workspace]\nmembers = ["units/*", "units/dotfiles/*"]\n'
        'exclude = [\n  "units/dotfiles/common",\n]\n',
        encoding="utf-8",
    )
    assert root_config_violations(repo, load_units(repo)) == []


def test_workspace_member_names_use_uv_glob_semantics(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "pyproject.toml").write_text(
        '[tool.uv.workspace]\nmembers = ["units/*", "units/hosts/*", "units/agents/*", '
        '"units/dotfiles/*"]\nexclude = ["units/hosts/server"]\n',
        encoding="utf-8",
    )
    _write_unit(repo, "homelab", scope="machine", kind="library")
    _write_unit(repo, "dotfiles/work", scope="user", kind="user-env")
    _write_unit(repo, "hosts/server", scope="machine", kind="host")
    _write_unit(repo, "agents/agent-egress", scope="machine", kind="app")
    units = load_units(repo)
    assert workspace_member_names(repo, units) == {
        "units/homelab",
        "units/dotfiles/work",
        "units/agents/agent-egress",
    }
    (repo / "pyproject.toml").write_text(
        '[tool.uv.workspace]\nmembers = ["units/*"]\n', encoding="utf-8"
    )
    assert workspace_member_names(repo, units) == {"units/homelab"}


def test_root_machine_config_scans_yaml_workflows_and_actions(
    tmp_path: Path,
) -> None:
    repo = _make_boundary_fixture(tmp_path)
    workflows = repo / ".github/workflows"
    workflows.mkdir(parents=True)
    extra = workflows / "publish-images.yaml"
    extra.write_text(
        "jobs:\n"
        "  x:\n"
        "    steps:\n"
        "      - run: cp units/user/state/private/token.json /tmp/leak # path_regex: ignored\n",
        encoding="utf-8",
    )
    action = repo / ".github/actions/local/action.yml"
    action.parent.mkdir(parents=True)
    action.write_text(
        "runs:\n"
        "  using: composite\n"
        "  steps:\n"
        "    - run: cp units/user/state/config.toml /tmp/leak\n",
        encoding="utf-8",
    )
    units = load_units(repo)
    violations = root_config_violations(repo, units)
    assert any(
        "publish-images.yaml" in item and "units/user/state/private/token.json" in item
        for item in violations
    )
    assert any(
        ".github/actions/local/action.yml" in item and "units/user/state/config.toml" in item
        for item in violations
    )
    extra.write_text(
        "jobs:\n  x:\n    steps:\n      - run: echo ok # units/user/state/private/token.json\n",
        encoding="utf-8",
    )
    action.write_text(
        "runs:\n  using: composite\n  steps:\n    - run: echo ok # units/user/state/config.toml\n",
        encoding="utf-8",
    )
    assert root_config_violations(repo, units) == []


def test_workflow_scope_requires_grouped_user_path_selection(
    tmp_path: Path, repo_root: Path
) -> None:
    repo = _copy_workflow_scope_fixture(repo_root, tmp_path)
    _write_unit(repo, "dotfiles/work", scope="user", kind="user-env")
    assert workflow_scope_violations(repo, load_units(repo)) == []
    user = repo / ".github/workflows/user.yml"
    original = user.read_text(encoding="utf-8")
    broken = original.replace("units/dotfiles/|", "")
    assert broken != original
    user.write_text(broken, encoding="utf-8")
    violations = workflow_scope_violations(repo, load_units(repo))
    assert any("path selection misses units/dotfiles/work/" in item for item in violations)
    user.write_text(original, encoding="utf-8")
    ci = repo / ".github/workflows/ci.yml"
    ci_text = ci.read_text(encoding="utf-8")
    ci.write_text(
        ci_text + "\n      - run: cp units/dotfiles/work/state/home/file /tmp/leak\n",
        encoding="utf-8",
    )
    violations = workflow_scope_violations(repo, load_units(repo))
    assert any("references user unit path units/dotfiles/work" in item for item in violations)


def test_workflow_scope_rejects_user_paths_in_other_machine_workflows(
    tmp_path: Path, repo_root: Path
) -> None:
    repo = _copy_workflow_scope_fixture(repo_root, tmp_path)
    extra = repo / ".github/workflows/publish-images.yaml"
    extra.write_text(
        "jobs:\n"
        "  x:\n"
        "    steps:\n"
        "      - run: cp units/dotfiles/engine/state/private/token.json /tmp/leak\n",
        encoding="utf-8",
    )
    violations = workflow_scope_violations(repo, load_units(repo))
    assert any(
        "publish-images.yaml: references user unit path units/dotfiles/engine" in item
        for item in violations
    )
    extra.write_text(
        "jobs:\n  x:\n    steps:\n      - run: echo ok # units/dotfiles/engine/state/private/token.json\n",
        encoding="utf-8",
    )
    assert workflow_scope_violations(repo, load_units(repo)) == []


def test_container_ignores_exclude_grouped_user_units(repo_root: Path) -> None:
    for name in (".dockerignore", ".containerignore"):
        lines = {
            line.strip() for line in (repo_root / name).read_text(encoding="utf-8").splitlines()
        }
        assert "units/dotfiles" in lines
        assert "units/user" not in lines


def test_workflow_scope_keeps_user_tests_in_the_user_workflow_only(
    tmp_path: Path, repo_root: Path
) -> None:
    repo = _copy_workflow_scope_fixture(repo_root, tmp_path)
    units = load_units(repo)
    assert workflow_scope_violations(repo, units) == []
    ci = repo / ".github/workflows/ci.yml"
    ci.write_text(
        ci.read_text(encoding="utf-8") + "\n      - run: mise run //units/dotfiles/engine:test\n"
    )
    violations = workflow_scope_violations(repo, units)
    assert any("references user unit path units/dotfiles/engine" in item for item in violations)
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
            ("units/dotfiles/|", ""),
            "path selection misses units/dotfiles/engine/",
        ),
        (
            ".github/workflows/user.yml",
            ("units/dotfiles/engine/state/global", "units/legacy-dotfiles/state/global"),
            "locked job does not link units/dotfiles/engine/state/global",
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
