"""Entry point: ``python3 -m apps.agent_media``."""

from __future__ import annotations

from .server import main

if __name__ == "__main__":
    raise SystemExit(main())
