"""Report a unit's outcome to the healthchecks check that watches it."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from collections.abc import Callable

from homelab.boot_helper.notify import notify_document, notify_ping, notify_url


def _command(args: list[str]) -> int:
    mode = "fail"
    rest = list(args)
    if rest and rest[0] == "--ok":
        mode = "ok"
        rest = rest[1:]
    elif rest and rest[0] == "--fail":
        mode = "fail"
        rest = rest[1:]
    if len(rest) != 1:
        print("usage: deploy-page [--ok|--fail] <unit>", file=sys.stderr)
        return 2
    unit = rest[0]

    key = os.environ.get("DEPLOY_PING_KEY", "")
    if not key:
        print(f"deploy-page: no DEPLOY_PING_KEY; not paging {unit}", file=sys.stderr)
        return 0
    systemctl_bin = os.environ.get("DEPLOY_SYSTEMCTL_BIN") or "systemctl"
    document = notify_document()
    if notify_url(key, document) is None:
        print(
            f"deploy-page: no '{key}' url in {document}; not paging {unit}",
            file=sys.stderr,
        )
        return 0

    try:
        descriptor, body = tempfile.mkstemp(prefix="deploy-page-", text=True)
    except OSError:
        return 1
    os.close(descriptor)
    try:
        os.chmod(body, 0o600)
        if mode == "ok":
            with open(body, "w", encoding="utf-8") as handle:
                handle.write(f"{unit} ok\n")
            return notify_ping(key, "success", body=body, prog="deploy-page")
        output = ""
        try:
            status = subprocess.run(
                [systemctl_bin, "status", "--no-pager", "--lines=20", unit],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                errors="replace",
                check=False,
            )
            output = status.stdout or ""
        except OSError:
            output = ""
        with open(body, "w", encoding="utf-8") as handle:
            handle.write(f"{unit} failed\n\n")
            handle.write(output)
        return notify_ping(key, "fail", body=body, prog="deploy-page")
    finally:
        try:
            os.unlink(body)
        except OSError:
            pass


COMMANDS: dict[str, Callable[[list[str]], int]] = {"deploy-page": _command}
