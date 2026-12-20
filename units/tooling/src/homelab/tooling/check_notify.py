"""Hold the notify plane to its declaration."""

from __future__ import annotations

import fnmatch
import os
import re
import sys
from collections.abc import Callable
from pathlib import Path

from homelab.tooling._checks import Checker, resolve_repo, tree_files
from homelab.tooling._tsv import tsv_rows

RETIRED = re.compile(
    r"deploy\.ping_url|deploy-ping-url\.yaml|healthchecks\.yaml|restic-ping-url"
    r"|apps-ping-url|FLEET_PING_URL"
)
CALL_SHELL = re.compile(r"notify_ping[ \t]+([a-z0-9][a-z0-9._-]*)")
CALL_PYTHON = re.compile(r"notify_ping\([ \t]*[\"']([a-z0-9][a-z0-9._-]*)[\"']")
CALL_CLI = re.compile(r"notify-ping[ \t]+([a-z0-9][a-z0-9._-]*)")
CALL_PATTERNS = (CALL_SHELL, CALL_PYTHON, CALL_CLI)
COMMENT_LINE = re.compile(r"^[ \t\v\f\r]*#")
TRACKED_SUFFIX = re.compile(r"/[^/]*\.(sh|yml|md|tsv|in|json)$")


def _call_names(line: str) -> set[str]:
    names: set[str] = set()
    for pattern in CALL_PATTERNS:
        names.update(pattern.findall(line))
    return names


def _line_references_check(line: str, name: str) -> bool:
    escaped = re.escape(name)
    patterns = (
        rf"notify_ping[ \t]+{escaped}(?![a-z0-9._-])",
        rf"notify_ping\([ \t]*[\"']{escaped}[\"']",
        rf"notify-ping[ \t]+{escaped}(?![a-z0-9._-])",
    )
    return any(re.search(pattern, line) for pattern in patterns)


def _tracked_files(repo: Path) -> list[Path]:
    paths: list[Path] = []
    for path in tree_files(repo):
        relative = "/" + path.relative_to(repo).as_posix()
        if TRACKED_SUFFIX.search(relative) or relative == "/Containerfile":
            paths.append(path)
    return sorted(paths, key=lambda item: item.relative_to(repo).as_posix())


def _scan_call_sites(repo: Path) -> list[tuple[str, str]]:
    hits: set[tuple[str, str]] = set()
    for path in tree_files(repo):
        relative_path = path.relative_to(repo)
        suffix = path.suffix
        if suffix in {".sh", ".yml", ".yaml"}:
            include = True
        elif suffix == ".py":
            include = "tests" not in relative_path.parts
        else:
            include = False
        if not include:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        relative = relative_path.as_posix()
        for line in text.split("\n"):
            for name in _call_names(line):
                hits.add((relative, name))
    return sorted(hits)


def _command(args: list[str]) -> int:
    repo = resolve_repo()
    index = 0
    while index < len(args):
        argument = args[index]
        if argument == "--repo":
            if index + 1 >= len(args):
                print("--repo needs a directory", file=sys.stderr)
                return 2
            candidate = Path(args[index + 1])
            if not candidate.is_dir():
                print(f"{candidate}: no such directory", file=sys.stderr)
                return 2
            repo = candidate.resolve()
            index += 2
        elif argument in {"-h", "--help"}:
            print("Hold the notify plane to its declaration.")
            print("usage: check-notify [--repo DIR]")
            return 0
        else:
            print("usage: check-notify [--repo DIR]", file=sys.stderr)
            return 2

    checker = Checker()
    declaration = repo / "units/platform/state/notify/checks.tsv"
    document = "notifications.yaml"

    if not declaration.is_file() or not os.access(declaration, os.R_OK):
        checker.fail("the declaration exists", f"{declaration} is missing")
        print(f"{checker.checks} checks, {checker.problems} problems")
        return 1

    declared: dict[str, str] = {}
    rows, error = tsv_rows(declaration, 5, 5)
    if error is not None:
        print(error, file=sys.stderr)
        checker.fail(
            "the declaration parses",
            f"{declaration} has a row without its five columns",
        )
    for row in rows:
        fields = row.split("\t")
        name, period, grace, delivery, pingers = fields
        if not name:
            continue
        if not pingers:
            checker.fail("the declaration parses", f"{name} has no pinger column")
            continue
        if name in declared:
            checker.fail("the declaration parses", f"{name} is declared twice")
            continue
        declared[name] = pingers
        if re.fullmatch(r"[0-9]+[smhd]", period) is None:
            checker.fail(
                "the declaration parses",
                f"{name} has period '{period}', not a duration like 5m",
            )
        if re.fullmatch(r"[0-9]+[smhd]", grace) is None:
            checker.fail(
                "the declaration parses",
                f"{name} has grace '{grace}', not a duration like 15m",
            )
        if ",email," not in f",{delivery},":
            checker.fail(
                "every check has a second transport",
                f"{name} delivers to '{delivery}' and not email",
            )
        channels = delivery.split(",") if delivery else []
        for channel in channels:
            if channel not in {"email", "pushover:high", "pushover:emergency"}:
                checker.fail(
                    "the declaration parses",
                    f"{name} names an unknown integration '{channel}'",
                )
    if declared:
        checker.ok(f"the declaration parses: {len(declared)} check(s)")

    before = checker.problems
    for relative, name in _scan_call_sites(repo):
        if name not in declared:
            checker.fail(
                "every pinger names a declared check",
                f"{relative} calls notify_ping {name}, which {declaration} does not declare",
            )
    if checker.problems == before:
        checker.ok("every pinger names a declared check")

    before = checker.problems
    hosts_dir = repo / "units/platform/state/hosts.d"
    env_files = sorted(hosts_dir.glob("*.env")) if hosts_dir.is_dir() else []
    for env_file in env_files:
        try:
            text = env_file.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for line in text.split("\n"):
            if not line.startswith("PLANE_PING_KEY="):
                continue
            name = line[len("PLANE_PING_KEY=") :]
            if name not in declared:
                checker.fail(
                    "every host pages a declared check",
                    f"PLANE_PING_KEY={name}, which {declaration} does not declare",
                )
    if checker.problems == before:
        checker.ok("every host pages a declared check")

    before = checker.problems
    for name, pingers in declared.items():
        for pinger in pingers.split():
            target = repo / pinger
            if not target.exists():
                checker.fail(
                    "every declared check has a pinger",
                    f"{name} names {pinger}, which does not exist",
                )
            elif fnmatch.fnmatchcase(pinger, "units/platform/state/hosts.d/*.env"):
                try:
                    lines = target.read_text(encoding="utf-8", errors="ignore").split("\n")
                except OSError:
                    lines = []
                if f"PLANE_PING_KEY={name}" not in lines:
                    checker.fail(
                        "every declared check has a pinger",
                        f"{pinger} does not set PLANE_PING_KEY={name}",
                    )
            else:
                try:
                    text = target.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    text = ""
                referenced = any(
                    not COMMENT_LINE.match(line) and _line_references_check(line, name)
                    for line in text.split("\n")
                )
                if not referenced:
                    checker.fail(
                        "every declared check has a pinger",
                        f"{pinger} never calls notify_ping {name}",
                    )
    if checker.problems == before:
        checker.ok("every declared check has a pinger that names it")

    before = checker.problems
    for path in _tracked_files(repo):
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        relative = path.relative_to(repo).as_posix()
        for line in text.split("\n"):
            match = RETIRED.search(line)
            if match is not None:
                checker.fail(
                    "no retired identifier survives",
                    f"{relative} still names {match.group(0)}",
                )
    if checker.problems == before:
        checker.ok("no retired identifier survives")

    before = checker.problems
    for relative in (
        "units/secrets/state/index.json",
        "units/hosts/server/state/rootfs/usr/share/homelab/secrets.manifest",
        "docs/secrets.md",
    ):
        target = repo / relative
        if not target.exists():
            checker.fail("the document is declared", f"{relative} does not exist")
            continue
        try:
            text = target.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            text = ""
        if document not in text:
            checker.fail("the document is declared", f"{relative} never names {document}")
    if checker.problems == before:
        checker.ok("the document is declared in every staging file")

    return checker.summary()


COMMANDS: dict[str, Callable[[list[str]], int]] = {"check-notify": _command}
