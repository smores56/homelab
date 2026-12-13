#!/usr/bin/env python3
"""Generate the Pants BUILD graph from the suite table.

`tests/tags.tsv` is the one selector: a row names the paths a suite reads. Pants
needs that relation as a target graph, so one `files` target owns each machine
file and each row becomes a workspace `test_shell_command` whose dependencies
are the row's files. Workspace execution is deliberate: the suites read the
checkout and `.git`, so a sandboxed target could not see them, and a cached
result for such a test could not be trusted.

A file no row claims is a dependency of every target, so an unowned path makes
Pants select the full suite -- the same fail-open as `tests/tags.sh` -- instead
of falling through to a green run that tested nothing.

CI generates this file before it asks Pants what a diff selects, and compares
that answer with `tests/tags.sh`; the nightly executes `pants test ::` instead
of the bats runner. `BUILD` is generated and gitignored, and pants.toml
re-includes it: Pants refuses to read a BUILD file its ignore rules drop.
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import subprocess
import sys
from pathlib import Path

# The one tracked file Pants cannot scan: an absolute symlink to
# /usr/share/umbriel/config.toml. A change to it selects nothing in Pants, so
# the generator reports it and CI falls back to the full suite.
SPECIAL = "hosts/laptop/rootfs/etc/umbriel/config.toml"
GENERATED = ("BUILD", ".pants-suites.tsv", ".pants-invisible.tsv")
ALWAYS = "all"
DOMAINS = ("user",)
META = ("none",)

# pytest may import any Python file, and the selector runs every pytest
# directory when a path is outside the known package roots. The target is
# therefore conservative: any app tree, library tree, Python file, or pytest
# config selects it.
PY_PATTERNS = (
    "*.py",
    "apps/*",
    "infra/lib/python/*",
    "tests/fixtures/*",
    "pyproject.toml",
    "uv.lock",
    ".python-version",
    "pytest.ini",
    "tox.ini",
    "setup.cfg",
)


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


def build_test(
    name: str, command: str, deps: list[str], timeout: int, tools: list[str]
) -> list[str]:
    dep_text = "".join(f'        ":{dep}",\n' for dep in deps)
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
    # The bats runner's JUnit report is the skip budget's input; a target that
    # ran its suite without feeding tests/skips.sh would turn a skip green.
    return (
        "d=$(mktemp -d); "
        f'bats --report-formatter junit -o "$d" {suite}; rc=$?; '
        f'tests/skips.sh "$d/report.xml" {suite} || rc=1; '
        'rm -rf "$d"; exit $rc'
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent.parent)
    args = parser.parse_args()
    root = args.root.resolve()
    tags = root / "tests/tags.tsv"

    all_paths = git_paths(root)
    machine = [
        p
        for p in all_paths
        if not p.startswith(tuple(f"{d}/" for d in DOMAINS))
        and p != SPECIAL
        and (root / p).is_file()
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

    claimed = [p for p in machine if any(matches(p, pats) for _, pats in claimed_patterns)]
    unowned = [p for p in machine if p not in claimed]
    for path in unowned:
        print(f"pants-build: unowned path selects every suite: {path}", file=sys.stderr)

    by_path = {path: files_target(path) for path in machine}
    if len(set(by_path.values())) != len(by_path):
        raise SystemExit("pants-build: file target name collision")

    lines = [
        'experimental_workspace_environment(name="workspace")',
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
        if suite not in by_path:
            raise SystemExit(f"pants-build: row {tag} names an untracked suite: {suite}")
        seen_suites.add(suite)
        name = "bats-" + "".join(c if c.isalnum() else "-" for c in tag).strip("-")
        if name in seen_targets:
            raise SystemExit(f"pants-build: target named twice: {name}")
        seen_targets.add(name)
        deps = [by_path[p] for p in machine if matches(p, tuple(patterns) + tuple(all_patterns))]
        deps += [by_path[p] for p in unowned]
        lines.extend(build_test(name, suite_command(suite), deps, 1200, ["bats"]))
        suites_map.append((f"//:{name}", suite))

    py_deps = [by_path[p] for p in machine if matches(p, PY_PATTERNS)]
    lines.extend(
        build_test(
            "pytest",
            'for d in $(tests/pytest-dirs.sh --all); do uv run --frozen python -m pytest -q "$d" || exit 1; done',
            py_deps,
            1800,
            ["uv"],
        )
    )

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
