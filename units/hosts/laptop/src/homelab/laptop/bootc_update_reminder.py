"""Tell the person at the keyboard that image-update staged a deployment.

The laptop never reboots itself: the rendered image-update.service runs the
plain ``bootc upgrade``, so a staged update waits for a person. This module runs
from bootc-update-reminder.service at the start of every session, notifies the
session when rpm-ostree reports a staged deployment, and writes the marker the
prompt reads. The marker is derived on every run and removed when nothing is
staged, so a prompt can never ask for a reboot that would do nothing.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import TextIO

PROG = "bootc-update-reminder"
MARKER_NAME = "bootc-update-pending"
NOTIFY_ATTEMPTS = 60
REBOOT_COMMAND = "sudo systemctl reboot"


def staged_version(status_json: str) -> str:
    """The version of the deployment ostree-finalize-staged applies at shutdown."""

    try:
        document = json.loads(status_json)
    except (TypeError, json.JSONDecodeError):
        return ""
    if not isinstance(document, dict):
        return ""
    deployments = document.get("deployments", [])
    if not isinstance(deployments, list):
        return ""
    for deployment in deployments:
        if not isinstance(deployment, dict) or deployment.get("staged") is not True:
            continue
        version = deployment.get("version")
        return version if isinstance(version, str) else ""
    return ""


def query_staged() -> str:
    """Read the staged version from rpm-ostree, never from a file another run wrote."""

    try:
        proc = subprocess.run(
            ["rpm-ostree", "status", "--json"],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return ""
    if proc.returncode != 0:
        return ""
    return staged_version(proc.stdout)


def notify(staged: str) -> bool:
    """Ask the session's notification daemon to announce the staged update."""

    try:
        proc = subprocess.run(
            [
                "notify-send",
                "--app-name=bootc",
                f"image-update staged {staged}",
                f"The reboot that applies it is yours: {REBOOT_COMMAND}",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except OSError:
        return False
    return proc.returncode == 0


def state_dir(env: Mapping[str, str]) -> Path:
    state_home = env.get("XDG_STATE_HOME", "")
    if state_home:
        return Path(state_home)
    home = env.get("HOME", "")
    if not home:
        raise ValueError("HOME is unset")
    return Path(home) / ".local/state"


def write_marker(marker: Path, staged: str) -> None:
    """Replace the marker atomically so a redrawing prompt never reads half a line."""

    marker.parent.mkdir(parents=True, exist_ok=True)
    temporary = marker.with_name(f"{marker.name}.new")
    temporary.write_text(
        f"version={staged}\ncommand={REBOOT_COMMAND}\n",
        encoding="utf-8",
    )
    os.replace(temporary, marker)


def run(
    *,
    env: Mapping[str, str] | None = None,
    status_reader: Callable[[], str] | None = None,
    notifier: Callable[[str], bool] | None = None,
    sleeper: Callable[[float], None] | None = None,
    stderr: TextIO | None = None,
) -> int:
    """Announce or clear the staged deployment and return the unit's exit code."""

    source_env = os.environ if env is None else env
    read_status = query_staged if status_reader is None else status_reader
    send_notification = notify if notifier is None else notifier
    pause = time.sleep if sleeper is None else sleeper
    stream = sys.stderr if stderr is None else stderr

    try:
        marker = state_dir(source_env) / MARKER_NAME
    except ValueError as error:
        print(f"{PROG}: {error}", file=stream)
        return 1

    staged = read_status().strip()
    if not staged:
        try:
            marker.unlink(missing_ok=True)
        except OSError as error:
            print(f"{PROG}: {error}", file=stream)
            return 1
        return 0

    try:
        write_marker(marker, staged)
    except OSError as error:
        print(f"{PROG}: {error}", file=stream)
        return 1

    # Noctalia owns org.freedesktop.Notifications and starts with the session, so
    # this unit can run before anything owns the name. Wait for it, bounded: a
    # session with no daemon ends in a journal line, never a unit that hangs.
    attempt = 0
    while attempt < NOTIFY_ATTEMPTS:
        if send_notification(staged):
            return 0
        attempt += 1
        pause(1)

    print(
        f"no notification daemon answered for {attempt}s: the staged update is in {marker}",
        file=stream,
    )
    return 1


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args:
        print(f"usage: {PROG}", file=sys.stderr)
        return 2
    return run()


if __name__ == "__main__":
    raise SystemExit(main())
