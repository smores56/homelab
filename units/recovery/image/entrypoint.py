#!/usr/bin/env python3
"""Run the recovery reader and copyparty in one container namespace.

Both processes run as the same non-root uid so the restic FUSE mount the
reader creates is visible to copyparty without allow_other. The entrypoint
supervises both and exits when either ends, leaving the Quadlet restart policy
to bring the pair back together.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time

READER_COMMAND = (
    "/app/venv/bin/python",
    "-m",
    "homelab.recovery.server",
    "--host",
    "127.0.0.1",
    "--port",
    "9898",
)
COPYPARTY_COMMAND = (
    "/app/venv/bin/copyparty",
    "-i",
    "127.0.0.1",
    "-p",
    "3923",
    "--http-only",
    "--no-bauth",
    "--no-robots",
    "--no-thumb",
    "--no-html",
    "--no-readme",
    "--no-logues",
    "--no-del",
    "--no-mv",
    "--unpost",
    "0",
    "--hist",
    "/var/lib/copyparty/hist",
    "-v",
    "/run/recovery/view::r",
)


def main() -> int:
    os.umask(0o077)
    for directory in ("/run/recovery", "/var/cache/recovery", "/var/lib/copyparty"):
        os.makedirs(directory, mode=0o700, exist_ok=True)
    processes = [
        subprocess.Popen(READER_COMMAND),
        subprocess.Popen(COPYPARTY_COMMAND),
    ]

    def stop(_signum: int, _frame: object) -> None:
        for process in processes:
            if process.poll() is None:
                process.terminate()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        while True:
            for process in processes:
                code = process.poll()
                if code is not None:
                    for other in processes:
                        if other is not process and other.poll() is None:
                            other.terminate()
                    for other in processes:
                        try:
                            other.wait(timeout=10)
                        except subprocess.TimeoutExpired:
                            other.kill()
                    return code if code != 0 else 1
            time.sleep(0.2)
    finally:
        for process in processes:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()


if __name__ == "__main__":
    sys.exit(main())
