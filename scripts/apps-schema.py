#!/usr/bin/env python3
"""Command-line entry point for the tenant app schema.

The schema, plan, render and verify halves live in ``scripts/apps_schema``; this
file keeps the command name, the shebang and the installed path the image and the
deploy already use.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from apps_schema.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
