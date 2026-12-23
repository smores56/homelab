"""Effective mise task source guard for every ``//units/<path>:test`` task.

The guard queries the real mise binary for discovered tasks, effective sources,
and the workspace task graph instead of mirroring the task defaults. It checks
canonical local sources and expanded ``^glob`` upstream sources, validates
explicit tree-wide extra sources against tracked files, and rejects untouched
unit docs unless the owning unit opts in. The guard is static: dynamically
constructed undeclared reads into another unit remain a migration-review
residual.
"""

from __future__ import annotations

import glob
import json
import os
import posixpath
import re
import shutil
import subprocess
import tomllib
from collections.abc import Sequence
from pathlib import Path, PurePosixPath
from typing import Any

import pytest

CANONICAL_LOCAL_BASE_SOURCES = (
    "src/**",
    "tests/**",
    "state/**",
    "image/**",
    "unit.toml",
    "pyproject.toml",
)
# Root task defaults cover depth-one units; nested units declare explicit
# depth-correct sources built from the canonical base plus the root repo files.
CANONICAL_LOCAL_SOURCES = (
    *CANONICAL_LOCAL_BASE_SOURCES,
    "../../uv.lock",
    "../../pyproject.toml",
)
CANONICAL_UPSTREAM_PATTERNS = (
    "src/**",
    "tests/fixtures/**",
    "state/**",
    "image/**",
    "unit.toml",
    "pyproject.toml",
)
CANONICAL_UPSTREAM_SOURCES = tuple(f"^{pattern}" for pattern in CANONICAL_UPSTREAM_PATTERNS)
DOC_SOURCE_NAMES = frozenset({"README.md", "runbook.md"})
CANONICAL_SLOT_DIRS = frozenset({"src", "tests", "state", "image", "shims"})
UNIT_TEST_TASK = re.compile(r"^//(?P<unit>units/[^:]+):test$")


def canonical_local_sources(unit: str) -> tuple[str, ...]:
    """Return the canonical local sources for a unit's repo-relative path."""
    root_prefix = "../" * len(PurePosixPath(unit).parts)
    return (
        *CANONICAL_LOCAL_BASE_SOURCES,
        f"{root_prefix}uv.lock",
        f"{root_prefix}pyproject.toml",
    )


def missing_required_sources(sources: Sequence[str], required: Sequence[str]) -> list[str]:
    present = set(sources)
    return [source for source in required if source not in present]


def effective_source_violations(
    effective_sources: Sequence[str], expected_upstream_sources: Sequence[str], unit: str
) -> list[str]:
    violations = [
        f"missing canonical local source: {source}"
        for source in missing_required_sources(effective_sources, canonical_local_sources(unit))
    ]
    violations.extend(
        f"missing upstream expanded source: {source}"
        for source in missing_required_sources(effective_sources, expected_upstream_sources)
    )
    return violations


def is_doc_source(source: str) -> bool:
    candidate = source.removeprefix("^")
    return PurePosixPath(candidate).name in DOC_SOURCE_NAMES


def root_default_source_violations(sources: Sequence[str]) -> list[str]:
    violations = [
        f"root defaults missing canonical local source: {source}"
        for source in missing_required_sources(sources, CANONICAL_LOCAL_SOURCES)
    ]
    violations.extend(
        f"root defaults missing canonical upstream glob: {source}"
        for source in missing_required_sources(sources, CANONICAL_UPSTREAM_SOURCES)
    )
    violations.extend(
        f"root defaults must not include unit doc source: {source}"
        for source in sources
        if is_doc_source(source)
    )
    return violations


def unexpected_doc_sources(
    effective_sources: Sequence[str], declared_unit_sources: Sequence[str]
) -> list[str]:
    declared = set(declared_unit_sources)
    return [
        source for source in effective_sources if is_doc_source(source) and source not in declared
    ]


def declared_test_sources(repo_root: Path, unit: str) -> list[str]:
    config_path = repo_root / unit / "mise.toml"
    if not config_path.is_file():
        return []
    config = tomllib.loads(config_path.read_text(encoding="utf-8"))
    tasks = config.get("tasks", {})
    if not isinstance(tasks, dict):
        raise ValueError(f"{config_path}: [tasks] must be a table")
    test_task = tasks.get("test", {})
    if not isinstance(test_task, dict):
        raise ValueError(f"{config_path}: [tasks.test] must be a table")
    sources = test_task.get("sources", [])
    if not isinstance(sources, list) or not all(isinstance(source, str) for source in sources):
        raise ValueError(f"{config_path}: tasks.test.sources must be a list of strings")
    return list(sources)


def expected_upstream_sources_for_unit(unit: str, graph: dict[str, Any]) -> list[str]:
    projects = graph.get("projects", [])
    if not isinstance(projects, list):
        raise ValueError("mise task graph projects must be a list")
    unit_root = unit
    projects_by_id: dict[str, dict[str, Any]] = {}
    unit_projects: list[dict[str, Any]] = []
    for project in projects:
        if not isinstance(project, dict):
            raise ValueError("mise task graph project must be an object")
        project_id = project.get("id")
        root = project.get("root")
        if not isinstance(project_id, str) or not isinstance(root, str):
            raise ValueError("mise task graph project needs string id and root")
        projects_by_id[project_id] = project
        if posixpath.normpath(root) == unit_root:
            unit_projects.append(project)
    if not unit_projects:
        raise ValueError(f"no mise task graph project rooted at {unit_root}")

    expected: list[str] = []
    seen_dependencies: set[str] = set()
    pending: list[str] = []
    for project in unit_projects:
        dependencies = project.get("dependencies", [])
        if not isinstance(dependencies, list) or not all(
            isinstance(dependency, str) for dependency in dependencies
        ):
            raise ValueError(f"mise task graph project for {unit_root} has invalid dependencies")
        pending.extend(dependencies)
    while pending:
        dependency_id = pending.pop(0)
        if dependency_id in seen_dependencies:
            continue
        seen_dependencies.add(dependency_id)
        dependency = projects_by_id.get(dependency_id)
        if dependency is None:
            raise ValueError(
                f"mise task graph project {unit_root} depends on unknown {dependency_id}"
            )
        dependency_root = dependency.get("root")
        if not isinstance(dependency_root, str):
            raise ValueError(f"mise task graph project {dependency_id} has no root")
        relative_root = posixpath.relpath(posixpath.normpath(dependency_root), unit_root)
        for pattern in CANONICAL_UPSTREAM_PATTERNS:
            expanded = f"{relative_root}/{pattern}"
            if expanded not in expected:
                expected.append(expanded)
        nested = dependency.get("dependencies", [])
        if not isinstance(nested, list) or not all(isinstance(item, str) for item in nested):
            raise ValueError(f"mise task graph project {dependency_id} has invalid dependencies")
        pending.extend(item for item in nested if item not in seen_dependencies)
    return expected


def extra_sources(
    effective_sources: Sequence[str], expected_upstream_sources: Sequence[str], unit: str
) -> list[str]:
    canonical = set(canonical_local_sources(unit))
    upstream = set(expected_upstream_sources)
    return [
        source
        for source in effective_sources
        if source not in canonical and source not in upstream and source != "!@gitignore"
    ]


def normalize_task_source(task_dir: str, source: str) -> str:
    return posixpath.normpath(posixpath.join(task_dir, source))


def _has_tracked_match(
    normalized_source: str, repo_root: Path, tracked_files: frozenset[str]
) -> bool:
    if (
        normalized_source.startswith("/")
        or normalized_source == ".."
        or normalized_source.startswith("../")
    ):
        return False
    root = repo_root.resolve()
    matches = glob.glob(str(root / normalized_source), recursive=True)
    for match in matches:
        try:
            relative = Path(match).relative_to(root).as_posix()
        except ValueError:
            continue
        if relative in tracked_files:
            return True
    if not any(character in normalized_source for character in "*?["):
        prefix = normalized_source.rstrip("/") + "/"
        if any(path.startswith(prefix) for path in tracked_files):
            return True
        return False
    parts = PurePosixPath(normalized_source).parts
    if (
        len(parts) not in {4, 5}
        or parts[0] != "units"
        or parts[-2] not in CANONICAL_SLOT_DIRS
        or parts[-1] != "**"
    ):
        return False
    return all(
        bool(part) and all(character in "*?[]" for character in part) for part in parts[1:-2]
    )


def extra_source_violations(
    task_dir: str,
    sources: Sequence[str],
    repo_root: Path,
    tracked_files: frozenset[str],
) -> list[str]:
    violations: list[str] = []
    for source in sources:
        normalized = normalize_task_source(task_dir, source)
        if not _has_tracked_match(normalized, repo_root, tracked_files):
            violations.append(f"extra source matches no tracked file: {source} -> {normalized}")
    return violations


def effective_task_sources(info: dict[str, Any]) -> list[str]:
    sources = info.get("sources")
    if not isinstance(sources, list) or not all(isinstance(source, str) for source in sources):
        raise ValueError(f"task info sources must be a list of strings: {sources!r}")
    return list(sources)


def _mise_binary() -> str:
    configured = os.environ.get("MISE_BIN")
    if configured:
        return configured
    discovered = shutil.which("mise")
    assert discovered is not None, "mise binary not found on PATH; install mise or set MISE_BIN"
    return discovered


def _run_mise_json(mise_bin: str, repo_root: Path, args: Sequence[str]) -> Any:
    command = [mise_bin, *args]
    completed = subprocess.run(
        command,
        cwd=repo_root,
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, (
        f"{' '.join(command)} failed with exit {completed.returncode}:\n"
        f"{completed.stdout}{completed.stderr}"
    )
    return json.loads(completed.stdout)


@pytest.fixture(scope="session")
def repo_root() -> Path:
    """Session-cached workspace root so mise and git queries run once per run."""
    here = Path(__file__).resolve()
    for parent in (here, *here.parents):
        manifest = parent / "pyproject.toml"
        if manifest.is_file() and "[tool.uv.workspace]" in manifest.read_text(encoding="utf-8"):
            return parent
    raise RuntimeError("could not locate the homelab uv workspace root")


@pytest.fixture(scope="session")
def mise_bin() -> str:
    return _mise_binary()


@pytest.fixture(scope="session")
def unit_test_tasks(mise_bin: str, repo_root: Path) -> dict[str, str]:
    # Bare `mise tasks ls --json` omits monorepo config-root tasks; --all includes them.
    payload = _run_mise_json(mise_bin, repo_root, ["tasks", "ls", "--all", "--json"])
    assert isinstance(payload, list)
    tasks: dict[str, str] = {}
    for entry in payload:
        if not isinstance(entry, dict):
            continue
        name = entry.get("name")
        if not isinstance(name, str):
            continue
        match = UNIT_TEST_TASK.fullmatch(name)
        if match is not None:
            tasks[match.group("unit")] = name
    return dict(sorted(tasks.items()))


@pytest.fixture(scope="session")
def task_infos(
    mise_bin: str, repo_root: Path, unit_test_tasks: dict[str, str]
) -> dict[str, dict[str, Any]]:
    infos: dict[str, dict[str, Any]] = {}
    for unit, task in unit_test_tasks.items():
        payload = _run_mise_json(mise_bin, repo_root, ["tasks", "info", "--json", task])
        assert isinstance(payload, dict), f"unexpected info payload for {task}"
        infos[unit] = payload
    return infos


@pytest.fixture(scope="session")
def task_graph(mise_bin: str, repo_root: Path) -> dict[str, Any]:
    payload = _run_mise_json(mise_bin, repo_root, ["tasks", "graph", "--json"])
    assert isinstance(payload, dict)
    return payload


@pytest.fixture(scope="session")
def tracked_files(repo_root: Path) -> frozenset[str]:
    completed = subprocess.run(
        ["git", "-C", str(repo_root), "ls-files", "-z"],
        check=False,
        capture_output=True,
    )
    assert completed.returncode == 0, completed.stderr.decode(errors="replace")
    entries = completed.stdout.decode("utf-8").split("\0")
    return frozenset(entry for entry in entries if entry)


@pytest.fixture(scope="session")
def root_default_sources(repo_root: Path) -> list[str]:
    root_config = tomllib.loads((repo_root / "mise.toml").read_text(encoding="utf-8"))
    monorepo = root_config.get("monorepo", {})
    assert isinstance(monorepo, dict)
    task_defaults = monorepo.get("task_defaults", {})
    assert isinstance(task_defaults, dict)
    test_defaults = task_defaults.get("test", {})
    assert isinstance(test_defaults, dict)
    sources = test_defaults.get("sources", [])
    assert isinstance(sources, list) and all(isinstance(source, str) for source in sources)
    return list(sources)


def test_discovers_unit_test_tasks(unit_test_tasks: dict[str, str], repo_root: Path) -> None:
    assert unit_test_tasks, "expected at least one //units/<unit>:test task"
    assert "units/homelab" in unit_test_tasks
    assert "units/python-base" not in unit_test_tasks
    unit_paths_with_tests = {
        path.parent.relative_to(repo_root).as_posix()
        for pattern in ("units/*/tests", "units/*/*/tests")
        for path in repo_root.glob(pattern)
        if path.is_dir()
    }
    assert set(unit_test_tasks) == unit_paths_with_tests


def test_root_defaults_keep_canonical_sources_without_unit_docs(
    root_default_sources: list[str],
) -> None:
    assert root_default_source_violations(root_default_sources) == []


def test_root_defaults_negative_fixture_missing_upstream_glob_fails() -> None:
    sources = [
        source
        for source in (*CANONICAL_LOCAL_SOURCES, *CANONICAL_UPSTREAM_SOURCES)
        if source != "^tests/fixtures/**"
    ]
    violations = root_default_source_violations(sources)
    assert any("^tests/fixtures/**" in violation for violation in violations)


def test_root_defaults_negative_fixture_missing_canonical_local_fails() -> None:
    sources = [
        source
        for source in (*CANONICAL_LOCAL_SOURCES, *CANONICAL_UPSTREAM_SOURCES)
        if source != "../../uv.lock"
    ]
    violations = root_default_source_violations(sources)
    assert any("../../uv.lock" in violation for violation in violations)


def test_root_defaults_negative_fixture_doc_leak_fails() -> None:
    sources = [*CANONICAL_LOCAL_SOURCES, *CANONICAL_UPSTREAM_SOURCES, "README.md"]
    violations = root_default_source_violations(sources)
    assert any("unit doc source: README.md" in violation for violation in violations)


def test_effective_sources_keep_canonical_entries_and_tracked_extras(
    unit_test_tasks: dict[str, str],
    task_infos: dict[str, dict[str, Any]],
    task_graph: dict[str, Any],
    repo_root: Path,
    tracked_files: frozenset[str],
) -> None:
    violations: list[str] = []
    for unit in unit_test_tasks:
        info = task_infos[unit]
        effective = effective_task_sources(info)
        expected_upstream = expected_upstream_sources_for_unit(unit, task_graph)
        task_dir = info.get("dir")
        if not isinstance(task_dir, str):
            violations.append(f"{unit}: task info dir must be a string")
            continue
        task_dir_path = Path(task_dir).resolve()
        expected_task_dir = (repo_root / unit).resolve()
        if task_dir_path != expected_task_dir:
            violations.append(f"{unit}: task dir {task_dir_path} != {expected_task_dir}")
            continue
        task_dir_relative = task_dir_path.relative_to(repo_root.resolve()).as_posix()
        violations.extend(
            f"{unit}: {violation}"
            for violation in effective_source_violations(effective, expected_upstream, unit)
        )
        if "!@gitignore" not in effective:
            violations.append(f"{unit}: missing !@gitignore source exclusion")
        violations.extend(
            f"{unit}: {violation}"
            for violation in extra_source_violations(
                task_dir_relative,
                extra_sources(effective, expected_upstream, unit),
                repo_root,
                tracked_files,
            )
        )
        declared = declared_test_sources(repo_root, unit)
        violations.extend(
            f"{unit}: unexpected unit doc source without unit opt-in: {source}"
            for source in unexpected_doc_sources(effective, declared)
        )
    assert violations == [], "\n".join(violations)


def test_mise_glob_expansion_tracks_graph_upstream_projects(
    task_infos: dict[str, dict[str, Any]],
    task_graph: dict[str, Any],
) -> None:
    homelab = "units/homelab"
    for unit in ("units/platform", "units/tooling"):
        relative_homelab = posixpath.relpath(homelab, unit)
        expected_homelab = {
            f"{relative_homelab}/{pattern}" for pattern in CANONICAL_UPSTREAM_PATTERNS
        }
        expected = expected_upstream_sources_for_unit(unit, task_graph)
        assert expected_homelab <= set(expected), f"{unit} graph is missing homelab upstream"
        effective = effective_task_sources(task_infos[unit])
        assert expected_homelab <= set(effective), (
            f"{unit} effective sources did not expand ^glob upstream patterns"
        )
    assert expected_upstream_sources_for_unit(homelab, task_graph) == []
    homelab_effective = effective_task_sources(task_infos[homelab])
    assert not any(source.startswith("../homelab/") for source in homelab_effective)


def test_canonical_local_sources_are_depth_aware() -> None:
    assert canonical_local_sources("units/homelab") == CANONICAL_LOCAL_SOURCES
    nested = canonical_local_sources("units/hosts/server")
    assert nested[-2:] == ("../../../uv.lock", "../../../pyproject.toml")
    assert effective_source_violations(nested, [], "units/hosts/server") == []
    wrong_depth = effective_source_violations(
        canonical_local_sources("units/homelab"), [], "units/hosts/server"
    )
    assert any("../../../uv.lock" in violation for violation in wrong_depth)
    missing = [source for source in nested if source != "unit.toml"]
    missing_violations = effective_source_violations(missing, [], "units/hosts/server")
    assert any("missing canonical local source: unit.toml" in item for item in missing_violations)


def test_effective_sources_negative_fixture_missing_canonical_local_fails() -> None:
    effective = [source for source in CANONICAL_LOCAL_SOURCES if source != "unit.toml"]
    violations = effective_source_violations(effective, [], "units/homelab")
    assert any("missing canonical local source: unit.toml" in violation for violation in violations)


def test_effective_sources_negative_fixture_missing_upstream_expansion_fails() -> None:
    upstream = [f"../homelab/{pattern}" for pattern in CANONICAL_UPSTREAM_PATTERNS]
    effective = [
        *CANONICAL_LOCAL_SOURCES,
        *(source for source in upstream if source != "../homelab/src/**"),
    ]
    violations = effective_source_violations(effective, upstream, "units/homelab")
    assert any(
        "missing upstream expanded source: ../homelab/src/**" in violation
        for violation in violations
    )


def test_expected_upstream_sources_follow_task_graph_dependencies() -> None:
    graph = {
        "projects": [
            {"id": "uv:core", "root": "units/core", "dependencies": []},
            {"id": "uv:app", "root": "units/app", "dependencies": ["uv:core"]},
            {"id": "uv:nested", "root": "units/agents/nested", "dependencies": ["uv:core"]},
        ]
    }
    assert expected_upstream_sources_for_unit("units/core", graph) == []
    assert expected_upstream_sources_for_unit("units/app", graph) == [
        f"../core/{pattern}" for pattern in CANONICAL_UPSTREAM_PATTERNS
    ]
    assert expected_upstream_sources_for_unit("units/agents/nested", graph) == [
        f"../../core/{pattern}" for pattern in CANONICAL_UPSTREAM_PATTERNS
    ]


def test_extra_source_validation_rejects_missing_path(
    repo_root: Path, tracked_files: frozenset[str]
) -> None:
    violations = extra_source_violations(
        "units/homelab",
        ["../missing-unit/unit.toml"],
        repo_root,
        tracked_files,
    )
    assert violations == [
        "extra source matches no tracked file: ../missing-unit/unit.toml -> "
        "units/missing-unit/unit.toml"
    ]


def test_extra_source_validation_accepts_tracked_literal_and_glob(
    repo_root: Path, tracked_files: frozenset[str]
) -> None:
    violations = extra_source_violations(
        "units/homelab",
        ["../../mise.toml", "../*/unit.toml", "../*/src/**"],
        repo_root,
        tracked_files,
    )
    assert violations == []
    nested = extra_source_violations(
        "units/agents/agent-runtime",
        ["../../../mise.toml"],
        repo_root,
        tracked_files,
    )
    assert nested == []
    future_slot = extra_source_violations(
        "units/homelab",
        ["../*/*/shims/**"],
        repo_root,
        tracked_files,
    )
    assert future_slot == []


@pytest.mark.parametrize(
    ("source", "normalized"),
    [
        ("../gohst/*/state/**", "units/gohst/*/state/**"),
        ("../*/gohst/state/**", "units/*/gohst/state/**"),
    ],
)
def test_extra_source_validation_rejects_nonexistent_wildcard_typo(
    repo_root: Path,
    tracked_files: frozenset[str],
    source: str,
    normalized: str,
) -> None:
    assert extra_source_violations("units/homelab", [source], repo_root, tracked_files) == [
        f"extra source matches no tracked file: {source} -> {normalized}"
    ]


def test_doc_source_policy_rejects_leaked_unit_docs_without_opt_in() -> None:
    effective = [*CANONICAL_LOCAL_SOURCES, "README.md", "runbook.md"]
    assert unexpected_doc_sources(effective, []) == ["README.md", "runbook.md"]


def test_doc_source_policy_allows_explicit_unit_opt_in() -> None:
    effective = [*CANONICAL_LOCAL_SOURCES, "README.md"]
    assert unexpected_doc_sources(effective, ["README.md"]) == []
