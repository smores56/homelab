"""Static assertion for the PR secret boundary."""

from __future__ import annotations

import re
import sys
from collections.abc import Callable
from pathlib import Path

from homelab.tooling._checks import git_toplevel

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
LOCAL_WORKFLOW = re.compile(r"uses:[ \t]+\./(\.github/workflows/[A-Za-z0-9_.-]+\.ya?ml)")


def _workflow_files(root: Path) -> list[Path]:
    workflows = root / ".github" / "workflows"
    if not workflows.is_dir():
        return []
    return [*sorted(workflows.glob("*.yml")), *sorted(workflows.glob("*.yaml"))]


def _command(args: list[str]) -> int:
    del args
    root = git_toplevel()
    if root is None:
        return 1
    files = _workflow_files(root)
    if not files:
        print("no workflow files under .github/workflows")
        return 0
    status = 0
    for path in files:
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
    for path in files:
        relative = path.relative_to(root).as_posix()
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        if PULL_REQUEST.search(text) is None:
            continue
        reachable.add(relative)
        reachable.update(LOCAL_WORKFLOW.findall(text))

    for relative in sorted(reachable):
        path = root / relative
        if not path.is_file():
            print(
                f"{relative}: a pull_request workflow uses a local workflow that is not here",
                file=sys.stderr,
            )
            status = 1
            continue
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
