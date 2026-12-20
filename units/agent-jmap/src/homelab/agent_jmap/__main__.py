"""Entry point: ``python3 -m homelab.agent_jmap``."""

from __future__ import annotations

from .server import main

if __name__ == "__main__":
    raise SystemExit(main())  # pragma: no cover - exercised via server.main
