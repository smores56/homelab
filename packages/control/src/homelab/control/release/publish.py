"""The publish planning commands.

`publish-scope`, `publish-plan` and `publish-inputs` share the committed
Containerfile/payload derivation in `_publish.py` and the image catalog in
`_catalog.py`; the umbrella workflow planner lives in `ci_plan.py`.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import NoReturn

from homelab.control.inventory import _catalog
from homelab.control.inventory._core import (
    ToolError,
    die,
    glob_match,
    require_git_repo_root,
    run_command,
)
from homelab.control.inventory._publish import (
    HOSTS,
    DerivationError,
    PublishScope,
    copy_sources,
    derive_scope,
    machine_tracked,
    workflow_complaints,
)


def _scope_or_die(
    prefix: str,
    repo: Path,
    host: str,
    image_workflow: str = "",
    sysext_workflow: str = "",
) -> PublishScope:
    try:
        return derive_scope(repo, host, image_workflow, sysext_workflow)
    except DerivationError as exc:
        die(prefix, str(exc), 2)


# --- publish-scope -----------------------------------------------------------


def _publish_scope_usage() -> str:
    return (
        "usage: homelab-control publish-scope [--host <host>] [--check|--sets] "
        "[--image-workflow <file>] [--sysext-workflow <file>] [<path>...]"
    )


def _publish_scope_error(message: str, code: int = 2) -> NoReturn:
    raise ToolError(f"{_publish_scope_usage()}\npublish-scope: {message}", code)


def _publish_scope_impl(args: list[str]) -> int:
    host = "server"
    mode = "classify"
    image_workflow = ""
    sysext_workflow = ""
    paths_file = ""
    json_mode = False
    paths: list[str] = []
    index = 0
    while index < len(args):
        arg = args[index]
        if arg == "--host":
            host = args[index + 1] if index + 1 < len(args) else ""
            index += 2
        elif arg == "--check":
            mode = "check"
            index += 1
        elif arg == "--sets":
            mode = "sets"
            index += 1
        elif arg == "--paths":
            paths_file = args[index + 1] if index + 1 < len(args) else ""
            if not paths_file:
                _publish_scope_error("--paths needs a file or -")
            index += 2
        elif arg == "--json":
            json_mode = True
            index += 1
        elif arg == "--image-workflow":
            image_workflow = args[index + 1] if index + 1 < len(args) else ""
            index += 2
        elif arg == "--sysext-workflow":
            sysext_workflow = args[index + 1] if index + 1 < len(args) else ""
            index += 2
        elif arg in ("-h", "--help"):
            print(_publish_scope_usage(), file=sys.stderr)
            return 0
        elif arg == "--":
            paths.extend(args[index + 1 :])
            break
        elif arg.startswith("-"):
            _publish_scope_error(f"unknown option: {arg}")
        else:
            paths.append(arg)
            index += 1

    if host not in HOSTS:
        die("publish-scope", f"unknown host: {host}", 2)
    if paths_file:
        if mode != "classify":
            _publish_scope_error("--paths cannot be combined with --check or --sets")
        if paths:
            _publish_scope_error("--paths takes no positional paths")
    if json_mode and not paths_file:
        _publish_scope_error("--json needs --paths")

    repo = require_git_repo_root("publish-scope")
    scope = _scope_or_die("publish-scope", repo, host, image_workflow, sysext_workflow)

    if paths_file:
        if paths_file == "-":
            text = sys.stdin.read()
        else:
            try:
                text = Path(paths_file).read_text(encoding="utf-8")
            except OSError:
                die("publish-scope", f"cannot read {paths_file}", 2)
        listed = [line for line in text.split("\n") if line]
        if json_mode:
            counts = {"boot": 0, "runtime": 0, "both": 0, "neither": 0}
            rows: list[dict[str, str]] = []
            for path in listed:
                verdict = scope.scope_of(path)
                counts[verdict] += 1
                rows.append({"path": path, "scope": verdict})
            document = {"host": host, "paths": rows, "counts": counts}
            print(json.dumps(document, ensure_ascii=False, separators=(",", ":")))
        else:
            for path in listed:
                print(f"{scope.scope_of(path)}\t{path}")
        return 0

    if mode == "sets":
        for pattern in scope.boot_patterns:
            print(f"boot\t{pattern}")
        for pattern in scope.runtime_patterns:
            print(f"runtime\t{pattern}")
        return 0

    complaints = workflow_complaints(scope)
    status = 0
    for complaint in complaints:
        print(f"publish-scope: {complaint}", file=sys.stderr)
        status = 1

    if paths:
        for path in paths:
            print(f"{scope.scope_of(path)}\t{path}")
        return status

    if mode == "check":
        tracked = machine_tracked(repo)
        if not tracked:
            die("publish-scope", "no tracked path to check", 2)
        counts = {"boot": 0, "runtime": 0, "both": 0, "neither": 0}
        for path in tracked:
            counts[scope.scope_of(path)] += 1
        print(
            "publish-scope: "
            f"{counts['boot']} boot, {counts['runtime']} runtime, {counts['both']} both, "
            f"{counts['neither']} neither ({len(tracked)} tracked paths)"
        )
        return status

    _publish_scope_error("no path to classify")


def publish_scope(args: list[str]) -> int:
    return run_command(_publish_scope_impl, args)


# --- publish-plan ------------------------------------------------------------


def _publish_plan_usage() -> str:
    return (
        "usage: homelab-control publish-plan [--workflow FILE] "
        "[--all | --changed <before> <after> | --path <path>... | --inputs] "
        "[--only base|derived] [--prefix NAME] [--matrix|--github-output]"
    )


def _publish_plan_error(message: str, *, usage: bool = False) -> NoReturn:
    text = (
        f"{_publish_plan_usage()}\npublish-plan: {message}" if usage else f"publish-plan: {message}"
    )
    raise ToolError(text, 2)


PUBLISH_SHARED_INPUTS: tuple[str, ...] = (
    ".dockerignore",
    ".containerignore",
    ".github/workflows/publish-image.yml",
    ".github/workflows/publish.yml",
)


def _publish_plan_rows(repo: Path) -> tuple[list[str], list[str], dict[str, str]]:
    names: list[str] = []
    dockerfiles: list[str] = []
    for name in _catalog.PUBLISH_PLAN_ORDER:
        try:
            dockerfile = _catalog.built_dockerfile(name)
        except KeyError:
            _publish_plan_error(f"the row '{name}' names no built Containerfile")
        if not (repo / dockerfile).is_file():
            _publish_plan_error(f"the row '{name}' builds from {dockerfile}, which is not a file")
        names.append(name)
        dockerfiles.append(dockerfile)
    derives_from: dict[str, str] = {}
    for child, base in _catalog.DERIVES_FROM.items():
        derives_from[_catalog.built_dockerfile(child)] = _catalog.built_dockerfile(base)
    return names, dockerfiles, derives_from


def _plan_row_inputs(
    repo: Path,
    dockerfile: str,
    derives_from: dict[str, str],
) -> list[str]:
    patterns: list[str] = [dockerfile]
    for token in copy_sources(repo / dockerfile, allow_add=True):
        source = token[:-1] if token.endswith("/") else token
        if token.endswith("/") or (repo / source).is_dir():
            patterns.append(f"{source}/**")
        else:
            patterns.append(source)
    base = derives_from.get(dockerfile)
    if base and base != dockerfile:
        patterns.extend(_plan_row_inputs(repo, base, derives_from))
    patterns.extend(PUBLISH_SHARED_INPUTS)
    return patterns


def _commit_exists(repo: Path, rev: str) -> bool:
    proc = subprocess.run(
        ["git", "-C", str(repo), "cat-file", "-e", f"{rev}^{{commit}}"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    return proc.returncode == 0


def _publish_plan_impl(args: list[str]) -> int:
    mode = ""
    before = ""
    after = ""
    paths: list[str] = []
    plan_format = "rows"
    only = ""
    prefix = ""
    index = 0
    while index < len(args):
        arg = args[index]
        if arg == "--all":
            mode = "all"
            index += 1
        elif arg == "--changed":
            if index + 2 >= len(args) or not args[index + 1] or not args[index + 2]:
                _publish_plan_error("--changed needs <before> <after>")
            mode = "changed"
            before = args[index + 1]
            after = args[index + 2]
            index += 3
        elif arg == "--path":
            if index + 1 >= len(args) or not args[index + 1]:
                _publish_plan_error("--path needs a path")
            mode = "paths"
            paths.append(args[index + 1])
            index += 2
        elif arg == "--inputs":
            mode = "inputs"
            index += 1
        elif arg == "--only":
            value = args[index + 1] if index + 1 < len(args) else ""
            if value not in ("base", "derived"):
                _publish_plan_error("--only takes base or derived")
            only = value
            index += 2
        elif arg == "--prefix":
            value = args[index + 1] if index + 1 < len(args) else ""
            if not value:
                _publish_plan_error("--prefix needs a name")
            prefix = value
            index += 2
        elif arg == "--matrix":
            plan_format = "matrix"
            index += 1
        elif arg == "--github-output":
            plan_format = "github"
            index += 1
        elif arg in ("-h", "--help"):
            print(_publish_plan_usage(), file=sys.stderr)
            return 0
        else:
            _publish_plan_error(f"unknown argument {arg} (try --help)")
    if not mode:
        _publish_plan_error("no mode", usage=True)

    repo = require_git_repo_root("publish-plan")
    names, dockerfiles, derives_from = _publish_plan_rows(repo)

    def selected(path: str) -> list[int]:
        indexes: list[int] = []
        for row_index, dockerfile in enumerate(dockerfiles):
            patterns = _plan_row_inputs(repo, dockerfile, derives_from)
            if any(glob_match(path, pattern) for pattern in patterns):
                indexes.append(row_index)
        return indexes

    if mode == "inputs":
        for row_index, name in enumerate(names):
            for pattern in _plan_row_inputs(repo, dockerfiles[row_index], derives_from):
                print(f"{name}\t{pattern}")
        return 0

    chosen: list[int] = []
    if mode == "all":
        chosen.extend(range(len(names)))
    elif mode == "changed":
        if not before or re.fullmatch(r"0+", before) or not _commit_exists(repo, before):
            chosen.extend(range(len(names)))
        else:
            proc = subprocess.run(
                ["git", "-C", str(repo), "diff", "--name-only", "--no-renames", before, after],
                capture_output=True,
                text=True,
                check=False,
            )
            if proc.returncode != 0:
                _publish_plan_error(f"cannot diff {before}..{after}")
            for path in proc.stdout.splitlines():
                if not path:
                    continue
                chosen.extend(selected(path))
    else:
        for path in paths:
            chosen.extend(selected(path))

    unique: list[int] = []
    seen: set[int] = set()
    for row_index in chosen:
        if row_index in seen:
            continue
        seen.add(row_index)
        unique.append(row_index)

    if only:
        kept: list[int] = []
        for row_index in unique:
            is_derived = dockerfiles[row_index] in derives_from
            if (only == "derived" and is_derived) or (only == "base" and not is_derived):
                kept.append(row_index)
        unique = kept

    if plan_format == "rows":
        for row_index in unique:
            print(f"{names[row_index]}\t{dockerfiles[row_index]}")
        return 0

    matrix = json.dumps(
        {
            "include": [
                {"name": names[row_index], "dockerfile": dockerfiles[row_index]}
                for row_index in unique
            ]
        },
        separators=(",", ":"),
    )
    if plan_format == "matrix":
        print(matrix)
        return 0
    label = f"{prefix}_" if prefix else ""
    print(f"{label}matrix={matrix}")
    print(f"{label}count={len(unique)}")
    return 0


def publish_plan(args: list[str]) -> int:
    return run_command(_publish_plan_impl, args)


# --- publish-inputs ----------------------------------------------------------


def _publish_inputs_impl(args: list[str]) -> int:
    del args
    root = require_git_repo_root("check-publish-inputs")
    values = {
        variable: os.environ.get(variable, "")
        for variable in ("NAME", "DOCKERFILE", "CONTEXT", "PIN_PREFIX")
    }

    def fail(message: str) -> int:
        folded = message.replace("\n", " ").replace("\r", " ")
        print(f"::error::{folded}")
        print(f"check-publish-inputs: {folded}", file=sys.stderr)
        return 1

    for variable in ("NAME", "DOCKERFILE", "CONTEXT", "PIN_PREFIX"):
        if not values[variable]:
            return fail(f"{variable} is unset or empty")

    name = values["NAME"]
    if not re.fullmatch(r"[a-z0-9-]+", name):
        return fail(f"name '{name}' does not match ^[a-z0-9-]+$")

    def relative_path(label: str, value: str) -> str | None:
        if not re.fullmatch(r"[A-Za-z0-9._/-]+", value):
            return f"{label} '{value}' is not a relative path"
        if value.startswith("/"):
            return f"{label} '{value}' is absolute"
        if "/../" in f"/{value}/":
            return f"{label} '{value}' escapes the checkout"
        return None

    for label, variable in (
        ("dockerfile", "DOCKERFILE"),
        ("context", "CONTEXT"),
        ("pin_prefix", "PIN_PREFIX"),
    ):
        problem = relative_path(label, values[variable])
        if problem:
            return fail(problem)

    dockerfile = values["DOCKERFILE"]
    context = values["CONTEXT"]
    pin_prefix = values["PIN_PREFIX"]
    if not (root / dockerfile).is_file():
        return fail(f"dockerfile '{dockerfile}' is not a file in the checkout")
    if not (root / context).is_dir():
        return fail(f"context '{context}' is not a directory in the checkout")
    print(
        f"check-publish-inputs: {name} from {dockerfile} (context {context}), "
        f"pinned as {pin_prefix}"
    )
    return 0


def publish_inputs(args: list[str]) -> int:
    return run_command(_publish_inputs_impl, args)


COMMANDS = {
    "publish-plan": publish_plan,
    "publish-scope": publish_scope,
    "publish-inputs": publish_inputs,
}
