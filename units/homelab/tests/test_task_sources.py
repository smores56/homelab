"""Exact effective-source guard for every ``//units/<path>:test`` task.

The real mise binary supplies discovered tasks, effective sources, and the
workspace graph. Root task defaults own every canonical input and the final
``!@gitignore``; ``units/tasks.toml`` owns the shared ``[test]`` task table,
included for every unit root by ``units/mise.toml``. Unit ``mise.toml`` files
are empty markers or override only ``task_config.input_groups.extras``.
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
ROOT_GROUPS = {
    "workspace": ["pyproject.toml", "uv.lock"],
    "test_config": ["mise.toml", "units/mise.toml", "units/tasks.toml"],
    "extras": [],
}
WORKSPACE_SOURCES = ("pyproject.toml", "uv.lock")
TEST_CONFIG_SOURCES = ("mise.toml", "units/mise.toml", "units/tasks.toml")
UPSTREAM_PATTERNS = (
    "src/**",
    "tests/fixtures/**",
    "state/**",
    "image/**",
    "unit.toml",
    "pyproject.toml",
)
UPSTREAM_SOURCES = tuple(f"^{pattern}" for pattern in UPSTREAM_PATTERNS)
GITIGNORE = "!@gitignore"
CANONICAL_ROOT_SOURCES = (
    *CANONICAL_LOCAL_SOURCES,
    "@group:workspace",
    "@group:test_config",
    *UPSTREAM_SOURCES,
    "@group:extras",
    GITIGNORE,
)
SHARED_TASK_FILE = "units/tasks.toml"
ANCESTOR_CONFIG_FILE = "units/mise.toml"
DOC_NAMES = frozenset({"README.md", "runbook.md"})
SLOT_DIRS = frozenset({"src", "tests", "state", "image", "shims"})
UNIT_TEST_TASK = re.compile(r"^//(?P<unit>units/[^:]+):test$")
EXPECTED_DESCRIPTION = "Run this unit's pytest suite"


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
    return PurePosixPath(source.removeprefix("^")).name in DOC_NAMES


def root_default_source_violations(sources: Sequence[str]) -> list[str]:
    violations = [
        f"root defaults missing canonical local source: {s}"
        for s in CANONICAL_LOCAL_SOURCES
        if s not in sources
    ]
    for group in ("workspace", "test_config", "extras"):
        ref = f"@group:{group}"
        if ref not in sources:
            violations.append(f"root defaults missing {group} input group: {ref}")
    violations += [
        f"root defaults missing canonical upstream glob: {s}"
        for s in UPSTREAM_SOURCES
        if s not in sources
    ]
    if GITIGNORE not in sources:
        violations.append(f"root defaults missing canonical exclusion: {GITIGNORE}")
    allowed = set(CANONICAL_ROOT_SOURCES)
    seen: set[str] = set()
    for source in sources:
        if source in seen:
            violations.append(f"root defaults duplicate source: {source}")
        elif source not in allowed:
            kind = "unit doc source" if is_doc_source(source) else "source"
            violations.append(
                f"root defaults must not include {kind}: {source}"
                if kind == "unit doc source"
                else f"root defaults unexpected source: {source}"
            )
        seen.add(source)
    if not violations and list(sources) != list(CANONICAL_ROOT_SOURCES):
        violations.append("root defaults sources must preserve canonical order")
    return violations


def root_input_group_violations(groups: Any) -> list[str]:
    if not isinstance(groups, dict):
        return ["root task_config.input_groups must be a table"]
    return (
        []
        if groups == ROOT_GROUPS
        else [f"root task_config.input_groups must be exactly {ROOT_GROUPS!r}"]
    )


def root_task_config_violations(task_config: Any) -> list[str]:
    if not isinstance(task_config, dict):
        return ["root task_config must be a table"]
    violations = [
        f"root task_config must not set {f}"
        for f in sorted(set(task_config) - {"cascade", "input_groups"})
    ]
    if task_config.get("cascade") is not True:
        violations.append("root task_config.cascade must be true")
    return violations + root_input_group_violations(task_config.get("input_groups"))


def ancestor_task_config_violations(config: dict[str, Any]) -> list[str]:
    if set(config) != {"task_config"}:
        return [f"{ANCESTOR_CONFIG_FILE} must only define [task_config] (got {sorted(config)})"]
    task_config = config.get("task_config")
    if not isinstance(task_config, dict):
        return [f"{ANCESTOR_CONFIG_FILE} task_config must be a table"]
    violations = [
        f"{ANCESTOR_CONFIG_FILE} task_config must not set {field}"
        for field in sorted(set(task_config) - {"cascade", "includes"})
    ]
    if task_config.get("cascade") is not True:
        violations.append(f"{ANCESTOR_CONFIG_FILE} task_config.cascade must be true")
    if task_config.get("includes") != ["tasks.toml"]:
        violations.append(
            f"{ANCESTOR_CONFIG_FILE} task_config.includes must be exactly ['tasks.toml']"
        )
    return violations


def shared_task_config_violations(config: dict[str, Any]) -> list[str]:
    if set(config) != {"test"}:
        return [f"{SHARED_TASK_FILE} must define only [test] (got {sorted(config)})"]
    test = config.get("test")
    if not isinstance(test, dict) or set(test) != {"description"}:
        return [f"{SHARED_TASK_FILE} [test] task must set only description"]
    if test.get("description") != EXPECTED_DESCRIPTION:
        return [f"{SHARED_TASK_FILE} [test] description must be {EXPECTED_DESCRIPTION!r}"]
    return []


def unit_config_source_violations(unit: str, config: dict[str, Any]) -> tuple[list[str], list[str]]:
    violations: list[str] = []
    if not config:
        return violations, []
    if "tasks" in config:
        violations.append(
            "unit mise.toml must not define [tasks]; units/tasks.toml owns the test task"
        )
    violations += [
        f"unit mise.toml unexpected top-level field: {f}"
        for f in sorted(set(config) - {"task_config", "tasks"})
    ]
    if "task_config" not in config:
        return violations, []
    task_config = config["task_config"]
    if not isinstance(task_config, dict):
        return violations + ["unit task_config must be a table"], []
    violations += [
        f"unit task_config must not set {f}" for f in sorted(set(task_config) - {"input_groups"})
    ]
    if "input_groups" not in task_config:
        return violations + ["unit task_config must define input_groups.extras"], []
    groups = task_config["input_groups"]
    if not isinstance(groups, dict):
        return violations + ["unit task_config.input_groups must be a table"], []
    for group in sorted(set(groups) - {"extras"}):
        violations.append(
            f"unit must not define task_config.input_groups.{group}; only extras is allowed"
        )
    if "extras" not in groups:
        return violations + ["unit task_config.input_groups must define extras"], []
    raw_extras = groups["extras"]
    if not isinstance(raw_extras, list) or not all(isinstance(s, str) for s in raw_extras):
        return violations + ["unit task_config.input_groups.extras must be a list of strings"], []
    extras = list(raw_extras)
    if not extras:
        return violations + [
            "unit task_config.input_groups.extras must not be empty; use an empty mise.toml"
        ], extras
    canonical_local = {normalize_task_source(unit, s) for s in CANONICAL_LOCAL_SOURCES}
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
        if normalized in canonical_local:
            violations.append(f"unit extra duplicates canonical local source: {extra}")
        if normalized in WORKSPACE_SOURCES:
            violations.append(f"unit extra duplicates root workspace source: {extra}")
        if normalized in TEST_CONFIG_SOURCES:
            violations.append(f"unit extra duplicates root shared config source: {extra}")
    return violations, extras


def expected_upstream_sources_for_unit(unit: str, graph: dict[str, Any]) -> list[str]:
    projects = graph.get("projects", [])
    if not isinstance(projects, list):
        raise ValueError("mise task graph projects must be a list")
    by_id: dict[str, dict[str, Any]] = {}
    pending: list[str] = []
    for project in projects:
        if not isinstance(project, dict):
            raise ValueError("mise task graph project must be an object")
        project_id, root = project.get("id"), project.get("root")
        if not isinstance(project_id, str) or not isinstance(root, str):
            raise ValueError("mise task graph project needs string id and root")
        by_id[project_id] = project
        if posixpath.normpath(root) == unit:
            deps = project.get("dependencies", [])
            if not isinstance(deps, list) or not all(isinstance(d, str) for d in deps):
                raise ValueError(f"mise task graph project for {unit} has invalid dependencies")
            pending.extend(deps)
    if not any(
        posixpath.normpath(str(p.get("root"))) == unit for p in projects if isinstance(p, dict)
    ):
        raise ValueError(f"no mise task graph project rooted at {unit}")
    expected: list[str] = []
    seen: set[str] = set()
    while pending:
        dep_id = pending.pop(0)
        if dep_id in seen:
            continue
        seen.add(dep_id)
        dep = by_id.get(dep_id)
        if dep is None:
            raise ValueError(f"mise task graph project {unit} depends on unknown {dep_id}")
        dep_root = dep.get("root")
        if not isinstance(dep_root, str):
            raise ValueError(f"mise task graph project {dep_id} has no root")
        relative = posixpath.relpath(posixpath.normpath(dep_root), unit)
        for pattern in UPSTREAM_PATTERNS:
            expanded = f"{relative}/{pattern}"
            if expanded not in expected:
                expected.append(expanded)
        nested = dep.get("dependencies", [])
        if not isinstance(nested, list) or not all(isinstance(n, str) for n in nested):
            raise ValueError(f"mise task graph project {dep_id} has invalid dependencies")
        pending.extend(n for n in nested if n not in seen)
    return expected


def effective_source_violations(
    unit: str,
    effective: Sequence[str],
    upstream: Sequence[str],
    extras: Sequence[str],
    repo_root: Path,
) -> list[str]:
    violations: list[str] = []
    if list(effective).count(GITIGNORE) != 1:
        violations.append(f"expected exactly one final {GITIGNORE} source")
    elif effective[-1] != GITIGNORE:
        violations.append(f"{GITIGNORE} must be the final source")
    normalized: list[str] = []
    for source in effective:
        if source == GITIGNORE:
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
    duplicates = sorted({s for s in normalized if normalized.count(s) > 1})
    violations += [f"duplicate effective source: {s}" for s in duplicates]
    actual = set(normalized)
    expected = (
        {normalize_task_source(unit, s) for s in CANONICAL_LOCAL_SOURCES}
        | set(WORKSPACE_SOURCES)
        | set(TEST_CONFIG_SOURCES)
        | {normalize_task_source(unit, s) for s in upstream}
        | {normalize_task_source(unit, s) for s in extras}
    )
    groups = (
        ("canonical local", {normalize_task_source(unit, s) for s in CANONICAL_LOCAL_SOURCES}),
        ("root workspace", set(WORKSPACE_SOURCES)),
        ("root shared config", set(TEST_CONFIG_SOURCES)),
        ("upstream expanded", {normalize_task_source(unit, s) for s in upstream}),
        ("declared extra", {normalize_task_source(unit, s) for s in extras}),
    )
    for label, group in groups:
        violations += [f"missing {label} source: {s}" for s in sorted(group - actual)]
    violations += [f"unexpected effective source: {s}" for s in sorted(actual - expected)]
    return violations


def doc_source_violations(
    unit: str, effective: Sequence[str], extras: Sequence[str], repo_root: Path
) -> list[str]:
    declared = {normalize_task_source(unit, s) for s in extras if s != GITIGNORE}
    violations: list[str] = []
    for source in effective:
        if source == GITIGNORE or source.startswith(("^", "!")):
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
    for match in glob.glob(str(root / normalized_source), recursive=True):
        try:
            if Path(match).relative_to(root).as_posix() in tracked_files:
                return True
        except ValueError:
            continue
    if not any(c in normalized_source for c in "*?["):
        prefix = normalized_source.rstrip("/") + "/"
        return any(path.startswith(prefix) for path in tracked_files)
    parts = PurePosixPath(normalized_source).parts
    if (
        len(parts) not in {4, 5}
        or parts[0] != "units"
        or parts[-2] not in SLOT_DIRS
        or parts[-1] != "**"
    ):
        return False
    return all(part and all(c in "*?[]" for c in part) for part in parts[1:-2])


def extra_source_violations(
    task_dir: str, sources: Sequence[str], repo_root: Path, tracked_files: frozenset[str]
) -> list[str]:
    return [
        f"extra source matches no tracked file: {s} -> {normalize_task_source(task_dir, s)}"
        for s in sources
        if not _has_tracked_match(normalize_task_source(task_dir, s), repo_root, tracked_files)
    ]


def _task_sources(info: dict[str, Any]) -> list[str]:
    sources = info.get("sources")
    if not isinstance(sources, list) or not all(isinstance(s, str) for s in sources):
        raise ValueError(f"task info sources must be a list of strings: {sources!r}")
    return list(sources)


def _mise_binary() -> str:
    discovered = os.environ.get("MISE_BIN") or shutil.which("mise")
    assert discovered is not None, "mise binary not found on PATH; install mise or set MISE_BIN"
    return discovered


def _mise_json(mise_bin: str, repo_root: Path, args: Sequence[str]) -> Any:
    command = [mise_bin, *args]
    completed = subprocess.run(command, cwd=repo_root, check=False, capture_output=True, text=True)
    assert completed.returncode == 0, (
        f"{' '.join(command)} failed with exit {completed.returncode}:\n"
        f"{completed.stdout}{completed.stderr}"
    )
    return json.loads(completed.stdout)


@pytest.fixture(scope="session")
def repo_root() -> Path:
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
    payload = _mise_json(mise_bin, repo_root, ["tasks", "ls", "--all", "--json"])
    assert isinstance(payload, list)
    tasks: dict[str, str] = {}
    for entry in payload:
        if isinstance(entry, dict) and isinstance(entry.get("name"), str):
            match = UNIT_TEST_TASK.fullmatch(entry["name"])
            if match is not None:
                tasks[match.group("unit")] = entry["name"]
    return dict(sorted(tasks.items()))


@pytest.fixture(scope="session")
def task_infos(
    mise_bin: str, repo_root: Path, unit_test_tasks: dict[str, str]
) -> dict[str, dict[str, Any]]:
    infos: dict[str, dict[str, Any]] = {}
    for unit, task in unit_test_tasks.items():
        payload = _mise_json(mise_bin, repo_root, ["tasks", "info", "--json", task])
        assert isinstance(payload, dict), f"unexpected info payload for {task}"
        infos[unit] = payload
    return infos


@pytest.fixture(scope="session")
def task_graph(mise_bin: str, repo_root: Path) -> dict[str, Any]:
    payload = _mise_json(mise_bin, repo_root, ["tasks", "graph", "--json"])
    assert isinstance(payload, dict)
    return payload


@pytest.fixture(scope="session")
def tracked_files(repo_root: Path) -> frozenset[str]:
    completed = subprocess.run(
        ["git", "-C", str(repo_root), "ls-files", "-z"], check=False, capture_output=True
    )
    assert completed.returncode == 0, completed.stderr.decode(errors="replace")
    return frozenset(entry for entry in completed.stdout.decode("utf-8").split("\0") if entry)


@pytest.fixture(scope="session")
def root_config(repo_root: Path) -> dict[str, Any]:
    return tomllib.loads((repo_root / "mise.toml").read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def root_default_sources(root_config: dict[str, Any]) -> list[str]:
    test = root_config["monorepo"]["task_defaults"]["test"]
    sources = test["sources"]
    assert isinstance(sources, list) and all(isinstance(s, str) for s in sources)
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


def test_discovers_exactly_the_test_units(unit_test_tasks: dict[str, str], repo_root: Path) -> None:
    assert unit_test_tasks and "units/homelab" in unit_test_tasks
    assert "units/python-base" not in unit_test_tasks
    expected = {
        path.parent.relative_to(repo_root).as_posix()
        for pattern in ("units/*/tests", "units/*/*/tests")
        for path in repo_root.glob(pattern)
        if path.is_dir()
    }
    assert set(unit_test_tasks) == expected
    config_units = {
        path.parent.relative_to(repo_root).as_posix()
        for pattern in ("units/*/mise.toml", "units/*/*/mise.toml")
        for path in repo_root.glob(pattern)
    }
    assert config_units == expected


def test_root_contract_is_exact(
    root_config: dict[str, Any],
    root_default_sources: list[str],
    ancestor_config: dict[str, Any],
    shared_task_config: dict[str, Any],
) -> None:
    assert root_default_source_violations(root_default_sources) == []
    assert root_task_config_violations(root_config.get("task_config")) == []
    assert ancestor_task_config_violations(ancestor_config) == []
    assert shared_task_config_violations(shared_task_config) == []
    assert shared_task_config == {"test": {"description": EXPECTED_DESCRIPTION}}


def test_root_and_shared_config_negative_fixtures() -> None:
    base = list(CANONICAL_ROOT_SOURCES)
    cases = [
        ([s for s in base if s != "^tests/fixtures/**"], "^tests/fixtures/**"),
        ([s for s in base if s != "unit.toml"], "missing canonical local source: unit.toml"),
        ([s for s in base if s != "@group:workspace"], "workspace input group: @group:workspace"),
        (
            [s for s in base if s != "@group:test_config"],
            "test_config input group: @group:test_config",
        ),
        ([s for s in base if s != "@group:extras"], "extras input group: @group:extras"),
        ([s for s in base if s != GITIGNORE], f"missing canonical exclusion: {GITIGNORE}"),
        ([*base, "README.md"], "unit doc source: README.md"),
        ([*base, "src/extra/**"], "unexpected source: src/extra/**"),
        ([*base, "unit.toml"], "root defaults duplicate source: unit.toml"),
        (list(reversed(base)), "root defaults sources must preserve canonical order"),
    ]
    for sources, expected in cases:
        violations = root_default_source_violations(sources)
        assert any(expected in v for v in violations), (expected, violations)
    assert root_task_config_violations(None) == ["root task_config must be a table"]
    assert any(
        "cascade must be true" in v
        for v in root_task_config_violations({"input_groups": ROOT_GROUPS})
    )
    assert any(
        "must not set global_inputs" in v
        for v in root_task_config_violations(
            {"cascade": True, "global_inputs": [GITIGNORE], "input_groups": ROOT_GROUPS}
        )
    )
    assert root_input_group_violations({}) == [
        f"root task_config.input_groups must be exactly {ROOT_GROUPS!r}"
    ]
    assert root_input_group_violations({**ROOT_GROUPS, "extra": ["README.md"]})
    assert root_input_group_violations({**ROOT_GROUPS, "extras": ["README.md"]})
    ancestor_bad = [
        (
            {"task_config": {"cascade": True, "includes": ["tasks.toml"]}, "tasks": {}},
            "must only define [task_config]",
        ),
        (
            {"task_config": {"cascade": False, "includes": ["tasks.toml"]}},
            "task_config.cascade must be true",
        ),
        (
            {
                "task_config": {
                    "cascade": True,
                    "includes": ["tasks.toml"],
                    "global_inputs": [GITIGNORE],
                }
            },
            "task_config must not set global_inputs",
        ),
        (
            {"task_config": {"cascade": True, "includes": ["other.toml"]}},
            "task_config.includes must be exactly",
        ),
    ]
    for config, expected in ancestor_bad:
        assert any(expected in v for v in ancestor_task_config_violations(config))
    shared_bad = [
        ({}, "must define only [test]"),
        ({"other": {}}, "must define only [test]"),
        ({"test": {"run": "true"}}, "[test] task must set only description"),
        ({"test": {}}, "[test] task must set only description"),
        ({"test": {"description": "wrong"}}, "[test] description must be"),
        ({"test": {}, "other": {}}, "must define only [test]"),
    ]
    for config, expected in shared_bad:
        assert any(expected in v for v in shared_task_config_violations(config))


def test_unit_config_positive_and_negative_fixtures() -> None:
    assert unit_config_source_violations("units/materia", {}) == ([], [])
    config = {"task_config": {"input_groups": {"extras": ["README.md", "../../docs/example.md"]}}}
    assert unit_config_source_violations("units/recovery", config) == (
        [],
        ["README.md", "../../docs/example.md"],
    )
    bad_configs = [
        (
            {"tasks": {"test": {}}, "task_config": {"input_groups": {"extras": ["README.md"]}}},
            "unit mise.toml must not define [tasks]",
        ),
        (
            {"task_config": {"cascade": True, "input_groups": {"extras": ["README.md"]}}},
            "must not set cascade",
        ),
        (
            {
                "task_config": {
                    "global_inputs": ["README.md"],
                    "input_groups": {"extras": ["README.md"]},
                }
            },
            "must not set global_inputs",
        ),
        (
            {"task_config": {"input_groups": {"workspace": ["uv.lock"], "extras": ["README.md"]}}},
            "must not define task_config.input_groups.workspace",
        ),
        ({"other": True}, "unexpected top-level field: other"),
        ({"task_config": {"input_groups": {"extras": []}}}, "extras must not be empty"),
        ({"task_config": {"input_groups": {"extras": "README.md"}}}, "must be a list of strings"),
    ]
    for bad, expected in bad_configs:
        violations, _ = unit_config_source_violations("units/recovery", bad)
        assert any(expected in v for v in violations), (expected, violations)
    owned = [
        ("src/**", "duplicates canonical local source"),
        ("mise.toml", "duplicates canonical local source"),
        ("./pyproject.toml", "duplicates canonical local source"),
        ("^src/**", "must not be an upstream ^glob"),
        ("@group:workspace", "must not reference a root input group"),
        ("../../uv.lock", "duplicates root workspace source"),
        ("../../pyproject.toml", "duplicates root workspace source"),
        ("../../mise.toml", "duplicates root shared config source"),
        ("../../units/tasks.toml", "duplicates root shared config source"),
        ("!README.md", "must be a positive path or glob"),
        ("/tmp/absolute/**", "must be relative"),
    ]
    for extra, expected in owned:
        bad = {"task_config": {"input_groups": {"extras": [extra]}}}
        violations, _ = unit_config_source_violations("units/recovery", bad)
        assert any(expected in v for v in violations), (extra, expected, violations)
    duplicate = {"task_config": {"input_groups": {"extras": ["README.md", "README.md"]}}}
    assert (
        "duplicate unit extra source: README.md"
        in unit_config_source_violations("units/recovery", duplicate)[0]
    )


def test_effective_sources_are_exact_for_every_unit(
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
        config_violations, extras = unit_config_source_violations(unit, unit_configs[unit])
        violations += [f"{unit}: {v}" for v in config_violations]
        info = task_infos[unit]
        if info.get("description") != EXPECTED_DESCRIPTION:
            violations.append(f"{unit}: task description must be {EXPECTED_DESCRIPTION!r}")
        source = info.get("source")
        if not isinstance(source, str):
            violations.append(f"{unit}: task info source must be a string")
        elif Path(source).resolve() != shared_task_path:
            violations.append(f"{unit}: task source {source} != shared {SHARED_TASK_FILE}")
        task_dir = info.get("dir")
        if (
            not isinstance(task_dir, str)
            or Path(task_dir).resolve() != (repo_root / unit).resolve()
        ):
            violations.append(f"{unit}: unexpected task dir {task_dir!r}")
            continue
        task_dir_relative = Path(task_dir).resolve().relative_to(repo_root.resolve()).as_posix()
        effective = _task_sources(info)
        upstream = expected_upstream_sources_for_unit(unit, task_graph)
        violations += [
            f"{unit}: {v}"
            for v in [
                *effective_source_violations(unit, effective, upstream, extras, repo_root),
                *extra_source_violations(task_dir_relative, extras, repo_root, tracked_files),
                *doc_source_violations(unit, effective, extras, repo_root),
            ]
        ]
    assert violations == [], "\n".join(violations)


@pytest.mark.parametrize("unit", ["units/homelab", "units/hosts/server"])
def test_root_input_groups_expand_at_every_depth(
    unit: str, task_infos: dict[str, dict[str, Any]], repo_root: Path
) -> None:
    normalized = {
        normalize_source_path(source, unit, repo_root)
        for source in _task_sources(task_infos[unit])
        if source != GITIGNORE
    }
    assert {
        "uv.lock",
        "pyproject.toml",
        "mise.toml",
        "units/mise.toml",
        "units/tasks.toml",
        f"{unit}/src/**",
        f"{unit}/mise.toml",
    } <= normalized


def test_mise_glob_expansion_tracks_graph_upstream_projects(
    task_infos: dict[str, dict[str, Any]], task_graph: dict[str, Any]
) -> None:
    for unit in ("units/platform", "units/tooling"):
        relative = posixpath.relpath("units/homelab", unit)
        expected = {f"{relative}/{pattern}" for pattern in UPSTREAM_PATTERNS}
        assert expected <= set(expected_upstream_sources_for_unit(unit, task_graph))
        assert expected <= set(_task_sources(task_infos[unit]))
    assert expected_upstream_sources_for_unit("units/homelab", task_graph) == []
    assert not any(s.startswith("../homelab/") for s in _task_sources(task_infos["units/homelab"]))


def test_effective_source_negative_fixtures(repo_root: Path) -> None:
    def sample(upstream: Sequence[str] = (), extras: Sequence[str] = ()) -> list[str]:
        return [
            *CANONICAL_LOCAL_SOURCES,
            (repo_root / "uv.lock").as_posix(),
            (repo_root / "pyproject.toml").as_posix(),
            (repo_root / "mise.toml").as_posix(),
            (repo_root / "units/mise.toml").as_posix(),
            (repo_root / "units/tasks.toml").as_posix(),
            *upstream,
            *extras,
            GITIGNORE,
        ]

    base = sample()
    missing_cases = [
        ("unit.toml", "units/homelab", "missing canonical local source: units/homelab/unit.toml"),
        (
            (repo_root / "uv.lock").as_posix(),
            "units/homelab",
            "missing root workspace source: uv.lock",
        ),
        (
            (repo_root / "units/mise.toml").as_posix(),
            "units/homelab",
            "missing root shared config source: units/mise.toml",
        ),
    ]
    for removed, unit, expected in missing_cases:
        violations = effective_source_violations(
            unit, [s for s in base if s != removed], [], [], repo_root
        )
        assert expected in violations
    upstream = [f"../homelab/{pattern}" for pattern in UPSTREAM_PATTERNS]
    violations = effective_source_violations(
        "units/tooling",
        [s for s in sample(upstream=upstream) if s != "../homelab/src/**"],
        upstream,
        [],
        repo_root,
    )
    assert "missing upstream expanded source: units/homelab/src/**" in violations
    assert (
        "unexpected effective source: units/homelab/UNEXPECTED.md"
        in effective_source_violations("units/homelab", [*base, "UNEXPECTED.md"], [], [], repo_root)
    )
    assert "expected exactly one final !@gitignore source" in effective_source_violations(
        "units/homelab", [*base[:-1], "README.md"], [], ["README.md"], repo_root
    )
    assert "duplicate effective source: uv.lock" in effective_source_violations(
        "units/homelab", [*base, (repo_root / "uv.lock").as_posix()], [], [], repo_root
    )
    assert "unexpanded upstream source: ^src/**" in effective_source_violations(
        "units/homelab", [*base, "^src/**"], [], [], repo_root
    )
    assert "unexpected exclusion source: !README.md" in effective_source_violations(
        "units/homelab", [*base, "!README.md"], [], [], repo_root
    )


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
        f"../core/{pattern}" for pattern in UPSTREAM_PATTERNS
    ]
    assert expected_upstream_sources_for_unit("units/hosts/nested", graph) == [
        f"../../core/{pattern}" for pattern in UPSTREAM_PATTERNS
    ]


def test_extra_source_validation(repo_root: Path, tracked_files: frozenset[str]) -> None:
    assert extra_source_violations(
        "units/homelab", ["../missing-unit/unit.toml"], repo_root, tracked_files
    ) == [
        "extra source matches no tracked file: ../missing-unit/unit.toml -> "
        "units/missing-unit/unit.toml"
    ]
    assert (
        extra_source_violations(
            "units/homelab",
            ["../../mise.toml", "../*/unit.toml", "../*/src/**"],
            repo_root,
            tracked_files,
        )
        == []
    )
    assert (
        extra_source_violations("units/hosts/server", ["./mise.toml"], repo_root, tracked_files)
        == []
    )
    assert (
        extra_source_violations("units/homelab", ["../*/*/shims/**"], repo_root, tracked_files)
        == []
    )
    for source, normalized in (
        ("../gohst/*/state/**", "units/gohst/*/state/**"),
        ("../*/gohst/state/**", "units/*/gohst/state/**"),
    ):
        assert extra_source_violations("units/homelab", [source], repo_root, tracked_files) == [
            f"extra source matches no tracked file: {source} -> {normalized}"
        ]


def test_doc_source_policy(repo_root: Path) -> None:
    assert doc_source_violations("units/homelab", ["README.md", "runbook.md"], [], repo_root) == [
        "unexpected unit doc source without unit opt-in: units/homelab/README.md",
        "unexpected unit doc source without unit opt-in: units/homelab/runbook.md",
    ]
    assert doc_source_violations("units/homelab", ["README.md"], ["README.md"], repo_root) == []
