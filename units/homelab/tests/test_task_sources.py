"""Effective mise task source guard for every ``//units/<path>:test`` task.

The guard queries the real mise binary for discovered tasks, effective sources,
and the workspace task graph instead of mirroring the task defaults. The root
test defaults own every canonical local, root workspace, shared-config, and
expanded ``^glob`` upstream source, plus the final ``!@gitignore`` exclusion.
``units/tasks.toml`` owns the single empty ``[test]`` task definition, included
for every unit config root by ``units/mise.toml``. Unit ``mise.toml`` files are
empty config-root markers or may only override the root ``extras`` input group
with concrete non-root-owned paths/globs. Effective sources must exactly equal
that expected set, extras must match tracked files, and unit docs require
explicit opt-in. The guard is static: dynamically constructed undeclared reads
into another unit remain a migration-review residual.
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

CANONICAL_LOCAL_SOURCES = (
    "src/**",
    "tests/**",
    "state/**",
    "image/**",
    "unit.toml",
    "pyproject.toml",
    "mise.toml",
)
ROOT_WORKSPACE_INPUT_GROUP = "workspace"
ROOT_WORKSPACE_GROUP_SOURCES = ("pyproject.toml", "uv.lock")
ROOT_TEST_CONFIG_INPUT_GROUP = "test_config"
ROOT_TEST_CONFIG_GROUP_SOURCES = ("mise.toml", "units/mise.toml", "units/tasks.toml")
ROOT_EXTRAS_INPUT_GROUP = "extras"
ROOT_INPUT_GROUPS = {
    ROOT_WORKSPACE_INPUT_GROUP: list(ROOT_WORKSPACE_GROUP_SOURCES),
    ROOT_TEST_CONFIG_INPUT_GROUP: list(ROOT_TEST_CONFIG_GROUP_SOURCES),
    ROOT_EXTRAS_INPUT_GROUP: [],
}
CANONICAL_UPSTREAM_PATTERNS = (
    "src/**",
    "tests/fixtures/**",
    "state/**",
    "image/**",
    "unit.toml",
    "pyproject.toml",
)
CANONICAL_UPSTREAM_SOURCES = tuple(f"^{pattern}" for pattern in CANONICAL_UPSTREAM_PATTERNS)
GITIGNORE_SOURCE = "!@gitignore"
CANONICAL_ROOT_DEFAULT_SOURCES = (
    *CANONICAL_LOCAL_SOURCES,
    f"@group:{ROOT_WORKSPACE_INPUT_GROUP}",
    f"@group:{ROOT_TEST_CONFIG_INPUT_GROUP}",
    *CANONICAL_UPSTREAM_SOURCES,
    f"@group:{ROOT_EXTRAS_INPUT_GROUP}",
    GITIGNORE_SOURCE,
)
SHARED_TASK_FILE = "units/tasks.toml"
ANCESTOR_CONFIG_FILE = "units/mise.toml"
EXPECTED_ANCESTOR_INCLUDES = ["tasks.toml"]
DOC_SOURCE_NAMES = frozenset({"README.md", "runbook.md"})
CANONICAL_SLOT_DIRS = frozenset({"src", "tests", "state", "image", "shims"})
UNIT_TEST_TASK = re.compile(r"^//(?P<unit>units/[^:]+):test$")
EXPECTED_TEST_DESCRIPTION = "Run this unit's pytest suite"


def normalize_task_source(task_dir: str, source: str) -> str:
    return posixpath.normpath(posixpath.join(task_dir, source))


def normalize_source_path(source: str, task_dir: str, repo_root: Path) -> str:
    if posixpath.isabs(source):
        normalized = posixpath.normpath(source)
        root = repo_root.resolve().as_posix()
        if normalized == root:
            return "."
        if normalized.startswith(f"{root}/"):
            return normalized[len(root) + 1 :]
        return posixpath.relpath(normalized, root)
    return normalize_task_source(task_dir, source)


def is_doc_source(source: str) -> bool:
    candidate = source.removeprefix("^")
    return PurePosixPath(candidate).name in DOC_SOURCE_NAMES


def root_default_source_violations(sources: Sequence[str]) -> list[str]:
    violations: list[str] = []
    for source in CANONICAL_LOCAL_SOURCES:
        if source not in sources:
            violations.append(f"root defaults missing canonical local source: {source}")
    for group in (
        ROOT_WORKSPACE_INPUT_GROUP,
        ROOT_TEST_CONFIG_INPUT_GROUP,
        ROOT_EXTRAS_INPUT_GROUP,
    ):
        group_ref = f"@group:{group}"
        if group_ref not in sources:
            violations.append(f"root defaults missing {group} input group: {group_ref}")
    for source in CANONICAL_UPSTREAM_SOURCES:
        if source not in sources:
            violations.append(f"root defaults missing canonical upstream glob: {source}")
    if GITIGNORE_SOURCE not in sources:
        violations.append(f"root defaults missing canonical exclusion: {GITIGNORE_SOURCE}")

    seen: set[str] = set()
    allowed = set(CANONICAL_ROOT_DEFAULT_SOURCES)
    for source in sources:
        if source in seen:
            violations.append(f"root defaults duplicate source: {source}")
            continue
        seen.add(source)
        if source in allowed:
            continue
        if is_doc_source(source):
            violations.append(f"root defaults must not include unit doc source: {source}")
        else:
            violations.append(f"root defaults unexpected source: {source}")
    if not violations and list(sources) != list(CANONICAL_ROOT_DEFAULT_SOURCES):
        violations.append("root defaults sources must preserve canonical order")
    return violations


def root_input_group_violations(groups: Any) -> list[str]:
    if not isinstance(groups, dict):
        return ["root task_config.input_groups must be a table"]
    if groups != ROOT_INPUT_GROUPS:
        return [f"root task_config.input_groups must be exactly {ROOT_INPUT_GROUPS!r}"]
    return []


def root_task_config_violations(task_config: Any) -> list[str]:
    if not isinstance(task_config, dict):
        return ["root task_config must be a table"]
    violations: list[str] = []
    for field in sorted(set(task_config) - {"cascade", "input_groups"}):
        violations.append(f"root task_config must not set {field}")
    if task_config.get("cascade") is not True:
        violations.append("root task_config.cascade must be true")
    violations.extend(root_input_group_violations(task_config.get("input_groups")))
    return violations


def ancestor_task_config_violations(config: dict[str, Any]) -> list[str]:
    if set(config) != {"task_config"}:
        return [
            f"{ANCESTOR_CONFIG_FILE} must only define [task_config] (got {sorted(config)})",
        ]
    task_config = config.get("task_config")
    if not isinstance(task_config, dict):
        return [f"{ANCESTOR_CONFIG_FILE} task_config must be a table"]
    violations: list[str] = []
    for field in sorted(set(task_config) - {"cascade", "includes"}):
        violations.append(f"{ANCESTOR_CONFIG_FILE} task_config must not set {field}")
    if task_config.get("cascade") is not True:
        violations.append(f"{ANCESTOR_CONFIG_FILE} task_config.cascade must be true")
    if task_config.get("includes") != EXPECTED_ANCESTOR_INCLUDES:
        violations.append(
            f"{ANCESTOR_CONFIG_FILE} task_config.includes must be exactly "
            f"{EXPECTED_ANCESTOR_INCLUDES!r}"
        )
    return violations


def shared_task_config_violations(config: dict[str, Any]) -> list[str]:
    if set(config) != {"test"}:
        return [f"{SHARED_TASK_FILE} must define only [test] (got {sorted(config)})"]
    test = config.get("test")
    if not isinstance(test, dict) or test:
        return [f"{SHARED_TASK_FILE} [test] task must be empty"]
    return []


def unit_config_source_violations(unit: str, config: dict[str, Any]) -> tuple[list[str], list[str]]:
    violations: list[str] = []
    if not config:
        return violations, []

    if "tasks" in config:
        violations.append(
            "unit mise.toml must not define [tasks]; units/tasks.toml owns the test task"
        )
    for field in sorted(set(config) - {"task_config", "tasks"}):
        violations.append(f"unit mise.toml unexpected top-level field: {field}")
    if "task_config" not in config:
        return violations, []

    raw_task_config = config["task_config"]
    if not isinstance(raw_task_config, dict):
        violations.append("unit task_config must be a table")
        return violations, []
    for field in sorted(set(raw_task_config) - {"input_groups"}):
        violations.append(f"unit task_config must not set {field}")
    if "input_groups" not in raw_task_config:
        violations.append("unit task_config must define input_groups.extras")
        return violations, []

    raw_groups = raw_task_config["input_groups"]
    if not isinstance(raw_groups, dict):
        violations.append("unit task_config.input_groups must be a table")
        return violations, []
    for group in sorted(set(raw_groups) - {ROOT_EXTRAS_INPUT_GROUP}):
        violations.append(
            f"unit must not define task_config.input_groups.{group}; "
            f"only {ROOT_EXTRAS_INPUT_GROUP} is allowed"
        )
    if ROOT_EXTRAS_INPUT_GROUP not in raw_groups:
        violations.append(f"unit task_config.input_groups must define {ROOT_EXTRAS_INPUT_GROUP}")
        return violations, []

    raw_extras = raw_groups[ROOT_EXTRAS_INPUT_GROUP]
    if not isinstance(raw_extras, list) or not all(
        isinstance(source, str) for source in raw_extras
    ):
        violations.append("unit task_config.input_groups.extras must be a list of strings")
        return violations, []
    extras = list(raw_extras)
    if not extras:
        violations.append(
            "unit task_config.input_groups.extras must not be empty; use an empty mise.toml"
        )
        return violations, extras

    normalized_local = {normalize_task_source(unit, source) for source in CANONICAL_LOCAL_SOURCES}
    seen: set[str] = set()
    for extra in extras:
        if extra in seen:
            violations.append(f"duplicate unit extra source: {extra}")
        seen.add(extra)
        if not extra or extra.startswith("!"):
            violations.append(f"unit extra source must be a positive path or glob: {extra}")
            continue
        if extra.startswith("^"):
            violations.append(f"unit extra source must not be an upstream ^glob: {extra}")
            continue
        if extra.startswith("@group:"):
            violations.append(f"unit extra source must not reference a root input group: {extra}")
            continue
        if posixpath.isabs(extra):
            violations.append(f"unit extra source must be relative: {extra}")
            continue
        normalized = normalize_task_source(unit, extra)
        if normalized in normalized_local:
            violations.append(f"unit extra duplicates canonical local source: {extra}")
        if normalized in ROOT_WORKSPACE_GROUP_SOURCES:
            violations.append(f"unit extra duplicates root workspace source: {extra}")
        if normalized in ROOT_TEST_CONFIG_GROUP_SOURCES:
            violations.append(f"unit extra duplicates root shared config source: {extra}")
    return violations, extras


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


def effective_source_violations(
    unit: str,
    effective_sources: Sequence[str],
    expected_upstream_sources: Sequence[str],
    declared_extras: Sequence[str],
    repo_root: Path,
) -> list[str]:
    violations: list[str] = []
    if list(effective_sources).count(GITIGNORE_SOURCE) != 1:
        violations.append(f"expected exactly one final {GITIGNORE_SOURCE} source")
    elif effective_sources[-1] != GITIGNORE_SOURCE:
        violations.append(f"{GITIGNORE_SOURCE} must be the final source")
    normalized: list[str] = []
    for source in effective_sources:
        if source == GITIGNORE_SOURCE:
            continue
        if source.startswith("^"):
            violations.append(f"unexpanded upstream source: {source}")
            continue
        if source.startswith("!"):
            violations.append(f"unexpected exclusion source: {source}")
            continue
        normalized_source = normalize_source_path(source, unit, repo_root)
        if (
            normalized_source == ".."
            or normalized_source.startswith("../")
            or posixpath.isabs(normalized_source)
        ):
            violations.append(f"source escapes repository: {source} -> {normalized_source}")
            continue
        normalized.append(normalized_source)

    duplicates = sorted({source for source in normalized if normalized.count(source) > 1})
    violations.extend(f"duplicate effective source: {source}" for source in duplicates)

    actual = set(normalized)
    canonical_local = {normalize_task_source(unit, source) for source in CANONICAL_LOCAL_SOURCES}
    root_workspace = set(ROOT_WORKSPACE_GROUP_SOURCES)
    root_test_config = set(ROOT_TEST_CONFIG_GROUP_SOURCES)
    upstream = {normalize_task_source(unit, source) for source in expected_upstream_sources}
    extras = {normalize_task_source(unit, source) for source in declared_extras}
    expected = canonical_local | root_workspace | root_test_config | upstream | extras
    for source in sorted(canonical_local - actual):
        violations.append(f"missing canonical local source: {source}")
    for source in sorted(root_workspace - actual):
        violations.append(f"missing root workspace source: {source}")
    for source in sorted(root_test_config - actual):
        violations.append(f"missing root shared config source: {source}")
    for source in sorted(upstream - actual):
        violations.append(f"missing upstream expanded source: {source}")
    for source in sorted(extras - actual):
        violations.append(f"missing declared extra source: {source}")
    for source in sorted(actual - expected):
        violations.append(f"unexpected effective source: {source}")
    return violations


def doc_source_violations(
    unit: str,
    effective_sources: Sequence[str],
    declared_extras: Sequence[str],
    repo_root: Path,
) -> list[str]:
    declared = {
        normalize_task_source(unit, source)
        for source in declared_extras
        if source != GITIGNORE_SOURCE
    }
    violations: list[str] = []
    for source in effective_sources:
        if source == GITIGNORE_SOURCE or source.startswith(("^", "!")):
            continue
        normalized = normalize_source_path(source, unit, repo_root)
        if is_doc_source(normalized) and normalized not in declared:
            violations.append(f"unexpected unit doc source without unit opt-in: {normalized}")
    return violations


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
    """Session-cached workspace root so mise and git queries run once per test."""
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
def root_config(repo_root: Path) -> dict[str, Any]:
    return tomllib.loads((repo_root / "mise.toml").read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def root_default_sources(root_config: dict[str, Any]) -> list[str]:
    monorepo = root_config.get("monorepo", {})
    assert isinstance(monorepo, dict)
    task_defaults = monorepo.get("task_defaults", {})
    assert isinstance(task_defaults, dict)
    test_defaults = task_defaults.get("test", {})
    assert isinstance(test_defaults, dict)
    sources = test_defaults.get("sources", [])
    assert isinstance(sources, list) and all(isinstance(source, str) for source in sources)
    return list(sources)


@pytest.fixture(scope="session")
def ancestor_config(repo_root: Path) -> dict[str, Any]:
    return tomllib.loads((repo_root / ANCESTOR_CONFIG_FILE).read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def shared_task_config(repo_root: Path) -> dict[str, Any]:
    return tomllib.loads((repo_root / SHARED_TASK_FILE).read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def unit_configs(repo_root: Path, unit_test_tasks: dict[str, str]) -> dict[str, dict[str, Any]]:
    configs: dict[str, dict[str, Any]] = {}
    for unit in unit_test_tasks:
        path = repo_root / unit / "mise.toml"
        assert path.is_file(), f"{unit} test task has no unit mise.toml"
        configs[unit] = tomllib.loads(path.read_text(encoding="utf-8"))
    return configs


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


def test_unit_configs_cover_every_unit_mise_file(
    repo_root: Path, unit_test_tasks: dict[str, str]
) -> None:
    config_units = {
        path.parent.relative_to(repo_root).as_posix()
        for pattern in ("units/*/mise.toml", "units/*/*/mise.toml")
        for path in repo_root.glob(pattern)
    }
    assert config_units == set(unit_test_tasks)


def test_root_defaults_keep_canonical_sources_without_unit_docs(
    root_default_sources: list[str],
) -> None:
    assert root_default_source_violations(root_default_sources) == []


def test_root_defaults_declare_expected_description(root_config: dict[str, Any]) -> None:
    monorepo = root_config.get("monorepo", {})
    assert isinstance(monorepo, dict)
    task_defaults = monorepo.get("task_defaults", {})
    assert isinstance(task_defaults, dict)
    test_defaults = task_defaults.get("test", {})
    assert isinstance(test_defaults, dict)
    assert test_defaults.get("description") == EXPECTED_TEST_DESCRIPTION


def test_root_defaults_negative_fixture_missing_upstream_glob_fails() -> None:
    sources = [
        source for source in CANONICAL_ROOT_DEFAULT_SOURCES if source != "^tests/fixtures/**"
    ]
    violations = root_default_source_violations(sources)
    assert any("^tests/fixtures/**" in violation for violation in violations)


def test_root_defaults_negative_fixture_missing_canonical_local_fails() -> None:
    sources = [source for source in CANONICAL_ROOT_DEFAULT_SOURCES if source != "unit.toml"]
    violations = root_default_source_violations(sources)
    assert any("missing canonical local source: unit.toml" in violation for violation in violations)


def test_root_defaults_negative_fixture_missing_groups_fail() -> None:
    sources = [source for source in CANONICAL_ROOT_DEFAULT_SOURCES if source != "@group:workspace"]
    violations = root_default_source_violations(sources)
    assert any("workspace input group: @group:workspace" in violation for violation in violations)

    sources = [
        source for source in CANONICAL_ROOT_DEFAULT_SOURCES if source != "@group:test_config"
    ]
    violations = root_default_source_violations(sources)
    assert any(
        "test_config input group: @group:test_config" in violation for violation in violations
    )

    sources = [source for source in CANONICAL_ROOT_DEFAULT_SOURCES if source != "@group:extras"]
    violations = root_default_source_violations(sources)
    assert any("extras input group: @group:extras" in violation for violation in violations)


def test_root_defaults_negative_fixture_missing_gitignore_fails() -> None:
    sources = [source for source in CANONICAL_ROOT_DEFAULT_SOURCES if source != GITIGNORE_SOURCE]
    violations = root_default_source_violations(sources)
    assert f"root defaults missing canonical exclusion: {GITIGNORE_SOURCE}" in violations


def test_root_defaults_negative_fixture_doc_leak_fails() -> None:
    sources = [*CANONICAL_ROOT_DEFAULT_SOURCES, "README.md"]
    violations = root_default_source_violations(sources)
    assert any("unit doc source: README.md" in violation for violation in violations)


def test_root_defaults_negative_fixture_extra_source_fails() -> None:
    sources = [*CANONICAL_ROOT_DEFAULT_SOURCES, "src/extra/**"]
    violations = root_default_source_violations(sources)
    assert any("unexpected source: src/extra/**" in violation for violation in violations)


def test_root_defaults_negative_fixture_duplicate_or_reordered_source_fails() -> None:
    duplicate = [*CANONICAL_ROOT_DEFAULT_SOURCES, "unit.toml"]
    assert "root defaults duplicate source: unit.toml" in root_default_source_violations(duplicate)

    reordered = list(reversed(CANONICAL_ROOT_DEFAULT_SOURCES))
    assert root_default_source_violations(reordered) == [
        "root defaults sources must preserve canonical order"
    ]


def test_root_task_config_declares_only_workspace_and_shared_groups(
    root_config: dict[str, Any],
) -> None:
    assert root_task_config_violations(root_config.get("task_config")) == []


def test_root_task_config_negative_fixtures_fail() -> None:
    assert root_task_config_violations(None) == ["root task_config must be a table"]
    assert any(
        "cascade must be true" in violation
        for violation in root_task_config_violations({"input_groups": ROOT_INPUT_GROUPS})
    )
    assert any(
        "must not set global_inputs" in violation
        for violation in root_task_config_violations(
            {
                "cascade": True,
                "global_inputs": [GITIGNORE_SOURCE],
                "input_groups": ROOT_INPUT_GROUPS,
            }
        )
    )
    assert root_input_group_violations({}) == [
        f"root task_config.input_groups must be exactly {ROOT_INPUT_GROUPS!r}"
    ]
    assert root_input_group_violations(
        {
            **ROOT_INPUT_GROUPS,
            "extra": ["README.md"],
        }
    )
    assert root_input_group_violations(
        {
            **ROOT_INPUT_GROUPS,
            ROOT_EXTRAS_INPUT_GROUP: ["README.md"],
        }
    )


def test_ancestor_task_config_includes_shared_test_task(
    ancestor_config: dict[str, Any],
) -> None:
    assert ancestor_task_config_violations(ancestor_config) == []


def test_ancestor_task_config_negative_fixtures_fail() -> None:
    assert any(
        "must only define [task_config]" in violation
        for violation in ancestor_task_config_violations(
            {"task_config": {"cascade": True, "includes": EXPECTED_ANCESTOR_INCLUDES}, "tasks": {}}
        )
    )
    assert any(
        "task_config.cascade must be true" in violation
        for violation in ancestor_task_config_violations(
            {"task_config": {"cascade": False, "includes": EXPECTED_ANCESTOR_INCLUDES}}
        )
    )
    assert any(
        "task_config must not set global_inputs" in violation
        for violation in ancestor_task_config_violations(
            {
                "task_config": {
                    "cascade": True,
                    "includes": EXPECTED_ANCESTOR_INCLUDES,
                    "global_inputs": [GITIGNORE_SOURCE],
                }
            }
        )
    )
    assert any(
        "task_config.includes must be exactly" in violation
        for violation in ancestor_task_config_violations(
            {"task_config": {"cascade": True, "includes": ["other.toml"]}}
        )
    )
    assert any(
        "task_config.includes must be exactly" in violation
        for violation in ancestor_task_config_violations(
            {"task_config": {"cascade": True, "includes": ["tasks.toml", "extra.toml"]}}
        )
    )


def test_shared_task_config_defines_only_empty_test_task(
    shared_task_config: dict[str, Any],
) -> None:
    assert shared_task_config_violations(shared_task_config) == []
    assert shared_task_config == {"test": {}}


def test_shared_task_config_negative_fixtures_fail() -> None:
    assert shared_task_config_violations({}) == [
        f"{SHARED_TASK_FILE} must define only [test] (got [])"
    ]
    assert shared_task_config_violations({"other": {}}) == [
        f"{SHARED_TASK_FILE} must define only [test] (got ['other'])"
    ]
    assert shared_task_config_violations({"test": {"run": "true"}}) == [
        f"{SHARED_TASK_FILE} [test] task must be empty"
    ]
    assert shared_task_config_violations({"test": {}, "other": {}}) == [
        f"{SHARED_TASK_FILE} must define only [test] (got ['other', 'test'])"
    ]


def test_effective_sources_keep_exact_canonical_entries_and_tracked_extras(
    unit_test_tasks: dict[str, str],
    task_infos: dict[str, dict[str, Any]],
    task_graph: dict[str, Any],
    unit_configs: dict[str, dict[str, Any]],
    repo_root: Path,
    tracked_files: frozenset[str],
) -> None:
    violations: list[str] = []
    shared_task_path = (repo_root / SHARED_TASK_FILE).resolve()
    for unit in unit_test_tasks:
        config_violations, declared_extras = unit_config_source_violations(unit, unit_configs[unit])
        violations.extend(f"{unit}: {violation}" for violation in config_violations)
        info = task_infos[unit]
        task_source = info.get("source")
        if not isinstance(task_source, str):
            violations.append(f"{unit}: task info source must be a string")
        elif Path(task_source).resolve() != shared_task_path:
            violations.append(f"{unit}: task source {task_source} != shared {SHARED_TASK_FILE}")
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
            for violation in effective_source_violations(
                unit,
                effective,
                expected_upstream,
                declared_extras,
                repo_root,
            )
        )
        violations.extend(
            f"{unit}: {violation}"
            for violation in extra_source_violations(
                task_dir_relative,
                declared_extras,
                repo_root,
                tracked_files,
            )
        )
        violations.extend(
            f"{unit}: {violation}"
            for violation in doc_source_violations(
                unit,
                effective,
                declared_extras,
                repo_root,
            )
        )
    assert violations == [], "\n".join(violations)


@pytest.mark.parametrize("unit", ["units/homelab", "units/hosts/server"])
def test_root_input_groups_expand_at_every_depth(
    unit: str,
    task_infos: dict[str, dict[str, Any]],
    repo_root: Path,
) -> None:
    effective = effective_task_sources(task_infos[unit])
    normalized = {
        normalize_source_path(source, unit, repo_root)
        for source in effective
        if source != GITIGNORE_SOURCE
    }
    assert {
        "uv.lock",
        "pyproject.toml",
        "mise.toml",
        "units/mise.toml",
        "units/tasks.toml",
    } <= normalized
    assert f"{unit}/src/**" in normalized
    assert f"{unit}/mise.toml" in normalized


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


def test_unit_config_accepts_empty_marker_config() -> None:
    assert unit_config_source_violations("units/materia", {}) == ([], [])


def test_unit_config_accepts_extras_input_group() -> None:
    config = {
        "task_config": {
            "input_groups": {
                "extras": ["README.md", "../../docs/example.md"],
            }
        }
    }
    assert unit_config_source_violations("units/recovery", config) == (
        [],
        ["README.md", "../../docs/example.md"],
    )


def test_unit_config_negative_fixture_rejects_tasks_definition() -> None:
    config = {
        "tasks": {"test": {}},
        "task_config": {"input_groups": {"extras": ["README.md"]}},
    }
    violations, extras = unit_config_source_violations("units/recovery", config)
    assert extras == ["README.md"]
    assert (
        "unit mise.toml must not define [tasks]; units/tasks.toml owns the test task" in violations
    )


def test_unit_config_negative_fixture_rejects_extra_fields_and_groups() -> None:
    violations, _ = unit_config_source_violations(
        "units/recovery",
        {"task_config": {"cascade": True, "input_groups": {"extras": ["README.md"]}}},
    )
    assert "unit task_config must not set cascade" in violations

    violations, _ = unit_config_source_violations(
        "units/recovery",
        {
            "task_config": {
                "global_inputs": ["README.md"],
                "input_groups": {"extras": ["README.md"]},
            }
        },
    )
    assert "unit task_config must not set global_inputs" in violations

    violations, _ = unit_config_source_violations(
        "units/recovery",
        {
            "task_config": {
                "input_groups": {
                    "workspace": ["uv.lock"],
                    "extras": ["README.md"],
                }
            }
        },
    )
    assert (
        "unit must not define task_config.input_groups.workspace; only extras is allowed"
        in violations
    )

    violations, _ = unit_config_source_violations(
        "units/recovery",
        {"other": True},
    )
    assert "unit mise.toml unexpected top-level field: other" in violations


def test_unit_config_negative_fixture_requires_nonempty_extras_list() -> None:
    violations, _ = unit_config_source_violations(
        "units/recovery",
        {"task_config": {"input_groups": {"extras": []}}},
    )
    assert (
        "unit task_config.input_groups.extras must not be empty; use an empty mise.toml"
        in violations
    )

    violations, _ = unit_config_source_violations(
        "units/recovery",
        {"task_config": {"input_groups": {"extras": "README.md"}}},
    )
    assert "unit task_config.input_groups.extras must be a list of strings" in violations

    violations, _ = unit_config_source_violations(
        "units/recovery",
        {"task_config": {"input_groups": {"extras": ["README.md", "README.md"]}}},
    )
    assert "duplicate unit extra source: README.md" in violations


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        ("src/**", "unit extra duplicates canonical local source: src/**"),
        ("mise.toml", "unit extra duplicates canonical local source: mise.toml"),
        ("./pyproject.toml", "unit extra duplicates canonical local source: ./pyproject.toml"),
        ("^src/**", "unit extra source must not be an upstream ^glob: ^src/**"),
        (
            "@group:workspace",
            "unit extra source must not reference a root input group: @group:workspace",
        ),
        ("../../uv.lock", "unit extra duplicates root workspace source: ../../uv.lock"),
        (
            "../../pyproject.toml",
            "unit extra duplicates root workspace source: ../../pyproject.toml",
        ),
        ("../../mise.toml", "unit extra duplicates root shared config source: ../../mise.toml"),
        (
            "../../units/tasks.toml",
            "unit extra duplicates root shared config source: ../../units/tasks.toml",
        ),
        ("!README.md", "unit extra source must be a positive path or glob: !README.md"),
        ("/tmp/absolute/**", "unit extra source must be relative: /tmp/absolute/**"),
    ],
)
def test_unit_config_negative_fixtures_reject_root_owned_extras(extra: str, message: str) -> None:
    config = {
        "task_config": {"input_groups": {"extras": [extra]}},
    }
    violations, _ = unit_config_source_violations("units/recovery", config)
    assert message in violations


def sample_effective_sources(
    repo_root: Path,
    upstream: Sequence[str] = (),
    extras: Sequence[str] = (),
) -> list[str]:
    return [
        *CANONICAL_LOCAL_SOURCES,
        (repo_root / "uv.lock").as_posix(),
        (repo_root / "pyproject.toml").as_posix(),
        (repo_root / "mise.toml").as_posix(),
        (repo_root / "units/mise.toml").as_posix(),
        (repo_root / "units/tasks.toml").as_posix(),
        *upstream,
        *extras,
        GITIGNORE_SOURCE,
    ]


def test_effective_sources_negative_fixture_missing_canonical_local_fails(
    repo_root: Path,
) -> None:
    sources = [source for source in sample_effective_sources(repo_root) if source != "unit.toml"]
    violations = effective_source_violations("units/homelab", sources, [], [], repo_root)
    assert "missing canonical local source: units/homelab/unit.toml" in violations


def test_effective_sources_negative_fixture_missing_root_workspace_fails(
    repo_root: Path,
) -> None:
    lockfile = (repo_root / "uv.lock").as_posix()
    sources = [source for source in sample_effective_sources(repo_root) if source != lockfile]
    violations = effective_source_violations("units/homelab", sources, [], [], repo_root)
    assert "missing root workspace source: uv.lock" in violations


def test_effective_sources_negative_fixture_missing_shared_config_fails(
    repo_root: Path,
) -> None:
    shared = (repo_root / "units/mise.toml").as_posix()
    sources = [source for source in sample_effective_sources(repo_root) if source != shared]
    violations = effective_source_violations("units/homelab", sources, [], [], repo_root)
    assert "missing root shared config source: units/mise.toml" in violations


def test_effective_sources_negative_fixture_missing_upstream_expansion_fails(
    repo_root: Path,
) -> None:
    upstream = [f"../homelab/{pattern}" for pattern in CANONICAL_UPSTREAM_PATTERNS]
    sources = [
        source
        for source in sample_effective_sources(repo_root, upstream=upstream)
        if source != "../homelab/src/**"
    ]
    violations = effective_source_violations(
        "units/tooling",
        sources,
        upstream,
        [],
        repo_root,
    )
    assert "missing upstream expanded source: units/homelab/src/**" in violations


def test_effective_sources_negative_fixture_rejects_unexpected_extra(
    repo_root: Path,
) -> None:
    sources = [*sample_effective_sources(repo_root), "UNEXPECTED.md"]
    violations = effective_source_violations("units/homelab", sources, [], [], repo_root)
    assert "unexpected effective source: units/homelab/UNEXPECTED.md" in violations


def test_effective_sources_negative_fixture_requires_final_gitignore(
    repo_root: Path,
) -> None:
    sources = list(sample_effective_sources(repo_root))
    sources[-1] = "README.md"
    violations = effective_source_violations("units/homelab", sources, [], ["README.md"], repo_root)
    assert "expected exactly one final !@gitignore source" in violations

    sources = list(sample_effective_sources(repo_root))
    sources.insert(0, GITIGNORE_SOURCE)
    violations = effective_source_violations("units/homelab", sources, [], [], repo_root)
    assert "expected exactly one final !@gitignore source" in violations


def test_effective_sources_negative_fixture_rejects_duplicate_and_unexpanded(
    repo_root: Path,
) -> None:
    sources = [*sample_effective_sources(repo_root), (repo_root / "uv.lock").as_posix()]
    violations = effective_source_violations("units/homelab", sources, [], [], repo_root)
    assert "duplicate effective source: uv.lock" in violations

    sources = [*sample_effective_sources(repo_root), "^src/**"]
    violations = effective_source_violations("units/homelab", sources, [], [], repo_root)
    assert "unexpanded upstream source: ^src/**" in violations

    sources = [*sample_effective_sources(repo_root), "!README.md"]
    violations = effective_source_violations("units/homelab", sources, [], [], repo_root)
    assert "unexpected exclusion source: !README.md" in violations


def test_expected_upstream_sources_follow_task_graph_dependencies() -> None:
    graph = {
        "projects": [
            {"id": "uv:core", "root": "units/core", "dependencies": []},
            {"id": "uv:app", "root": "units/app", "dependencies": ["uv:core"]},
            {"id": "uv:nested", "root": "units/hosts/nested", "dependencies": ["uv:core"]},
        ]
    }
    assert expected_upstream_sources_for_unit("units/core", graph) == []
    assert expected_upstream_sources_for_unit("units/app", graph) == [
        f"../core/{pattern}" for pattern in CANONICAL_UPSTREAM_PATTERNS
    ]
    assert expected_upstream_sources_for_unit("units/hosts/nested", graph) == [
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
        "units/hosts/server",
        ["./mise.toml"],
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


def test_doc_source_policy_rejects_leaked_unit_docs_without_opt_in(repo_root: Path) -> None:
    violations = doc_source_violations(
        "units/homelab",
        ["README.md", "runbook.md"],
        [],
        repo_root,
    )
    assert violations == [
        "unexpected unit doc source without unit opt-in: units/homelab/README.md",
        "unexpected unit doc source without unit opt-in: units/homelab/runbook.md",
    ]


def test_doc_source_policy_allows_explicit_unit_opt_in(repo_root: Path) -> None:
    assert (
        doc_source_violations(
            "units/homelab",
            ["README.md"],
            ["README.md"],
            repo_root,
        )
        == []
    )
