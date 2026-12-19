"""Helpers for the machine secrets state unit."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

STATE_DIR = Path("units") / "secrets" / "state"


def state_dir(repo_root: Path) -> Path:
    """Return the machine secrets state directory for a checkout."""
    return repo_root / STATE_DIR


def load_index(repo_root: Path) -> dict[str, Any]:
    """Load the committed boot-output index without touching ciphertext."""
    return json.loads((state_dir(repo_root) / "index.json").read_text(encoding="utf-8"))
