"""Publish one forwarded SSH agent at a stable path for the web terminal.

The path unit watches the directory sshd fills with per-session sockets and this
program runs on a change. sshd unlinks a socket on logout but leaves stale socket
files behind, so liveness is probed with ``ssh-add -l``: exit status 2 means no
agent answers, while 0 (keys) or 1 (no identities) means the client is alive.

The installed rootfs entry point ``/usr/libexec/ssh-agent-sock`` is a tiny shell
shim that execs this module through the image's venv Python.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def _answers(socket_path: str) -> bool:
    env = dict(os.environ)
    env["SSH_AUTH_SOCK"] = socket_path
    try:
        completed = subprocess.run(
            ["ssh-add", "-l"],
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except OSError:
        # A missing helper makes the shell probe exit 127, which is not the
        # protocol's "no agent" status 2.
        return True
    return completed.returncode != 2


def publish(agent_dir: Path, runtime_dir: Path) -> None:
    """Point ``runtime_dir/agent-forwarded`` at the first live forwarded socket."""

    link = runtime_dir / "agent-forwarded"
    live: Path | None = None
    for candidate in sorted(agent_dir.glob("s.*")):
        if candidate.exists() and _answers(str(candidate)):
            live = candidate
            break
    if live is not None:
        if link.is_symlink() or link.exists():
            link.unlink()
        link.symlink_to(live)
    else:
        try:
            link.unlink()
        except FileNotFoundError:
            pass


def main(argv: list[str] | None = None) -> int:
    del argv
    agent_dir = os.environ.get("AGENT_DIR")
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR")
    if not agent_dir:
        print("ssh-agent-sock: AGENT_DIR is not set", file=sys.stderr)
        return 1
    if not runtime_dir:
        print("ssh-agent-sock: XDG_RUNTIME_DIR is not set", file=sys.stderr)
        return 1
    publish(Path(agent_dir), Path(runtime_dir))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
