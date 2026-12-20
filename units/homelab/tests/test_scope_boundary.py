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
- A repo-relative path literal that points into the top-level ``user/`` domain
  (for example ``../user/...``, ``user/...``, ``Path("user")`` or a ``/``
  construction with ``"user"``) also fails. SOPS policy regexes and git
  pathspec exclusions (such as ``:(exclude)user/**``) are policy strings, not
  filesystem reads, and are ignored.
"""

from __future__ import annotations

import ast
import fnmatch
import re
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

USER_DOMAIN_TOKEN = re.compile(
    r"""(?<![\w./-])(?:(?:\.\./)+|\./)?(?:units/)?user(?:/[^\s"'`,;:()\[\]{}]*)?(?=$|[\s"'`,;:)\]}])"""
)
USER_PATH_MAGIC = frozenset("*?[]{}()|^$\\")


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


def _python_user_path_violations(path: Path, text: str, relative: str, unit_name: str) -> list[str]:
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
        for match in USER_DOMAIN_TOKEN.finditer(node.value):
            token = match.group(0)
            if _user_domain_reference(token):
                violations.append(
                    f"{relative}:{node.lineno}: machine unit {unit_name!r} references "
                    f"user-domain path {token!r}"
                )
        if node.value != "user":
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
                "user-domain path from literal 'user'"
            )
    return violations


def source_path_violations(repo_root: Path, units: dict[str, Unit]) -> list[str]:
    """Find home-directory and user-domain path references in machine sources."""
    violations: list[str] = []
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
                for match in USER_DOMAIN_TOKEN.finditer(line):
                    token = match.group(0)
                    if _user_domain_reference(token):
                        violations.append(
                            f"{relative}:{lineno}: machine unit {unit.name!r} references "
                            f"user-domain path {token!r}"
                        )
            if path.suffix == ".py":
                violations.extend(_python_user_path_violations(path, text, relative, unit.name))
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
    assert_scope_boundary(repo_root)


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
            "state/script.sh",
            "cp ../user/runbook.md /tmp/copy\n",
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
        'PATTERN = re.compile(r"user/secrets/.*\\.json$")\n'
        'EXCLUDE = ":(exclude)user/**"\n',
        encoding="utf-8",
    )
    assert_scope_boundary(repo)
