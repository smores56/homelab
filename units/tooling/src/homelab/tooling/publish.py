"""The publish and classifier commands.

`publish-scope`, `classify-push`, `publish-plan`, `publish-inputs` and
`reboot-report` share the one Containerfile/payload derivation in `_publish.py`
and the one image catalog in `_catalog.py`.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import NoReturn

from homelab.tooling import _catalog
from homelab.tooling._core import (
    ToolError,
    die,
    glob_match,
    require_git_repo_root,
    run_command,
)
from homelab.tooling._publish import (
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
        "usage: homelab-tooling publish-scope [--host <host>] [--check|--sets] "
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


# --- classify-push -----------------------------------------------------------


def _classify_push_impl(args: list[str]) -> int:
    del args
    event = os.environ.get("GITHUB_EVENT_NAME", "")
    host = os.environ.get("HOST", "")
    artifact = os.environ.get("ARTIFACT", "")
    before = os.environ.get("BEFORE", "")
    sha = os.environ.get("SHA", "")

    image = False
    sysext = False

    def by_artifact() -> None:
        nonlocal image, sysext
        if artifact == "image":
            image = True
        elif artifact == "sysext":
            sysext = True
        elif artifact == "both":
            image = True
            sysext = True
        else:
            die("classify-push", f"unknown artifact: {artifact}", 2)

    def commit_exists(repo: Path, rev: str) -> bool:
        proc = subprocess.run(
            ["git", "-C", str(repo), "cat-file", "-e", f"{rev}^{{commit}}"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        return proc.returncode == 0

    if event != "push":
        print(
            f"::notice::classify-push: a {event or 'unknown event'} publishes the artifact it names",
            file=sys.stderr,
        )
        by_artifact()
    else:
        if not host:
            die("classify-push", "HOST is unset", 2)
        if not sha:
            die("classify-push", "SHA is unset", 2)
        repo = require_git_repo_root("classify-push")
        if not before or re.fullmatch(r"0+", before) or not commit_exists(repo, before):
            proc = subprocess.run(
                ["git", "-C", str(repo), "merge-base", "origin/main", sha],
                capture_output=True,
                text=True,
                check=False,
            )
            before = proc.stdout.strip() if proc.returncode == 0 else ""
        if not before or before == sha:
            print(
                "::notice::classify-push: no usable push range; publishing both artifacts",
                file=sys.stderr,
            )
            image = True
            sysext = True
        else:
            proc = subprocess.run(
                ["git", "-C", str(repo), "diff", "--no-renames", "--name-only", before, sha],
                capture_output=True,
                text=True,
                check=False,
            )
            if proc.returncode != 0:
                die("classify-push", f"cannot diff {before}..{sha}", 2)
            paths = [line for line in proc.stdout.splitlines() if line]
            try:
                scope = derive_scope(repo, host)
            except DerivationError as exc:
                print(f"publish-scope: {exc}", file=sys.stderr)
                die("classify-push", f"the classifier failed for {before}..{sha}", 2)
            counts = {"boot": 0, "runtime": 0, "both": 0, "neither": 0}
            for path in paths:
                counts[scope.scope_of(path)] += 1
            image = (counts["boot"] + counts["both"]) > 0
            sysext = (counts["runtime"] + counts["both"]) > 0

    image_value = "true" if image else "false"
    sysext_value = "true" if sysext else "false"
    output = f"image={image_value}\nsysext={sysext_value}\n"
    github_output = os.environ.get("GITHUB_OUTPUT", "")
    if github_output:
        with open(github_output, "a", encoding="utf-8") as handle:
            handle.write(output)
    else:
        sys.stdout.write(output)
    return 0


def classify_push(args: list[str]) -> int:
    return run_command(_classify_push_impl, args)


# --- publish-plan ------------------------------------------------------------


def _publish_plan_usage() -> str:
    return (
        "usage: homelab-tooling publish-plan [--workflow FILE] "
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
    ".github/actions/sign-image/**",
    ".github/workflows/publish-image.yml",
    ".github/workflows/publish-images.yml",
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


# --- reboot-report -----------------------------------------------------------


def _reboot_usage() -> str:
    return (
        "usage: homelab-tooling reboot-report [--ensure-issue] --since <YYYY-MM-DD> "
        "[--host <host>]... [--restarts <file>] [--json]"
    )


def _reboot_error(message: str, *, usage: bool = False, code: int = 2) -> NoReturn:
    text = f"{_reboot_usage()}\nreboot-report: {message}" if usage else f"reboot-report: {message}"
    raise ToolError(text, code)


@dataclass(frozen=True)
class _ReportRow:
    week: str
    date: str
    host: str
    sha: str
    boot: tuple[str, ...]
    runtime: tuple[str, ...]
    display: str
    restart: str
    url: str
    published: str


def _week_of(day: str) -> str:
    parsed = date.fromisoformat(day)
    monday = parsed - timedelta(days=parsed.weekday())
    return monday.isoformat()


def _parse_bootc_publish_job(repo: Path) -> str:
    workflow = repo / ".github/workflows/publish-bootc.yml"
    try:
        lines = workflow.read_text(encoding="utf-8").splitlines()
    except OSError:
        return "publish"
    in_job = False
    for line in lines:
        if re.match(r"^  publish:", line):
            in_job = True
            continue
        if in_job and re.match(r"^    name:", line):
            value = re.sub(r"^    name:[ ]*", "", line).strip()
            return value or "publish"
        if in_job and re.match(r"^  [A-Za-z0-9_-]+:", line):
            break
    return "publish"


def _gh_capture(args: list[str], failure: str) -> str:
    proc = subprocess.run(
        ["gh", *args],
        stdout=subprocess.PIPE,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        _reboot_error(failure)
    return proc.stdout


def _reboot_report_impl(args: list[str]) -> int:
    mode = "report"
    since = ""
    json_mode = False
    restarts_file = ""
    hosts: list[str] = []
    index = 0
    while index < len(args):
        arg = args[index]
        if arg == "--since":
            if index + 1 >= len(args) or not args[index + 1]:
                _reboot_error("--since needs a date", usage=True)
            since = args[index + 1]
            index += 2
        elif arg == "--host":
            value = args[index + 1] if index + 1 < len(args) else ""
            if value not in HOSTS:
                _reboot_error(f"unknown host: {value}", usage=True)
            hosts.append(value)
            index += 2
        elif arg == "--ensure-issue":
            mode = "issue"
            index += 1
        elif arg == "--restarts":
            if index + 1 >= len(args) or not args[index + 1]:
                _reboot_error("--restarts needs a file", usage=True)
            restarts_file = args[index + 1]
            index += 2
        elif arg == "--json":
            json_mode = True
            index += 1
        elif arg in ("-h", "--help"):
            print(_reboot_usage(), file=sys.stderr)
            return 0
        else:
            _reboot_error(f"unknown argument: {arg}", usage=True)
    if not since:
        _reboot_error("--since is required", usage=True)
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", since):
        _reboot_error(f"--since takes a YYYY-MM-DD date, got: {since}")
    today = datetime.now(UTC).date().isoformat()
    if since > today:
        _reboot_error(f"--since is in the future: {since} (today is {today})")
    if restarts_file and len(hosts) != 1:
        _reboot_error("--restarts names one host; pass --host with it")
    if json_mode and mode == "issue":
        _reboot_error("--json and --ensure-issue are exclusive", usage=True)
    if not hosts:
        hosts = list(HOSTS)
    if shutil.which("gh") is None:
        _reboot_error("gh is required")
    repo = require_git_repo_root("reboot-report")
    publish_job = _parse_bootc_publish_job(repo)

    restarts: list[tuple[str, str]] = []
    if restarts_file:
        try:
            raw = Path(restarts_file).read_text(encoding="utf-8")
        except OSError:
            _reboot_error(f"cannot read {restarts_file}")
        for line in sorted(raw.splitlines()):
            parts = line.split("\t")
            if not parts or not re.match(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T", parts[0]):
                continue
            if len(parts) >= 2 and parts[1] in ("soft", "full"):
                restarts.append((parts[0], parts[1]))

    def restart_for(stamp: str) -> str:
        for entry_stamp, what in restarts:
            if entry_stamp < stamp:
                continue
            return what
        return "unknown"

    def git_capture(arguments: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", "-C", str(repo), *arguments],
            capture_output=True,
            text=True,
            check=False,
        )

    rows: list[_ReportRow] = []
    publishes = 0
    offenders = 0
    scope_cache: dict[str, PublishScope | DerivationError] = {}
    limit = 500

    for host in hosts:
        workflow = f"publish-{host}-image.yml"
        list_text = _gh_capture(
            [
                "run",
                "list",
                "--workflow",
                workflow,
                "--branch",
                "main",
                "--limit",
                str(limit),
                "--json",
                "attempt,conclusion,createdAt,databaseId,event,headSha,url",
            ],
            f"gh run list failed for {workflow}",
        )
        try:
            run_list = json.loads(list_text)
        except json.JSONDecodeError:
            _reboot_error(f"gh run list failed for {workflow}")
        if not isinstance(run_list, list):
            _reboot_error(f"gh run list failed for {workflow}")
        if len(run_list) >= limit:
            print(
                f"reboot-report: {workflow} returned the {limit}-run limit; older runs are not read",
                file=sys.stderr,
            )
        selected_runs = [
            run
            for run in run_list
            if isinstance(run, dict)
            and run.get("event") in ("push", "workflow_dispatch")
            and run.get("conclusion") == "success"
            and str(run.get("createdAt", ""))[:10] >= since
        ]
        selected_runs.sort(
            key=lambda run: (
                str(run.get("headSha", "")),
                run.get("attempt") if isinstance(run.get("attempt"), int) else 0,
            )
        )
        seen_sha: set[str] = set()
        for run in selected_runs:
            run_id = run.get("databaseId")
            sha = str(run.get("headSha", ""))
            if sha in seen_sha:
                continue
            jobs_text = _gh_capture(
                ["run", "view", str(run_id), "--json", "jobs"],
                f"gh run view failed for {run_id}",
            )
            try:
                parsed_jobs = json.loads(jobs_text)
            except json.JSONDecodeError:
                _reboot_error(f"gh run view failed for {run_id}")
            jobs = parsed_jobs.get("jobs", []) if isinstance(parsed_jobs, dict) else []
            conclusion = "missing"
            for job in jobs if isinstance(jobs, list) else []:
                if not isinstance(job, dict):
                    continue
                name = str(job.get("name", ""))
                key = re.sub(r"^[^/]* / ", "", name)
                if key in (publish_job, "publish"):
                    conclusion = job.get("conclusion") or "missing"
                    break
            if conclusion in ("skipped", "missing"):
                continue
            seen_sha.add(sha)
            publishes += 1
            boot: tuple[str, ...] = ()
            runtime: tuple[str, ...] = ()
            display = "unknown"
            parent = git_capture(["rev-parse", "--verify", "--quiet", f"{sha}^1"])
            before = parent.stdout.strip() if parent.returncode == 0 else ""
            if not before:
                base = git_capture(["merge-base", "origin/main", sha])
                before = base.stdout.strip() if base.returncode == 0 else ""
            if before:
                diff = git_capture(["diff", "--no-renames", "--name-only", before, sha])
                if diff.returncode != 0:
                    _reboot_error(f"git diff failed for {sha}")
                paths = [line for line in diff.stdout.splitlines() if line]
                scope = scope_cache.get(host)
                if scope is None:
                    try:
                        scope = derive_scope(repo, host)
                    except DerivationError as exc:
                        scope = exc
                    scope_cache[host] = scope
                if isinstance(scope, DerivationError):
                    print(f"publish-scope: {scope}", file=sys.stderr)
                    _reboot_error(f"the classifier failed for {sha}")
                boot_rows = [path for path in paths if scope.scope_of(path) in ("boot", "both")]
                runtime_rows = [
                    path for path in paths if scope.scope_of(path) in ("runtime", "both")
                ]
                boot = tuple(boot_rows)
                runtime = tuple(runtime_rows)
                if not boot:
                    display = "-"
                    offenders += 1
                else:
                    display = ", ".join(boot[:3])
                    if len(boot) > 3:
                        display += f" (+{len(boot) - 3} more)"
            created = str(run.get("createdAt", ""))
            created_date = created[:10]
            try:
                week = _week_of(created_date)
            except ValueError:
                _reboot_error(f"cannot resolve the week of {created_date}")
            rows.append(
                _ReportRow(
                    week=week,
                    date=created_date,
                    host=host,
                    sha=sha,
                    boot=boot,
                    runtime=runtime,
                    display=display,
                    restart=restart_for(created),
                    url=str(run.get("url", "")),
                    published=created,
                )
            )

    summary = f"reboot-report: {publishes} publish(es), {offenders} with no boot path"
    if json_mode:
        document = [
            {
                "week": row.week,
                "date": row.date,
                "host": row.host,
                "sha": row.sha,
                "boot": list(row.boot),
                "runtime": list(row.runtime),
                "restart": row.restart,
                "url": row.url,
                "published": row.published,
            }
            for row in sorted(rows, key=lambda item: (item.date, item.host, item.sha))
        ]
        print(json.dumps(document, indent=2))
        print(summary, file=sys.stderr)
    else:
        print("commit\tdate\thost\tboot path\trestart\trun")
        for row in sorted(rows, key=lambda item: (item.date, item.host, item.sha)):
            print(f"{row.sha[:8]}\t{row.date}\t{row.host}\t{row.display}\t{row.restart}\t{row.url}")
        print(summary)

    if mode == "issue":
        try:
            since_monday = _week_of(since)
            this_monday = _week_of(today)
        except ValueError:
            _reboot_error(f"cannot resolve the week of {since}")
        actor = _gh_capture(
            ["api", "user", "--jq", ".login"],
            "cannot resolve the token's actor",
        ).strip()
        issues_text = _gh_capture(
            [
                "issue",
                "list",
                "--state",
                "open",
                "--limit",
                "200",
                "--search",
                "in:title Reboot budget image published with no boot path",
                "--json",
                "number,title,author",
            ],
            "cannot list issues",
        )
        try:
            issues = json.loads(issues_text)
        except json.JSONDecodeError:
            _reboot_error("cannot list issues")
        issue_of: dict[str, str] = {}
        title_prefix = "Reboot budget: image published with no boot path (week of "
        for issue in issues if isinstance(issues, list) else []:
            if not isinstance(issue, dict):
                continue
            author = issue.get("author")
            login = author.get("login") if isinstance(author, dict) else None
            title = str(issue.get("title", ""))
            if login != actor:
                continue
            if not (title.startswith(title_prefix) and title.endswith(")")):
                continue
            week_key = title[len(title_prefix) : -1]
            issue_of[week_key] = str(issue.get("number"))
        week = since_monday
        while True:
            total = sum(1 for row in rows if row.week == week)
            bare_rows = [row for row in rows if row.week == week and row.display == "-"]
            title = f"Reboot budget: image published with no boot path (week of {week})"
            number = issue_of.get(week)
            if bare_rows:
                body = (
                    f"The weekly report found {len(bare_rows)} bootc image publish(es) "
                    f"in the week of {week} that changed no boot path, so each moved the "
                    ":latest tag and could reboot a host for a change that cannot affect "
                    "what boots.\n\n"
                    "| commit | date | host | boot path | run |\n"
                    "| --- | --- | --- | --- | --- |\n"
                    + "".join(
                        f"| `{row.sha[:8]}` | {row.date} | {row.host} | - | {row.url} |\n"
                        for row in bare_rows
                    )
                    + f"\n{total - len(bare_rows)} of the {total} publish(es) that week "
                    "changed a boot path and are not listed.\n\n"
                    "A publish with no boot path is a dispatch, which bypasses "
                    ".github/workflows/classify-push.yml, or a run from before it. "
                    "This issue is closed by the first run whose window covers the week "
                    "with no offender.\n"
                )
                handle = tempfile.NamedTemporaryFile(
                    "w",
                    encoding="utf-8",
                    suffix=".md",
                    prefix="reboot-report-",
                    delete=False,
                )
                body_path = handle.name
                try:
                    handle.write(body)
                    handle.close()
                    if number:
                        proc = subprocess.run(
                            ["gh", "issue", "edit", number, "--body-file", body_path],
                            check=False,
                        )
                        if proc.returncode != 0:
                            _reboot_error(f"cannot update #{number}")
                    else:
                        proc = subprocess.run(
                            [
                                "gh",
                                "issue",
                                "create",
                                "--title",
                                title,
                                "--body-file",
                                body_path,
                            ],
                            check=False,
                        )
                        if proc.returncode != 0:
                            _reboot_error(f"cannot file {week}")
                finally:
                    Path(body_path).unlink(missing_ok=True)
            elif number and total > 0:
                covered = not (week < since) or week == this_monday
                if covered:
                    proc = subprocess.run(
                        [
                            "gh",
                            "issue",
                            "close",
                            number,
                            "--comment",
                            f"No publish in the week of {week} lacked a boot path; "
                            "the report closes this.",
                        ],
                        check=False,
                    )
                    if proc.returncode != 0:
                        _reboot_error(f"cannot close #{number}")
            if week == this_monday:
                break
            week = (date.fromisoformat(week) + timedelta(days=7)).isoformat()
    return 0


def reboot_report(args: list[str]) -> int:
    return run_command(_reboot_report_impl, args)


COMMANDS = {
    "classify-push": classify_push,
    "publish-plan": publish_plan,
    "publish-scope": publish_scope,
    "publish-inputs": publish_inputs,
    "reboot-report": reboot_report,
}
