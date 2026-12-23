"""Guard homelab.* ownership, uv workspace dependency edges, and the mise graph."""

from __future__ import annotations

import ast
import json
import re
import shutil
import subprocess
import tomllib
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

CORE_DISTRIBUTION = "homelab-core"


@dataclass(frozen=True)
class WorkspaceUnit:
    root: Path
    relative_root: str
    distribution: str
    module_name: str
    namespace: bool
    owned_prefixes: tuple[str, ...]
    manifest: dict[str, Any]


@dataclass(frozen=True)
class CrossUnitImport:
    consumer_root: str
    target: str
    module: str
    path: str
    line: int


@dataclass(frozen=True)
class WorkspaceEdge:
    consumer_root: str
    target_root: str
    target_distribution: str


def _load_toml(path: Path) -> dict[str, Any]:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def _normalize_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _dependency_name(spec: str) -> str:
    match = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", spec)
    if match is None:
        raise ValueError(f"cannot parse dependency specifier {spec!r}")
    return _normalize_name(match.group(1))


def _dependency_names(specs: Any) -> set[str]:
    if not isinstance(specs, list):
        return set()
    names: set[str] = set()
    for spec in specs:
        if not isinstance(spec, str):
            raise ValueError(f"dependency entry must be a string, got {spec!r}")
        names.add(_dependency_name(spec))
    return names


def _dependency_groups(manifest: dict[str, Any]) -> dict[str, set[str]]:
    raw_groups = manifest.get("dependency-groups")
    if not isinstance(raw_groups, dict):
        return {}
    groups: dict[str, set[str]] = {}
    for group, entries in raw_groups.items():
        groups[str(group)] = _dependency_names(entries)
    return groups


def _declared_dependencies(manifest: dict[str, Any]) -> set[str]:
    names: set[str] = set()
    project = manifest.get("project")
    if isinstance(project, dict):
        names |= _dependency_names(project.get("dependencies"))
        optional = project.get("optional-dependencies")
        if isinstance(optional, dict):
            for specs in optional.values():
                names |= _dependency_names(specs)
    for specs in _dependency_groups(manifest).values():
        names |= specs
    return names


def _is_dev_test_group(name: str) -> bool:
    lowered = name.lower()
    return "dev" in lowered or "test" in lowered


def _dev_test_dependencies(manifest: dict[str, Any]) -> set[str]:
    names: set[str] = set()
    for group, specs in _dependency_groups(manifest).items():
        if _is_dev_test_group(group):
            names |= specs
    project = manifest.get("project")
    if isinstance(project, dict):
        optional = project.get("optional-dependencies")
        if isinstance(optional, dict):
            for group, specs in optional.items():
                if isinstance(group, str) and _is_dev_test_group(group):
                    names |= _dependency_names(specs)
    return names


def workspace_member_roots(repo_root: Path) -> list[Path]:
    root = repo_root.resolve()
    manifest = _load_toml(root / "pyproject.toml")
    workspace = manifest.get("tool", {}).get("uv", {}).get("workspace", {})
    members = workspace.get("members", [])
    excludes = workspace.get("exclude", [])
    excluded: set[Path] = set()
    for pattern in excludes:
        excluded.update(path.resolve() for path in root.glob(pattern))
    roots: set[Path] = set()
    for pattern in members:
        for path in root.glob(pattern):
            if (
                path.is_dir()
                and path.resolve() not in excluded
                and (path / "pyproject.toml").is_file()
            ):
                roots.add(path.resolve())
    return sorted(roots, key=lambda path: path.relative_to(root).as_posix())


def derive_owned_prefixes(unit_root: Path, module_name: str, namespace: bool) -> tuple[str, ...]:
    if module_name == "homelab" and namespace:
        package_root = unit_root / "src" / "homelab"
        if not package_root.is_dir():
            return ()
        prefixes: list[str] = []
        for child in sorted(package_root.iterdir(), key=lambda path: path.name):
            if child.name.startswith(".") or child.name == "__pycache__":
                continue
            if child.is_dir():
                if any(path.suffix == ".py" for path in child.rglob("*.py")):
                    prefixes.append(f"homelab.{child.name}")
            elif child.is_file() and child.suffix == ".py" and child.stem != "__init__":
                prefixes.append(f"homelab.{child.stem}")
        return tuple(prefixes)
    return (module_name,)


def load_workspace_units(repo_root: Path) -> list[WorkspaceUnit]:
    root = repo_root.resolve()
    units: list[WorkspaceUnit] = []
    for unit_root in workspace_member_roots(root):
        manifest = _load_toml(unit_root / "pyproject.toml")
        project = manifest.get("project")
        if not isinstance(project, dict):
            raise ValueError(f"{unit_root}/pyproject.toml has no [project] table")
        project_name = project.get("name")
        if not isinstance(project_name, str) or not project_name:
            raise ValueError(f"{unit_root}/pyproject.toml has no project.name")
        build_backend = manifest.get("tool", {}).get("uv", {}).get("build-backend", {})
        module_name = build_backend.get("module-name")
        if not isinstance(module_name, str) or not module_name:
            raise ValueError(f"{unit_root}/pyproject.toml has no tool.uv.build-backend.module-name")
        namespace = bool(build_backend.get("namespace", False))
        units.append(
            WorkspaceUnit(
                root=unit_root,
                relative_root=unit_root.relative_to(root).as_posix(),
                distribution=_normalize_name(project_name),
                module_name=module_name,
                namespace=namespace,
                owned_prefixes=derive_owned_prefixes(unit_root, module_name, namespace),
                manifest=manifest,
            )
        )
    return units


def build_ownership_map(units: Sequence[WorkspaceUnit]) -> dict[str, str]:
    owners: dict[str, str] = {}
    for unit in units:
        for prefix in unit.owned_prefixes:
            previous = owners.get(prefix)
            if previous is not None and previous != unit.distribution:
                raise ValueError(
                    f"module prefix {prefix} is owned by both {previous} and {unit.distribution}"
                )
            owners[prefix] = unit.distribution
    return owners


def resolve_owner(module: str, owners: Mapping[str, str]) -> str | None:
    matches = [prefix for prefix in owners if module == prefix or module.startswith(f"{prefix}.")]
    if not matches:
        return None
    return owners[max(matches, key=len)]


def _imported_homelab_modules(tree: ast.AST) -> list[tuple[str, int]]:
    modules: list[tuple[str, int]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "homelab" or alias.name.startswith("homelab."):
                    modules.append((alias.name, node.lineno))
        elif isinstance(node, ast.ImportFrom):
            if node.level != 0 or node.module is None:
                continue
            if node.module == "homelab":
                for alias in node.names:
                    if alias.name == "*":
                        modules.append((node.module, node.lineno))
                    else:
                        modules.append((f"homelab.{alias.name}", node.lineno))
            elif node.module.startswith("homelab."):
                modules.append((node.module, node.lineno))
    return sorted(modules, key=lambda item: (item[1], item[0]))


def _python_files(unit_root: Path) -> list[Path]:
    files: list[Path] = []
    for slot in ("src", "tests"):
        base = unit_root / slot
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            files.append(path)
    return files


def collect_cross_unit_imports(
    repo_root: Path, units: Sequence[WorkspaceUnit], owners: Mapping[str, str]
) -> list[CrossUnitImport]:
    root = repo_root.resolve()
    imports: list[CrossUnitImport] = []
    for unit in units:
        for path in _python_files(unit.root):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for module, line in _imported_homelab_modules(tree):
                owner = resolve_owner(module, owners)
                if owner is None:
                    relative_path = path.relative_to(root).as_posix()
                    raise ValueError(
                        f"{relative_path}:{line}: imported module {module!r} has no workspace owner"
                    )
                if owner == unit.distribution:
                    continue
                imports.append(
                    CrossUnitImport(
                        consumer_root=unit.relative_root,
                        target=owner,
                        module=module,
                        path=path.relative_to(root).as_posix(),
                        line=line,
                    )
                )
    return imports


def source_entry_problem(repo_root: Path, unit: WorkspaceUnit, target: str) -> str | None:
    tool = unit.manifest.get("tool")
    uv = tool.get("uv") if isinstance(tool, dict) else None
    sources = uv.get("sources") if isinstance(uv, dict) else None
    if not isinstance(sources, dict):
        return f"[tool.uv.sources] has no entry for {target}"
    target_norm = _normalize_name(target)
    entry: Any = None
    found = False
    for name, value in sources.items():
        if isinstance(name, str) and _normalize_name(name) == target_norm:
            entry = value
            found = True
            break
    if not found:
        return f"[tool.uv.sources] has no entry for {target}"
    if not isinstance(entry, dict):
        return f"[tool.uv.sources] entry for {target} must be a table"
    if entry.get("workspace") is True:
        return None
    path_value = entry.get("path")
    if isinstance(path_value, str) and path_value:
        resolved = (unit.root / path_value).resolve()
        if not resolved.is_relative_to(repo_root.resolve()):
            return f"[tool.uv.sources] path {path_value!r} for {target} escapes the repository"
        return None
    return f"[tool.uv.sources] entry for {target} must set workspace = true or an in-repo path"


def unit_has_tests(unit_root: Path) -> bool:
    tests = unit_root / "tests"
    if not tests.is_dir():
        return False
    return any(
        path.is_file()
        and path.suffix == ".py"
        and (path.name.startswith("test_") or path.name.endswith("_test.py"))
        for path in tests.rglob("*.py")
    )


def workspace_dependency_violations(repo_root: Path) -> list[str]:
    root = repo_root.resolve()
    units = load_workspace_units(root)
    if not units:
        return [f"{root}: uv workspace has no member packages"]
    owners = build_ownership_map(units)
    imports = collect_cross_unit_imports(root, units, owners)
    targets_by_consumer: dict[str, set[str]] = {unit.relative_root: set() for unit in units}
    import_locations: dict[tuple[str, str], list[str]] = {}
    for record in imports:
        targets_by_consumer[record.consumer_root].add(record.target)
        key = (record.consumer_root, record.target)
        import_locations.setdefault(key, []).append(
            f"{record.path}:{record.line} imports {record.module}"
        )

    violations: list[str] = []
    for unit in units:
        declared = _declared_dependencies(unit.manifest)
        checked_sources: set[str] = set()
        for target in sorted(targets_by_consumer[unit.relative_root]):
            locations = ", ".join(sorted(import_locations[(unit.relative_root, target)]))
            if target not in declared:
                violations.append(
                    f"{unit.relative_root}: does not declare {target} in project.dependencies, "
                    f"project.optional-dependencies, or dependency-groups (imported by {locations})"
                )
            problem = source_entry_problem(root, unit, target)
            checked_sources.add(target)
            if problem is not None:
                violations.append(
                    f"{unit.relative_root}: {problem} (required by cross-unit import: {locations})"
                )
        if not unit_has_tests(unit.root) or unit.distribution == CORE_DISTRIBUTION:
            continue
        dev_test = _dev_test_dependencies(unit.manifest)
        if CORE_DISTRIBUTION not in dev_test:
            violations.append(
                f"{unit.relative_root}: test-bearing unit must declare {CORE_DISTRIBUTION} in a "
                "dev/test dependency group for the homelab.testing pytest11 plugin"
            )
        elif CORE_DISTRIBUTION not in checked_sources:
            problem = source_entry_problem(root, unit, CORE_DISTRIBUTION)
            if problem is not None:
                violations.append(
                    f"{unit.relative_root}: {problem} "
                    "(required by test-bearing unit plugin dependency)"
                )
    return violations


def required_workspace_edges(repo_root: Path) -> set[WorkspaceEdge]:
    root = repo_root.resolve()
    units = load_workspace_units(root)
    owners = build_ownership_map(units)
    imports = collect_cross_unit_imports(root, units, owners)
    roots_by_distribution = {unit.distribution: unit.relative_root for unit in units}
    edges: set[WorkspaceEdge] = set()
    for record in imports:
        edges.add(
            WorkspaceEdge(
                consumer_root=record.consumer_root,
                target_root=roots_by_distribution[record.target],
                target_distribution=record.target,
            )
        )
    core_root = roots_by_distribution.get(CORE_DISTRIBUTION)
    if core_root is not None:
        for unit in units:
            if unit.distribution != CORE_DISTRIBUTION and unit_has_tests(unit.root):
                edges.add(
                    WorkspaceEdge(
                        consumer_root=unit.relative_root,
                        target_root=core_root,
                        target_distribution=CORE_DISTRIBUTION,
                    )
                )
    return edges


def load_mise_graph_projects(repo_root: Path) -> list[dict[str, Any]]:
    mise = shutil.which("mise")
    assert mise is not None, "mise executable not found on PATH"
    completed = subprocess.run(
        [mise, "tasks", "graph", "--json"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, (
        f"mise tasks graph --json failed ({completed.returncode}): {completed.stderr}"
    )
    payload: Any = json.loads(completed.stdout)
    assert isinstance(payload, dict), "mise tasks graph --json payload is not an object"
    raw_projects = payload.get("projects")
    assert isinstance(raw_projects, list), "mise tasks graph --json has no projects list"
    projects: list[dict[str, Any]] = []
    for raw_project in raw_projects:
        assert isinstance(raw_project, dict), "mise tasks graph project entry is not an object"
        projects.append(raw_project)
    return projects


def missing_mise_graph_edges(
    projects: Sequence[Mapping[str, Any]], required_edges: Iterable[WorkspaceEdge]
) -> list[str]:
    by_root: dict[str, Mapping[str, Any]] = {}
    for project in projects:
        project_root = project.get("root")
        if isinstance(project_root, str):
            by_root[project_root] = project
    missing: list[str] = []
    for edge in sorted(
        required_edges,
        key=lambda item: (item.consumer_root, item.target_root, item.target_distribution),
    ):
        consumer = by_root.get(edge.consumer_root)
        if consumer is None:
            missing.append(f"mise tasks graph has no project for {edge.consumer_root}")
            continue
        target = by_root.get(edge.target_root)
        if target is None:
            missing.append(f"mise tasks graph has no project for {edge.target_root}")
            continue
        target_id = target.get("id")
        raw_dependencies = consumer.get("dependencies")
        dependencies = raw_dependencies if isinstance(raw_dependencies, list) else []
        if not isinstance(target_id, str):
            missing.append(f"mise tasks graph project {edge.target_root} has no string id")
        elif target_id not in dependencies:
            missing.append(
                f"mise tasks graph project {edge.consumer_root} ({consumer.get('id')}) is "
                f"missing dependency {target_id} for {edge.target_distribution}"
            )
    return missing


def _write_fixture_repo(repo_root: Path) -> Path:
    (repo_root / "pyproject.toml").write_text(
        """[project]
name = "fixture-workspace"
version = "0.0.0"
requires-python = ">=3.14"

[tool.uv.workspace]
members = ["units/*"]
""",
        encoding="utf-8",
    )
    core = repo_root / "units" / "core"
    (core / "src" / "homelab" / "core").mkdir(parents=True)
    (core / "src" / "homelab" / "core" / "__init__.py").write_text("", encoding="utf-8")
    (core / "tests").mkdir()
    (core / "tests" / "test_core.py").write_text(
        "def test_core():\n    assert True\n", encoding="utf-8"
    )
    (core / "pyproject.toml").write_text(
        """[project]
name = "homelab-core"
version = "0.0.1"
requires-python = ">=3.14"
dependencies = []

[tool.uv.build-backend]
module-name = "homelab"
namespace = true
""",
        encoding="utf-8",
    )

    target = repo_root / "units" / "target"
    (target / "src" / "homelab" / "target").mkdir(parents=True)
    (target / "src" / "homelab" / "target" / "__init__.py").write_text(
        "VALUE = 1\n", encoding="utf-8"
    )
    (target / "pyproject.toml").write_text(
        """[project]
name = "homelab-target"
version = "0.0.1"
requires-python = ">=3.14"
dependencies = []

[tool.uv.build-backend]
module-name = "homelab.target"
namespace = true
""",
        encoding="utf-8",
    )

    consumer = repo_root / "units" / "consumer"
    (consumer / "src" / "homelab" / "consumer").mkdir(parents=True)
    (consumer / "src" / "homelab" / "consumer" / "worker.py").write_text(
        "from homelab.target import VALUE\n", encoding="utf-8"
    )
    (consumer / "tests").mkdir()
    (consumer / "tests" / "test_consumer.py").write_text(
        """from homelab.consumer.worker import VALUE


def test_worker_imports_target():
    assert VALUE == 1
""",
        encoding="utf-8",
    )
    (consumer / "pyproject.toml").write_text(
        """[project]
name = "homelab-consumer"
version = "0.0.1"
requires-python = ">=3.14"
dependencies = ["homelab-target"]

[dependency-groups]
dev = ["homelab-core"]

[tool.uv.build-backend]
module-name = "homelab"
namespace = true

[tool.uv.sources]
homelab-core = { workspace = true }
homelab-target = { workspace = true }
""",
        encoding="utf-8",
    )
    return repo_root


def test_workspace_ownership_resolves_homelab_subpackages(repo_root: Path) -> None:
    units = load_workspace_units(repo_root)
    assert {unit.distribution for unit in units} == {
        "homelab-agent-egress",
        "homelab-agent-jmap",
        "homelab-boot-helper",
        "homelab-core",
        "homelab-data-plane",
        "homelab-edge",
        "homelab-laptop",
        "homelab-materia",
        "homelab-platform",
        "homelab-recovery",
        "homelab-secrets",
        "homelab-server",
        "homelab-tang",
        "homelab-tofu",
        "homelab-tooling",
        "homelab-dotfiles",
        "homelab-sdlc",
    }
    owners = build_ownership_map(units)
    assert owners["homelab.agent_egress"] == "homelab-agent-egress"
    assert owners["homelab.agent_jmap"] == "homelab-agent-jmap"
    assert owners["homelab.boot_helper"] == "homelab-boot-helper"
    assert owners["homelab.core"] == "homelab-core"
    assert owners["homelab.data_plane"] == "homelab-data-plane"
    assert owners["homelab.recovery"] == "homelab-recovery"
    assert owners["homelab.testing"] == "homelab-core"
    assert owners["homelab.sdlc"] == "homelab-sdlc"
    assert owners["homelab.edge"] == "homelab-edge"
    assert owners["homelab.laptop"] == "homelab-laptop"
    assert owners["homelab.materia"] == "homelab-materia"
    assert owners["homelab.platform"] == "homelab-platform"
    assert owners["homelab.secrets"] == "homelab-secrets"
    assert owners["homelab.server"] == "homelab-server"
    assert owners["homelab.tang"] == "homelab-tang"
    assert owners["homelab.tofu"] == "homelab-tofu"
    assert owners["homelab.tooling"] == "homelab-tooling"
    assert owners["homelab.dotfiles"] == "homelab-dotfiles"


def test_real_workspace_has_no_workspace_dependency_violations(repo_root: Path) -> None:
    violations = workspace_dependency_violations(repo_root)
    assert not violations, "\n".join(violations)


def test_real_mise_tasks_graph_has_required_workspace_edges(repo_root: Path) -> None:
    edges = required_workspace_edges(repo_root)
    assert edges
    projects = load_mise_graph_projects(repo_root)
    missing = missing_mise_graph_edges(projects, edges)
    assert not missing, "\n".join(missing)


def test_mise_graph_negative_fixture_detects_missing_edge() -> None:
    projects: list[dict[str, Any]] = [
        {
            "id": "uv:homelab-platform",
            "root": "units/platform",
            "dependencies": ["uv:homelab-core"],
        },
        {"id": "uv:homelab-core", "root": "units/homelab", "dependencies": []},
    ]
    edge = WorkspaceEdge("units/platform", "units/homelab", "homelab-core")
    assert missing_mise_graph_edges(projects, [edge]) == []

    mutated = [
        {**projects[0], "dependencies": []},
        projects[1],
    ]
    missing = missing_mise_graph_edges(mutated, [edge])
    assert len(missing) == 1
    assert "uv:homelab-core" in missing[0]
    assert "units/platform" in missing[0]


def test_workspace_dependency_guard_accepts_compliant_fixture(tmp_path: Path) -> None:
    repo_root = _write_fixture_repo(tmp_path)
    assert workspace_dependency_violations(repo_root) == []


def test_workspace_dependency_guard_supports_grouped_units(tmp_path: Path) -> None:
    repo_root = _write_fixture_repo(tmp_path)
    (repo_root / "pyproject.toml").write_text(
        """[project]
name = "fixture-workspace"
version = "0.0.0"
requires-python = ">=3.14"

[tool.uv.workspace]
members = ["units/*", "units/*/*"]
exclude = ["units/group"]
""",
        encoding="utf-8",
    )
    group = repo_root / "units" / "group"
    group.mkdir()
    shutil.move(repo_root / "units" / "target", group / "target")
    shutil.move(repo_root / "units" / "consumer", group / "consumer")
    roots = [path.relative_to(repo_root).as_posix() for path in workspace_member_roots(repo_root)]
    assert roots == ["units/core", "units/group/consumer", "units/group/target"]
    assert workspace_dependency_violations(repo_root) == []
    edges = required_workspace_edges(repo_root)
    assert WorkspaceEdge("units/group/consumer", "units/group/target", "homelab-target") in edges
    assert WorkspaceEdge("units/group/consumer", "units/core", "homelab-core") in edges


def test_mise_graph_negative_fixture_detects_missing_nested_edge() -> None:
    projects: list[dict[str, Any]] = [
        {
            "id": "uv:homelab-agent-egress",
            "root": "units/agents/agent-egress",
            "dependencies": [],
        },
        {"id": "uv:homelab-core", "root": "units/homelab", "dependencies": []},
    ]
    edge = WorkspaceEdge("units/agents/agent-egress", "units/homelab", "homelab-core")
    missing = missing_mise_graph_edges(projects, [edge])
    assert len(missing) == 1
    assert "units/agents/agent-egress" in missing[0]
    assert "uv:homelab-core" in missing[0]


def test_workspace_dependency_guard_rejects_missing_uv_dependency_declaration(
    tmp_path: Path,
) -> None:
    repo_root = _write_fixture_repo(tmp_path)
    consumer_pyproject = repo_root / "units" / "consumer" / "pyproject.toml"
    text = consumer_pyproject.read_text(encoding="utf-8")
    consumer_pyproject.write_text(
        text.replace('dependencies = ["homelab-target"]', "dependencies = []"),
        encoding="utf-8",
    )
    violations = workspace_dependency_violations(repo_root)
    assert len(violations) == 1
    assert "homelab-target" in violations[0]
    assert "does not declare" in violations[0]


def test_workspace_dependency_guard_rejects_missing_uv_source_entry(tmp_path: Path) -> None:
    repo_root = _write_fixture_repo(tmp_path)
    consumer_pyproject = repo_root / "units" / "consumer" / "pyproject.toml"
    text = consumer_pyproject.read_text(encoding="utf-8")
    consumer_pyproject.write_text(
        text.replace("homelab-target = { workspace = true }\n", ""),
        encoding="utf-8",
    )
    violations = workspace_dependency_violations(repo_root)
    assert len(violations) == 1
    assert "homelab-target" in violations[0]
    assert "[tool.uv.sources]" in violations[0]
    assert "does not declare" not in violations[0]


def test_workspace_dependency_guard_accepts_in_repo_path_and_rejects_escape(
    tmp_path: Path,
) -> None:
    repo_root = _write_fixture_repo(tmp_path)
    consumer_pyproject = repo_root / "units" / "consumer" / "pyproject.toml"
    text = consumer_pyproject.read_text(encoding="utf-8")
    consumer_pyproject.write_text(
        text.replace(
            "homelab-target = { workspace = true }",
            'homelab-target = { path = "../target" }',
        ),
        encoding="utf-8",
    )
    assert workspace_dependency_violations(repo_root) == []

    consumer_pyproject.write_text(
        text.replace(
            "homelab-target = { workspace = true }",
            'homelab-target = { path = "../../../outside" }',
        ),
        encoding="utf-8",
    )
    violations = workspace_dependency_violations(repo_root)
    assert len(violations) == 1
    assert "escapes the repository" in violations[0]


def test_workspace_dependency_guard_rejects_missing_homelab_core_dev_dependency(
    tmp_path: Path,
) -> None:
    repo_root = _write_fixture_repo(tmp_path)
    consumer_pyproject = repo_root / "units" / "consumer" / "pyproject.toml"
    text = consumer_pyproject.read_text(encoding="utf-8")
    consumer_pyproject.write_text(
        text.replace('[dependency-groups]\ndev = ["homelab-core"]\n\n', ""),
        encoding="utf-8",
    )
    violations = workspace_dependency_violations(repo_root)
    assert len(violations) == 1
    assert "homelab-core" in violations[0]
    assert "dev/test dependency group" in violations[0]
