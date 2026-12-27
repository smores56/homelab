"""Static assertion for the PR secret boundary."""

from __future__ import annotations

import re
import sys
from collections.abc import Callable
from pathlib import Path

from homelab.control.inventory._checks import git_toplevel

EXEMPT = ".github/workflows/tofu-plan-pr.yml"
ALLOWED = frozenset(
    {
        "CLOUDFLARE_PLAN_API_TOKEN",
        "R2_STATE_READONLY_ACCESS_KEY_ID",
        "R2_STATE_READONLY_SECRET_ACCESS_KEY",
        "TAILSCALE_PLAN_OAUTH_CLIENT_ID",
        "TAILSCALE_PLAN_OAUTH_CLIENT_SECRET",
    }
)
GUARDS = (
    "fork-only",
    "ci-change-owner-only",
    "exec-refused",
    "json-config-refused",
    "provider-allowlist",
    "read-only-credentials",
    "read-only-probe",
)
SECRET = re.compile(r"(?<![/A-Za-z0-9_$])secrets\.([A-Za-z0-9_]+)")
WRITE_CREDENTIALS = re.compile(
    r"secrets\.(?:CLOUDFLARE_API_TOKEN|R2_STATE_ACCESS_KEY_ID|R2_STATE_SECRET_ACCESS_KEY)\b"
)
PULL_REQUEST_TARGET = re.compile(r"^[ \t]*pull_request_target[ \t]*:", re.MULTILINE)
PULL_REQUEST = re.compile(r"^[ \t]*pull_request(?:_[a-z]+)?[ \t]*:", re.MULTILINE)
LOCAL_REF = re.compile(r"uses:[ \t]+\./([A-Za-z0-9_./-]+)")


def _workflow_files(root: Path) -> list[Path]:
    workflows = root / ".github" / "workflows"
    if not workflows.is_dir():
        return []
    return [*sorted(workflows.glob("*.yml")), *sorted(workflows.glob("*.yaml"))]


def _action_files(root: Path) -> list[Path]:
    actions = root / ".github" / "actions"
    if not actions.is_dir():
        return []
    return [
        *sorted(actions.rglob("action.yml")),
        *sorted(actions.rglob("action.yaml")),
    ]


def _resolve_local(root: Path, reference: str) -> Path | None:
    target = root / reference
    if target.is_file():
        return target
    if target.is_dir():
        for name in ("action.yml", "action.yaml"):
            candidate = target / name
            if candidate.is_file():
                return candidate
    return None


def _command(args: list[str]) -> int:
    del args
    root = git_toplevel()
    if root is None:
        return 1
    workflows = _workflow_files(root)
    if not workflows:
        print("no workflow files under .github/workflows")
        return 0
    status = 0
    for path in workflows:
        relative = path.relative_to(root).as_posix()
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        if PULL_REQUEST_TARGET.search(text):
            print(
                f"{relative}: pull_request_target runs with base-repo secrets; forbidden",
                file=sys.stderr,
            )
            status = 1

    reachable: set[str] = set()
    queue: list[str] = []
    for path in workflows:
        relative = path.relative_to(root).as_posix()
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        if PULL_REQUEST.search(text) is None:
            continue
        if relative not in reachable:
            reachable.add(relative)
            queue.append(relative)

    while queue:
        relative = queue.pop(0)
        path = root / relative
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        for reference in LOCAL_REF.findall(text):
            resolved = _resolve_local(root, reference)
            if resolved is None:
                kind = "workflow" if reference.startswith(".github/workflows/") else "action"
                print(
                    f"{reference}: a pull_request workflow uses a local {kind} that is not here",
                    file=sys.stderr,
                )
                status = 1
                continue
            target_relative = resolved.relative_to(root).as_posix()
            if target_relative not in reachable:
                reachable.add(target_relative)
                queue.append(target_relative)

    for relative in sorted(reachable):
        path = root / relative
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        secrets: set[str] = set()
        for line in text.split("\n"):
            secrets.update(SECRET.findall(line))
        for secret in sorted(secrets):
            if secret in {"GITHUB_TOKEN", "github_token"}:
                continue
            if relative == EXEMPT and secret in ALLOWED:
                continue
            print(
                f"{relative}: pull_request workflow references secrets.{secret}",
                file=sys.stderr,
            )
            status = 1

    exempt = root / EXEMPT
    if exempt.is_file():
        try:
            text = exempt.read_text(encoding="utf-8")
        except OSError:
            text = ""
        lines = text.split("\n")
        for name in GUARDS:
            marker = re.compile(rf"^[ \t]*# guard: {re.escape(name)}$")
            if not any(marker.match(line) for line in lines):
                print(f"{EXEMPT}: missing guard '{name}'", file=sys.stderr)
                status = 1
        if WRITE_CREDENTIALS.search(text):
            print(
                f"{EXEMPT}: the pre-merge plan may hold only the read-only credentials",
                file=sys.stderr,
            )
            status = 1

    if status != 0:
        print(
            "PR workflows must not reach any secret except the read-only GITHUB_TOKEN, "
            "the read-only tofu plan pair and the plan's read-only Tailscale OAuth client",
            file=sys.stderr,
        )
        return 1
    print(
        "no pull_request workflow references secrets beyond GITHUB_TOKEN, the read-only "
        "plan pair and the plan's read-only Tailscale OAuth client"
    )
    return 0


COMMANDS: dict[str, Callable[[list[str]], int]] = {"check-pr-secret-boundary": _command}
