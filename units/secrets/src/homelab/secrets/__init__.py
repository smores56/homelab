"""Helpers for the machine secrets state unit."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

STATE_DIR = Path("units") / "secrets" / "state"
CENTRAL_VAULT = Path("units") / "materia" / "state" / "secrets" / "vault.yml"
BUNDLE_PATHS = {"boot-secrets": CENTRAL_VAULT}


def state_dir(repo_root: Path) -> Path:
    """Return the machine secrets state directory for a checkout."""
    return repo_root / STATE_DIR


def bundle_path(repo_root: Path, bundle: str) -> Path:
    """Resolve an index bundle token to its central source ciphertext path."""
    try:
        relative = BUNDLE_PATHS[bundle]
    except KeyError:
        raise ValueError(
            f"unknown secrets bundle {bundle!r}; boot outputs project into boot-secrets"
        ) from None
    return repo_root / relative


def load_index(repo_root: Path) -> dict[str, Any]:
    """Load the committed boot-output index without touching ciphertext."""
    return json.loads((state_dir(repo_root) / "index.json").read_text(encoding="utf-8"))
