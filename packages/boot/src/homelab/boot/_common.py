"""Small process helpers shared by the boot-contract runtime commands."""

from __future__ import annotations

import os
import subprocess

#: Canonical root of host account homes. The runtime helper owns the value
#: because it runs inside the host images; development tooling imports it from
#: here instead of carrying a second copy.
HOME_ROOT = "/var/home"


def env_default(name: str, default: str) -> str:
    return os.environ.get(name) or default


def run(
    argv: list[str],
    *,
    capture: bool = False,
) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            argv,
            text=True,
            stdout=subprocess.PIPE if capture else None,
            stderr=None,
            check=False,
        )
    except OSError as error:
        if capture:
            return subprocess.CompletedProcess(argv, 127, "", str(error))
        return subprocess.CompletedProcess(argv, 127)
