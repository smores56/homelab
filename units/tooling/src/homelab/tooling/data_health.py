"""Probe the data plane on a clock and page when it is not serving."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from collections.abc import Callable

from homelab.tooling.notify import notify_ping


def _zpool_health() -> str:
    try:
        proc = subprocess.run(
            ["zpool", "list", "-H", "-o", "health", "tank"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            errors="replace",
            check=False,
        )
    except OSError:
        return ""
    if proc.returncode != 0:
        return ""
    return (proc.stdout or "").rstrip("\n")


def _command(args: list[str]) -> int:
    del args
    problems: list[str] = []
    health = _zpool_health()
    if health != "ONLINE":
        problems.append(f"zpool tank is {health or 'unreadable'}")
    try:
        crypt = subprocess.run(
            ["cryptsetup", "status", "data"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        luks_active = crypt.returncode == 0
    except OSError:
        luks_active = False
    if not luks_active:
        problems.append("LUKS mapper data is not active")
    for unit in (
        "sops-decrypt.service",
        "crypttab-fix.service",
        "data-init.service",
        "zpool.service",
    ):
        try:
            proc = subprocess.run(
                ["systemctl", "is-active", "--quiet", unit],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
            active = proc.returncode == 0
        except OSError:
            active = False
        if not active:
            problems.append(f"{unit} is not active")

    if problems:
        for problem in problems:
            print(f"data-health: {problem}", file=sys.stderr)
        body: str | None = None
        try:
            descriptor, path = tempfile.mkstemp(prefix="data-health-", text=True)
            os.close(descriptor)
            with open(path, "w", encoding="utf-8") as handle:
                for problem in problems:
                    handle.write(f"{problem}\n")
            body = path
        except OSError:
            body = None
        try:
            notify_ping("smortress-data", "fail", body=body, prog="data-health")
        finally:
            if body:
                try:
                    os.unlink(body)
                except OSError:
                    pass
        return 1

    return notify_ping("smortress-data", "success", prog="data-health")


COMMANDS: dict[str, Callable[[list[str]], int]] = {"data-health": _command}
