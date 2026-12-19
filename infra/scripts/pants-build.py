#!/usr/bin/env python3
"""Generate the Pants shell/bats BUILD graph from the suite table.

`tests/tags.tsv` is the one selector: a row names the paths a suite reads. Pants
needs that relation as a target graph, so one `files` target owns each machine
file the table can name and each row becomes a `test_shell_command` whose
dependencies are the row's files. Its environment is `workspace`: the suites
read the checkout and `.git`, so they stay non-hermetic and never run remotely
or across sessions. Checked-in hermetic targets (`apps/BUILD`,
`infra/lib/python/BUILD` and the state-snapshot spike) use `remote_hermetic`,
a remote environment whose local fallback is the default sandbox, so NativeLink
can execute them when CI enables remote execution and the explicit retry runs
them locally otherwise. The non-host and host bats suites live in the checked-in
`infra/BUILD`, `apps/BUILD`, `docs/BUILD`, `tests/BUILD`, `hosts/BUILD`, and
`hosts/<host>/tests/BUILD` targets, whose file owners and suite targets are
parsed out of those BUILD files so they are excluded here.

Python files under apps/ and infra/lib/python/ are not owned here: the checked-in
`apps/BUILD` and `infra/lib/python/BUILD` targets own them, and a row that names
one depends on the file-level target Pants generates for it. The checked-in
`files` target for the IMAP corpus works the same way.

A machine file no row claims is a dependency of every target, so an unowned path
makes Pants select the full suite -- the same fail-open as `tests/tags.sh` --
instead of falling through to a green run that tested nothing.

A checked-in suite target replaces its row's generated target while it coexists
with this graph: the checked-in BUILD files' `test_shell_command` commands map
each checked-in suite to its checked-in test target for `.pants-suites.tsv`, and
the checked-in file targets are excluded here so no file has two owners.
`CHECKED_IN_TREES` does the same for a tree of checked-in files such as the
vendored bats assertion libraries.

CI generates this file before it asks Pants what a diff selects, and compares
that answer with `tests/tags.sh`; the nightly executes `pants test ::` instead
of the bats runner. `BUILD` is generated and gitignored, and pants.toml
re-includes it: Pants refuses to read a BUILD file its ignore rules drop.
"""

from __future__ import annotations

import argparse
import ast
import fnmatch
import hashlib
import json
import subprocess
import sys
from pathlib import Path, PurePosixPath

# The one tracked file Pants cannot scan: an absolute symlink to
# /usr/share/umbriel/config.toml. A change to it selects nothing in Pants, so
# the generator reports it and CI falls back to the full suite.
SPECIAL = "hosts/laptop/rootfs/etc/umbriel/config.toml"
GENERATED = ("BUILD", ".pants-suites.tsv", ".pants-invisible.tsv")
ALWAYS = "all"
DOMAINS = ("user",)
META = ("none",)

# Python files under these roots are owned by the checked-in Python BUILD files;
# the generated root graph maps a row's path to the checked-in file target.
PYTHON_ROOTS = ("apps/", "infra/lib/python/")

# Checked-in non-Python inputs and the address of the target that owns them.
CHECKED_IN = {
    "tests/fixtures/imap/corpus.json": "tests/fixtures/imap/corpus.json:imap-corpus",
}

# Checked-in directories whose targets own every file below the prefix.
CHECKED_IN_TREES = {
    "tests/vendor/bats/": "tests/vendor:bats-libs",
}

# The checked-in BUILD files for the non-host and host bats graphs own their
# file targets (including themselves) and test targets; parsing them keeps the
# generated root graph's dependency mapping and `.pants-suites.tsv` parity in
# sync with the committed targets without a second path table.
CHECKED_IN_DOMAINS = ("apps", "docs", "infra", "tests")
CHECKED_IN_HOST_BUILDS = (
    "hosts",
    "hosts/server/tests",
    "hosts/edge/tests",
    "hosts/laptop/tests",
    "hosts/tang/tests",
)

# Which checked-in Python target generator owns each package: package directory
# -> (BUILD directory, source target, test target, test-utils targets by name).
PYTHON_PACKAGES: dict[str, tuple[str, str, str, dict[str, str]]] = {
    "apps/agent_egress": (
        "apps",
        "agent-egress",
        "agent-egress-tests",
        {"agent_egress_fixtures.py": "agent-egress-utils"},
    ),
    "apps/agent_media": (
        "apps",
        "agent-media",
        "agent-media-tests",
        {
            "sidecar_fixture.py": "agent-media-utils",
            "fake_immich.py": "agent-media-utils",
        },
    ),
    "apps/_shared": (
        "apps",
        "shared",
        "shared-tests",
        {"__init__.py": "shared-utils", "proxy_contract.py": "shared-utils"},
    ),
    "apps/tinyfish_proxy": (
        "apps",
        "tinyfish-proxy",
        "tinyfish-proxy-tests",
        {"__init__.py": "tinyfish-proxy-utils"},
    ),
    "infra/lib/python/data_plane": (
        "infra/lib/python",
        "data-plane",
        "data-plane-tests",
        {"conftest.py": "data-plane-conftest", "caldav_fake.py": "data-plane-caldav-fake"},
    ),
    "infra/lib/python/recovery": (
        "infra/lib/python",
        "recovery",
        "recovery-tests",
        {},
    ),
}


def git_paths(root: Path) -> list[str]:
    out = subprocess.run(
        ["git", "-C", str(root), "ls-files", "--cached", "--others", "--exclude-standard"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    return [p for p in out if p and p not in GENERATED]


def matches(path: str, patterns: tuple[str, ...] | list[str]) -> bool:
    # Shell `case` and fnmatch both let `*` cross `/`, and tests/tags.bats keeps
    # the table to the syntax all three matchers share.
    return any(fnmatch.fnmatchcase(path, pattern) for pattern in patterns)


def quoted(value: str) -> str:
    # A BUILD file is Python source; JSON's string escaping is Python's for the
    # paths in this tree and keeps the generated file readable.
    return json.dumps(value)


def files_target(path: str) -> str:
    return "f_" + hashlib.sha1(path.encode()).hexdigest()[:12]


def checked_in_targets(root: Path) -> tuple[dict[str, str], dict[str, str]]:
    """Map checked-in file owners and suite targets from the CHECKED-IN BUILD files."""
    owners: dict[str, str] = {}
    suites: dict[str, str] = {}
    build_dirs = (*CHECKED_IN_DOMAINS, *CHECKED_IN_HOST_BUILDS)
    for build_dir in build_dirs:
        build_file = root / build_dir / "BUILD"
        if not build_file.is_file():
            continue
        tree = ast.parse(build_file.read_text(), filename=str(build_file))
        for node in tree.body:
            if not (isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)):
                continue
            call = node.value
            if not isinstance(call.func, ast.Name):
                continue
            kwargs: dict[str, object] = {}
            if call.func.id in ("files", "shell_source"):
                for keyword in call.keywords:
                    if keyword.arg in ("name", "sources", "source", "command"):
                        kwargs[keyword.arg] = ast.literal_eval(keyword.value)
                name = kwargs.get("name")
                if not isinstance(name, str):
                    continue
                sources: list[str] = []
                if call.func.id == "files":
                    value = kwargs.get("sources")
                    if isinstance(value, str):
                        sources = [value]
                    elif isinstance(value, list):
                        sources = [item for item in value if isinstance(item, str)]
                else:
                    value = kwargs.get("source")
                    if isinstance(value, str):
                        sources = [value]
                for source in sources:
                    if any(ch in source for ch in "*?["):
                        continue
                    owners[(PurePosixPath(build_dir) / source).as_posix()] = f"{build_dir}:{name}"
            elif call.func.id == "test_shell_command":
                for keyword in call.keywords:
                    if keyword.arg in ("name", "command"):
                        kwargs[keyword.arg] = ast.literal_eval(keyword.value)
                name = kwargs.get("name")
                command = kwargs.get("command")
                if not isinstance(name, str) or not isinstance(command, str):
                    continue
                parts = command.split()
                if len(parts) == 2 and parts[0] == "tests/bats-target.sh":
                    suites[parts[1]] = f"{build_dir}:{name}"
    return owners, suites


def python_target(path: str) -> str | None:
    """The generated file-level address of a checked-in Python target's file."""
    if not path.endswith(".py"):
        return None
    for prefix, (build_dir, source_target, test_target, utils) in PYTHON_PACKAGES.items():
        if not path.startswith(prefix + "/"):
            continue
        rel = path[len(prefix) + 1 :]
        if rel.startswith("tests/"):
            name = rel[len("tests/") :]
            if name in utils:
                target = utils[name]
            elif name.startswith("test_"):
                target = test_target
            else:
                return None
        else:
            target = source_target
        depth = len(PurePosixPath(path).parent.relative_to(build_dir).parts)
        return f"{path}:{'../' * depth}{target}"
    return None


REMOTE_PLATFORM_PROPERTIES = [
    "OSFamily=linux",
    "cpu_count=4",
    "memory_kb=8388608",
    "disk_kb=52428800",
    "container-image=",
]


def remote_environment(name: str, fallback: str) -> list[str]:
    props = json.dumps(REMOTE_PLATFORM_PROPERTIES)
    return [
        "remote_environment(",
        f"    name={quoted(name)},",
        '    platform="linux_x86_64",',
        f"    fallback_environment={quoted(fallback)},",
        f"    extra_platform_properties={props},",
        ")",
    ]


def build_test(
    name: str, command: str, deps: list[str], timeout: int, tools: list[str]
) -> list[str]:
    dep_text = "".join(f'        "{dep}",\n' for dep in deps)
    return [
        "test_shell_command(",
        f"    name={quoted(name)},",
        f"    command={quoted(command)},",
        '    environment="workspace",',
        f"    tools={json.dumps(tools)},",
        '    extra_env_vars=["PATH", "HOME", "TMPDIR"],',
        f"    timeout={timeout},",
        "    execution_dependencies=[",
        dep_text.rstrip("\n"),
        "    ],",
        ")",
        "",
    ]


def suite_command(suite: str) -> str:
    # tests/bats-target.sh runs bats and feeds its JUnit report to tests/skips.sh;
    # a target that ran without the skip check would turn a skip green.
    return f"tests/bats-target.sh {suite}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent.parent)
    args = parser.parse_args()
    root = args.root.resolve()
    tags = root / "tests/tags.tsv"

    all_paths = git_paths(root)
    checked_in = {p: target for p, target in CHECKED_IN.items() if (root / p).is_file()}
    for prefix, target in CHECKED_IN_TREES.items():
        for path in all_paths:
            if path.startswith(prefix) and (root / path).is_file():
                checked_in[path] = target
    checked_in_owners, checked_in_suites = checked_in_targets(root)
    for path, target in checked_in_owners.items():
        checked_in.setdefault(path, target)
    machine = [
        p
        for p in all_paths
        if not p.startswith(tuple(f"{d}/" for d in DOMAINS))
        and p != SPECIAL
        and p not in checked_in
        and not (p.startswith(PYTHON_ROOTS) and p.endswith(".py"))
        and (root / p).is_file()
    ]
    python_paths = [
        p
        for p in all_paths
        if p.startswith(PYTHON_ROOTS) and p.endswith(".py") and (root / p).is_file()
    ]

    rows: list[tuple[str, list[str]]] = []
    all_patterns: list[str] = []
    claimed_patterns: list[tuple[str, list[str]]] = []
    for line in tags.read_text().splitlines():
        if not line or line.startswith("#"):
            continue
        tag, _, pattern_text = line.partition("\t")
        patterns = pattern_text.split()
        if tag == ALWAYS:
            all_patterns = patterns
        else:
            claimed_patterns.append((tag, patterns))
        if tag not in DOMAINS + META + (ALWAYS,):
            rows.append((tag, patterns))

    if not all_patterns:
        raise SystemExit("tags: the table has no all row")

    owned = machine + python_paths + list(checked_in)
    claimed = [p for p in owned if any(matches(p, pats) for _, pats in claimed_patterns)]
    unowned = [p for p in machine + list(checked_in) if p not in claimed]
    for path in unowned:
        print(f"pants-build: unowned path selects every suite: {path}", file=sys.stderr)

    by_path = {path: files_target(path) for path in machine}
    if len(set(by_path.values())) != len(by_path):
        raise SystemExit("pants-build: file target name collision")

    def dependency(path: str) -> str:
        if path in by_path:
            return ":" + by_path[path]
        if path in checked_in:
            return "//" + checked_in[path]
        target = python_target(path)
        if target is None:
            raise SystemExit(f"pants-build: no checked-in Pants target owns {path}")
        return "//" + target

    lines = [
        'experimental_workspace_environment(name="workspace")',
        "",
        "# Pants remote execution is opt-in per invocation (`--remote-execution`);",
        "# the fallbacks keep local, fork and retry runs on the same targets.",
        *remote_environment("remote_hermetic", "__local__"),
        "",
        "# Generated by infra/scripts/pants-build.py; do not edit by hand.",
        "# tests/tags.tsv is the source; CI regenerates this before selecting.",
        "",
    ]
    for path, name in by_path.items():
        lines.append(f"files(name={quoted(name)}, sources=[{quoted(path)}])")
    lines.append("")

    seen_suites: set[str] = set()
    seen_targets: set[str] = set()
    suites_map: list[tuple[str, str]] = []
    for tag, patterns in rows:
        bats = [p for p in patterns if p.endswith(".bats")]
        if len(bats) != 1:
            raise SystemExit(f"pants-build: row {tag} must name exactly one suite")
        suite = bats[0]
        if suite in seen_suites:
            raise SystemExit(f"pants-build: suite named twice: {suite}")
        if suite in checked_in_suites:
            if not (root / suite).is_file():
                raise SystemExit(f"pants-build: row {tag} names an untracked suite: {suite}")
            seen_suites.add(suite)
            suites_map.append((checked_in_suites[suite], suite))
            continue
        if suite in checked_in:
            domain = suite.split("/", 1)[0]
            if domain not in CHECKED_IN_DOMAINS:
                raise SystemExit(f"pants-build: no checked-in owner for suite: {suite}")
            name = "bats-" + "".join(c if c.isalnum() else "-" for c in tag).strip("-")
            seen_suites.add(suite)
            suites_map.append((f"{domain}:{name}", suite))
            continue
        if suite not in by_path:
            raise SystemExit(f"pants-build: row {tag} names an untracked suite: {suite}")
        seen_suites.add(suite)
        name = "bats-" + "".join(c if c.isalnum() else "-" for c in tag).strip("-")
        if name in seen_targets:
            raise SystemExit(f"pants-build: target named twice: {name}")
        seen_targets.add(name)
        selected = tuple(patterns) + tuple(all_patterns)
        deps: list[str] = []
        for path in owned:
            if matches(path, selected):
                dep = dependency(path)
                if dep not in deps:
                    deps.append(dep)
        for path in unowned:
            dep = dependency(path)
            if dep not in deps:
                deps.append(dep)
        lines.extend(build_test(name, suite_command(suite), deps, 1200, ["bats"]))
        suites_map.append((f"//:{name}", suite))

    (root / "BUILD").write_text("\n".join(lines).rstrip("\n") + "\n")
    (root / ".pants-suites.tsv").write_text(
        "".join(f"{target}\t{suite}\n" for target, suite in suites_map)
    )
    invisible = [SPECIAL] if SPECIAL in all_paths else []
    (root / ".pants-invisible.tsv").write_text("".join(f"{p}\n" for p in invisible))
    print(
        f"pants-build: {len(machine)} files, {len(rows)} suites, "
        f"{len(unowned)} unowned, {len(invisible)} invisible",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
