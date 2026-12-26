"""Plans and result validation for the umbrella publish and check workflows.

The publish planner turns one push/dispatch/schedule into the matrices the
reusable build workflows consume. It derives host and application image inputs
from the same change-impact catalog and Containerfile COPY sources the rest of
homelab-tooling uses, resolves each affected host's moving base stream to its
digest once in the plan job, and orders base images before derived images.

The check planner turns the diff and mise's affected-task output into the
conditional matrices and applicability flags the check workflow's children
read. The aggregator validates the required `check` job's view of those
results: plan failure, any child failure/cancellation, or an unexpected skip
fails; a skipped child is accepted only when the plan marked it inapplicable.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tomllib
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, NoReturn

from homelab.tooling import _catalog, publish
from homelab.tooling import change_impact as impact
from homelab.tooling._core import (
    ToolError,
    glob_match,
    require_git_repo_root,
    run_command,
)
from homelab.tooling._publish import HOSTS, host_base_image
from homelab.tooling.scope import filter_affected_tasks, load_unit_scopes

DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")
TASK_NAME = re.compile(r"^//[A-Za-z0-9_.:/-]+$")

ALWAYS_ON_CHILDREN = (
    "format",
    "lint-ruff",
    "ty",
    "lint-shell",
    "actionlint",
    "action-pins",
    "pr-secret-boundary",
    "change-impact",
    "guards",
)
CONDITIONAL_CHILDREN = {
    "tests": "tests_count",
    "user-tests": "user_tests_count",
    "user-locked": "user",
    "user-apply-linux": "user",
    "tofu-plan": "tofu",
}
VALID_RESULTS = frozenset({"success", "failure", "cancelled", "skipped"})


@dataclass(frozen=True)
class ImageRow:
    name: str
    dockerfile: str
    pin_prefix: str
    platforms: str
    input_patterns: tuple[str, ...]
    derived: bool


@dataclass(frozen=True)
class LayerRow:
    host: str
    layer: str
    manifest_path: str
    source_root: str
    sources: frozenset[str]
    closure: bool = False
    packages_path: str = ""
    sibling_packages: tuple[str, ...] = ()


def _die(prefix: str, message: str, code: int = 2) -> NoReturn:
    raise ToolError(f"{prefix}: {message}", code)


def _ordered_unique(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result


def _matrix(rows: Sequence[dict[str, str]]) -> str:
    return json.dumps({"include": list(rows)}, separators=(",", ":"))


# --- publish planning --------------------------------------------------------


def _image_rows(repo: Path) -> list[ImageRow]:
    rows: list[ImageRow] = []
    for name in _catalog.PUBLISH_PLAN_ORDER:
        try:
            dockerfile = _catalog.built_dockerfile(name)
        except KeyError:
            _die("plan-publish", f"the catalog row '{name}' names no built Containerfile")
        if not (repo / dockerfile).is_file():
            _die("plan-publish", f"the row '{name}' builds from {dockerfile}, which is not here")
        rows.append(
            ImageRow(
                name=name,
                dockerfile=dockerfile,
                pin_prefix=dockerfile,
                platforms="",
                input_patterns=tuple(publish._plan_row_inputs(repo, dockerfile, {})),
                derived=False,
            )
        )
    return rows


def _layer_rows(repo: Path) -> list[LayerRow]:
    rows: list[LayerRow] = []
    for manifest in impact.load_layer_manifests(repo):
        manifest_path = repo / manifest.path
        source_root = manifest_path.parent.relative_to(repo).as_posix()
        try:
            data = tomllib.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError) as exc:
            _die("plan-publish", f"cannot read layer manifest {manifest.path}: {exc}")
        source_raw = data.get("source_dir", ".") if isinstance(data, dict) else "."
        if isinstance(source_raw, str):
            candidate = (manifest_path.parent / source_raw).resolve()
            try:
                source_root = candidate.relative_to(repo.resolve()).as_posix()
            except ValueError:
                _die(
                    "plan-publish",
                    f"{manifest.path}: source_dir escapes the repository: {source_raw}",
                )
        sources = {manifest.path, *manifest.sources}
        rows.append(
            LayerRow(
                host=manifest.host,
                layer=manifest.name,
                manifest_path=manifest.path,
                source_root=source_root,
                sources=frozenset(sources),
                closure=manifest.closure,
                packages_path=manifest.packages,
            )
        )
    # A closure layer's payload resolves the dependency closure of every
    # sibling layer's package table, so a sibling packages.txt change must
    # rebuild it too.
    rows = [
        replace(
            row,
            sibling_packages=tuple(
                other.packages_path
                for other in rows
                if other.host == row.host
                and other.layer != row.layer
                and other.packages_path
            ),
        )
        if row.closure
        else row
        for row in rows
    ]
    host_order = {host: index for index, host in enumerate(HOSTS)}
    rows.sort(key=lambda row: (host_order.get(row.host, len(HOSTS)), row.host, row.layer))
    return rows


def _layer_affected(row: LayerRow, path: str) -> bool:
    if path == row.manifest_path or path in row.sources:
        return True
    if path in row.sibling_packages:
        return True
    if row.source_root and (path == row.source_root or path.startswith(row.source_root + "/")):
        return True
    if path.startswith("units/platform/state/sysext/"):
        return True
    if path == f"units/hosts/{row.host}/state/sysext/layers.toml":
        return True
    for prefix in (
        f"units/hosts/{row.host}/image/",
        f"units/hosts/{row.host}/state/systemd/",
        "units/platform/state/systemd/",
    ):
        if path.startswith(prefix):
            return True
    if path in {
        f"units/hosts/{row.host}/state/pins.env",
        "units/platform/state/pins.env",
        ".github/workflows/publish-sysext.yml",
        ".github/workflows/publish.yml",
    }:
        return True
    return False


def _host_base_image(repo: Path, host: str) -> str:
    if host not in HOSTS:
        _die("plan-publish", f"unknown host: {host}")
    try:
        return host_base_image(repo, host)
    except Exception as exc:
        _die("plan-publish", str(exc))


def _resolve_base_digest(base: str) -> str:
    try:
        proc = subprocess.run(
            ["skopeo", "inspect", "--format", "{{.Digest}}", f"docker://{base}"],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        _die("plan-publish", f"cannot resolve the base digest of {base}: {exc}")
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()
        _die("plan-publish", f"cannot resolve the base digest of {base}: {detail}")
    digest = proc.stdout.strip()
    if DIGEST.fullmatch(digest) is None:
        _die("plan-publish", f"cannot resolve the base digest of {base}: {digest or 'empty'}")
    return digest


def _parse_base_overrides(values: Sequence[str]) -> dict[str, str]:
    overrides: dict[str, str] = {}
    for item in values:
        host, sep, digest = item.partition("=")
        if not sep or host not in HOSTS:
            _die("plan-publish", f"--base-digest takes HOST=sha256:... (got {item!r})")
        if DIGEST.fullmatch(digest) is None:
            _die("plan-publish", f"invalid base digest for {host}: {digest!r}")
        overrides[host] = digest
    return overrides


def _read_paths_file(path: str, prefix: str) -> list[str]:
    if path == "-":
        text = sys.stdin.read()
    else:
        try:
            text = Path(path).read_text(encoding="utf-8")
        except OSError as exc:
            _die(prefix, f"cannot read {path}: {exc}")
    return [line for line in text.splitlines() if line]


def _diff_paths(repo: Path, before: str, after: str) -> list[str] | None:
    if not before or re.fullmatch(r"0+", before):
        return None
    exists = subprocess.run(
        ["git", "-C", str(repo), "cat-file", "-e", f"{before}^{{commit}}"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    if exists.returncode != 0:
        return None
    proc = subprocess.run(
        ["git", "-C", str(repo), "diff", "--no-renames", "--name-only", before, after],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        _die("plan-publish", f"cannot diff {before}..{after}: {proc.stderr.strip()}")
    return [line for line in proc.stdout.splitlines() if line]


def _base_digest_map(
    repo: Path,
    hosts: Sequence[str],
    overrides: dict[str, str],
) -> dict[str, str]:
    digests: dict[str, str] = {}
    for host in hosts:
        if host in overrides:
            digests[host] = overrides[host]
            continue
        base = _host_base_image(repo, host)
        digests[host] = _resolve_base_digest(base)
    return digests


def _publish_plan_impl(args: list[str]) -> int:
    mode = ""
    before = ""
    after = ""
    paths: list[str] = []
    base_overrides_raw: list[str] = []
    output_format = "rows"
    index = 0
    while index < len(args):
        arg = args[index]
        if arg in ("--all", "--schedule"):
            if mode:
                _die("plan-publish", "choose one of --all, --schedule, --changed or --path")
            mode = arg[2:]
            index += 1
        elif arg == "--changed":
            if index + 2 >= len(args) or not args[index + 1] or not args[index + 2]:
                _die("plan-publish", "--changed needs <before> <after>")
            if mode:
                _die("plan-publish", "choose one selection mode")
            mode = "changed"
            before, after = args[index + 1], args[index + 2]
            index += 3
        elif arg == "--path":
            if index + 1 >= len(args) or not args[index + 1]:
                _die("plan-publish", "--path needs a path")
            if mode and mode != "paths":
                _die("plan-publish", "choose one selection mode")
            mode = "paths"
            paths.append(args[index + 1])
            index += 2
        elif arg == "--paths":
            if index + 1 >= len(args) or not args[index + 1]:
                _die("plan-publish", "--paths needs a file or -")
            if mode and mode != "paths":
                _die("plan-publish", "choose one selection mode")
            mode = "paths"
            paths.extend(_read_paths_file(args[index + 1], "plan-publish"))
            index += 2
        elif arg == "--base-digest":
            if index + 1 >= len(args) or not args[index + 1]:
                _die("plan-publish", "--base-digest needs HOST=sha256:...")
            base_overrides_raw.append(args[index + 1])
            index += 2
        elif arg == "--github-output":
            output_format = "github"
            index += 1
        elif arg == "--json":
            output_format = "json"
            index += 1
        elif arg in ("-h", "--help"):
            print(
                "usage: homelab-tooling plan-publish "
                "[--all|--schedule|--changed BEFORE AFTER|--path PATH|--paths FILE] "
                "[--base-digest HOST=sha256:...]... [--github-output|--json]",
                file=sys.stderr,
            )
            return 0
        else:
            _die("plan-publish", f"unknown argument {arg} (try --help)")
    if not mode:
        _die("plan-publish", "no selection mode (try --help)", 2)

    repo = require_git_repo_root("plan-publish")
    overrides = _parse_base_overrides(base_overrides_raw)

    all_artifacts = mode in ("all", "schedule")
    if mode == "changed":
        diffed = _diff_paths(repo, before, after)
        if diffed is None:
            # A first push or an unknown predecessor has no usable range: build
            # everything rather than leaving an artifact stale.
            all_artifacts = True
            paths = []
        else:
            paths = diffed
    elif mode == "all":
        paths = []
    elif mode == "schedule":
        paths = []

    rows = _image_rows(repo)
    layers = _layer_rows(repo)

    if mode == "schedule":
        selected_images: list[ImageRow] = []
        selected_layers = layers
        hosts: list[str] = []
    else:
        if all_artifacts:
            selected_images = rows
            selected_layers = layers
            hosts = list(HOSTS)
        else:
            selected_images = [
                row
                for row in rows
                if any(
                    glob_match(path, pattern) for path in paths for pattern in row.input_patterns
                )
            ]
            selected_layers = [
                row for row in layers if any(_layer_affected(row, path) for path in paths)
            ]
            report = impact.build_report(repo, paths)
            artifacts = set(report.affected_artifacts)
            hosts = [host for host in HOSTS if f"{host}-image" in artifacts]

    digest_map = _base_digest_map(repo, hosts, overrides)
    base_rows = [
        {
            "name": row.name,
            "dockerfile": row.dockerfile,
            "pin_prefix": row.pin_prefix,
            "platforms": row.platforms,
        }
        for row in selected_images
        if not row.derived
    ]
    derived_rows = [
        {
            "name": row.name,
            "dockerfile": row.dockerfile,
            "pin_prefix": row.pin_prefix,
            "platforms": row.platforms,
        }
        for row in selected_images
        if row.derived
    ]
    sysext_rows = [{"host": row.host, "layer": row.layer} for row in selected_layers]
    host_rows = [{"image": host, "base_digest": digest_map[host]} for host in hosts]

    plan = {
        "base": base_rows,
        "derived": derived_rows,
        "sysext": sysext_rows,
        "hosts": host_rows,
    }
    counts = {key: len(value) for key, value in plan.items()}
    if output_format == "json":
        print(json.dumps({**plan, "counts": counts}, separators=(",", ":")))
        return 0
    if output_format == "github":
        print(f"base_matrix={_matrix(base_rows)}")
        print(f"base_count={len(base_rows)}")
        print(f"derived_matrix={_matrix(derived_rows)}")
        print(f"derived_count={len(derived_rows)}")
        print(f"sysext_matrix={_matrix(sysext_rows)}")
        print(f"sysext_count={len(sysext_rows)}")
        print(f"host_matrix={_matrix(host_rows)}")
        print(f"host_count={len(host_rows)}")
        return 0
    for row in base_rows:
        print(f"base\t{row['name']}\t{row['dockerfile']}")
    for row in derived_rows:
        print(f"derived\t{row['name']}\t{row['dockerfile']}")
    for row in sysext_rows:
        print(f"sysext\t{row['host']}\t{row['layer']}")
    for row in host_rows:
        print(f"host\t{row['image']}\t{row['base_digest']}")
    return 0


def plan_publish(args: list[str]) -> int:
    return run_command(_publish_plan_impl, args)


# --- check planning ----------------------------------------------------------


def _validated_tasks(payload: Any, repo: Path, scope: str) -> list[str]:
    try:
        raw = filter_affected_tasks(payload, repo, scope)
    except ValueError as exc:
        _die("plan-check", str(exc))
    tasks: list[str] = []
    for task in raw:
        if not isinstance(task, str) or TASK_NAME.fullmatch(task) is None:
            _die("plan-check", f"invalid affected task name: {task!r}")
        tasks.append(task)
    return sorted(set(tasks))


def _user_path_selected(path: str, user_roots: Sequence[str]) -> bool:
    if any(path == root or path.startswith(root + "/") for root in user_roots):
        return True
    if re.match(r"^units/hosts/[^/]+/state/dotfiles/", path):
        return True
    if path.startswith("units/homelab/"):
        return True
    return path in {
        "pyproject.toml",
        "uv.lock",
        "mise.toml",
        "units/mise.toml",
        "units/tasks.toml",
        "units/ruff.toml",
        ".github/workflows/check.yml",
    }


def _check_plan_impl(args: list[str]) -> int:
    changed_file = ""
    affected_file = ""
    event = ""
    github_output = False
    json_output = False
    index = 0
    while index < len(args):
        arg = args[index]
        if arg == "--changed-file":
            changed_file = args[index + 1] if index + 1 < len(args) else ""
            if not changed_file:
                _die("plan-check", "--changed-file needs a file or -")
            index += 2
        elif arg == "--affected-json":
            affected_file = args[index + 1] if index + 1 < len(args) else ""
            if not affected_file:
                _die("plan-check", "--affected-json needs a file or -")
            index += 2
        elif arg == "--event":
            event = args[index + 1] if index + 1 < len(args) else ""
            index += 2
        elif arg == "--github-output":
            github_output = True
            index += 1
        elif arg == "--json":
            json_output = True
            index += 1
        elif arg in ("-h", "--help"):
            print(
                "usage: homelab-tooling plan-check --changed-file FILE "
                "--affected-json FILE [--event EVENT] [--github-output|--json]",
                file=sys.stderr,
            )
            return 0
        else:
            _die("plan-check", f"unknown argument {arg} (try --help)")
    if not changed_file:
        _die("plan-check", "--changed-file is required")
    if not affected_file:
        _die("plan-check", "--affected-json is required")

    repo = require_git_repo_root("plan-check")
    paths = _read_paths_file(changed_file, "plan-check")
    try:
        if affected_file == "-":
            payload = json.load(sys.stdin)
        else:
            payload = json.loads(Path(affected_file).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        _die("plan-check", f"cannot read affected JSON: {exc}")
    if not isinstance(payload, dict):
        _die("plan-check", "affected payload must be an object")
    machine_tasks = _validated_tasks(payload, repo, "machine")
    user_tasks = _validated_tasks(payload, repo, "user")
    try:
        scopes = load_unit_scopes(repo)
    except (OSError, ValueError) as exc:
        _die("plan-check", str(exc))
    user_roots = sorted(root for root, scope in scopes.items() if scope == "user")
    user = any(_user_path_selected(path, user_roots) for path in paths) or bool(user_tasks)
    tofu = event == "pull_request"
    tests_matrix = _matrix([{"task": task} for task in machine_tasks])
    user_tests_matrix = _matrix([{"task": task} for task in user_tasks])
    plan = {
        "user": user,
        "tests": machine_tasks,
        "user_tests": user_tasks,
        "tofu": tofu,
        "changed_count": len(paths),
    }
    if json_output:
        print(json.dumps(plan, separators=(",", ":")))
        return 0
    if github_output:
        print(f"user={'true' if user else 'false'}")
        print(f"tests_count={len(machine_tasks)}")
        print(f"tests_matrix={tests_matrix}")
        print(f"user_tests_count={len(user_tasks)}")
        print(f"user_tests_matrix={user_tests_matrix}")
        print(f"tofu={'true' if tofu else 'false'}")
        print(f"changed_count={len(paths)}")
        return 0
    print(
        f"check plan: {len(paths)} changed path(s), {len(machine_tasks)} machine test(s), "
        f"{len(user_tasks)} user test(s), user lane={'yes' if user else 'no'}, "
        f"tofu plan={'yes' if tofu else 'no'}"
    )
    return 0


def plan_check(args: list[str]) -> int:
    return run_command(_check_plan_impl, args)


# --- aggregator result validation -------------------------------------------


def _parse_pairs(values: Sequence[str], label: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for value in values:
        key, sep, content = value.partition("=")
        if not sep or not key:
            _die("aggregate-check", f"{label} takes NAME=VALUE (got {value!r})")
        if key in result:
            _die("aggregate-check", f"duplicate {label} for {key}")
        result[key] = content
    return result


def _conditional_applicable(key: str, value: str) -> bool:
    if key in ("tests_count", "user_tests_count"):
        try:
            count = int(value)
        except ValueError:
            _die("aggregate-check", f"plan value {key} is not an integer: {value!r}")
        if count < 0:
            _die("aggregate-check", f"plan value {key} is negative: {value!r}")
        return count != 0
    if key in ("user", "tofu"):
        if value not in ("true", "false"):
            _die("aggregate-check", f"plan value {key} is not true/false: {value!r}")
        return value == "true"
    _die("aggregate-check", f"unknown plan value: {key}")


def _aggregate_check_impl(args: list[str]) -> int:
    plan_result = ""
    plan_values_raw: list[str] = []
    results_raw: list[str] = []
    index = 0
    while index < len(args):
        arg = args[index]
        if arg == "--plan-result":
            plan_result = args[index + 1] if index + 1 < len(args) else ""
            index += 2
        elif arg == "--plan-value":
            if index + 1 >= len(args):
                _die("aggregate-check", "--plan-value needs NAME=VALUE")
            plan_values_raw.append(args[index + 1])
            index += 2
        elif arg == "--result":
            if index + 1 >= len(args):
                _die("aggregate-check", "--result needs NAME=RESULT")
            results_raw.append(args[index + 1])
            index += 2
        elif arg in ("-h", "--help"):
            print(
                "usage: homelab-tooling aggregate-check --plan-result RESULT "
                "[--plan-value KEY=VALUE]... --result CHILD=RESULT...",
                file=sys.stderr,
            )
            return 0
        else:
            _die("aggregate-check", f"unknown argument {arg} (try --help)")
    if not plan_result:
        _die("aggregate-check", "--plan-result is required")
    plan_values = _parse_pairs(plan_values_raw, "--plan-value")
    results = _parse_pairs(results_raw, "--result")
    errors: list[str] = []
    if plan_result != "success":
        errors.append(f"plan reported {plan_result}")
    else:
        required_plan = {"tests_count", "user_tests_count", "user", "tofu"}
        missing_plan = sorted(required_plan - set(plan_values))
        if missing_plan:
            errors.append("plan values missing: " + ", ".join(missing_plan))
        for key in required_plan & set(plan_values):
            if key in ("tests_count", "user_tests_count"):
                _conditional_applicable(key, plan_values[key])
            elif plan_values[key] not in ("true", "false"):
                errors.append(f"plan value {key} is not true/false: {plan_values[key]!r}")
        for child in ALWAYS_ON_CHILDREN:
            if child not in results:
                errors.append(f"result missing for {child}")
                continue
            result = results[child]
            if result not in VALID_RESULTS:
                errors.append(f"{child} reported unknown result {result!r}")
            elif result != "success":
                errors.append(f"always-on child {child} reported {result}")
        for child, plan_key in CONDITIONAL_CHILDREN.items():
            if child not in results:
                errors.append(f"result missing for {child}")
                continue
            result = results[child]
            if result not in VALID_RESULTS:
                errors.append(f"{child} reported unknown result {result!r}")
                continue
            if result in ("failure", "cancelled"):
                errors.append(f"child {child} reported {result}")
                continue
            key_value = plan_values.get(plan_key, "")
            if key_value == "":
                if result == "skipped":
                    errors.append(f"child {child} was skipped without a plan value")
                continue
            applicable = _conditional_applicable(plan_key, key_value)
            if result == "skipped" and applicable:
                errors.append(f"child {child} was skipped although plan marked it applicable")
            elif result == "success" and not applicable:
                errors.append(f"child {child} succeeded although plan marked it not applicable")
        for key in results:
            if key not in ALWAYS_ON_CHILDREN and key not in CONDITIONAL_CHILDREN:
                errors.append(f"unknown child result: {key}")
    if errors:
        for error in errors:
            print(f"aggregate-check: {error}", file=sys.stderr)
        return 1
    print(
        "aggregate-check: plan succeeded and every applicable child passed "
        f"({len(ALWAYS_ON_CHILDREN)} always-on, "
        f"{len(CONDITIONAL_CHILDREN)} conditional)"
    )
    return 0


def aggregate_check(args: list[str]) -> int:
    return run_command(_aggregate_check_impl, args)


COMMANDS: dict[str, Callable[[list[str]], int]] = {
    "aggregate-check": aggregate_check,
    "plan-check": plan_check,
    "plan-publish": plan_publish,
}
