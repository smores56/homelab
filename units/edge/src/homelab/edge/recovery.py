"""Wiring for the recovery reader entrypoint.

The recovery application package is still carried under infra/lib/python/recovery
and copied into the image at /usr/lib/recovery/python/recovery. This module adds
that directory to sys.path and delegates to recovery.server.main, so the rootfs
/usr/libexec/recovery shim can exec the shared installed workspace Python.
"""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

DEFAULT_RECOVERY_ROOT = "/usr/lib/recovery/python"


def run(recovery_root: str | Path = DEFAULT_RECOVERY_ROOT, argv: list[str] | None = None) -> int:
    root = str(recovery_root)
    if root not in sys.path:
        sys.path.insert(0, root)
    server = importlib.import_module("recovery.server")
    return int(server.main(argv))


def main(argv: list[str] | None = None) -> int:
    return run(DEFAULT_RECOVERY_ROOT, argv)


if __name__ == "__main__":
    raise SystemExit(main())
