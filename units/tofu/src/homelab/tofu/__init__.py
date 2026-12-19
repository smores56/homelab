"""Helpers for the OpenTofu unit's native state and static policy tests."""

from __future__ import annotations

import re
from pathlib import Path

STATE_RELATIVE_PATH = Path("units/tofu/state")

_RESOURCE_HEADER = re.compile(r'^resource\s+"([^"]+)"\s+"([^"]+)"\s*\{\s*$')


def state_dir(repo_root: Path) -> Path:
    """Return the unit's native OpenTofu configuration directory."""
    return repo_root / STATE_RELATIVE_PATH


def tf_files(state: Path) -> list[Path]:
    """Return the unit's top-level `.tf` files in deterministic order."""
    return sorted(path for path in state.glob("*.tf") if path.is_file())


def code_text(state: Path) -> str:
    """Return every `.tf` source with full-line comments removed.

    Policy assertions read code, never comments that may name a retired
    resource or a deprecated argument.
    """
    sources = []
    for path in tf_files(state):
        lines = path.read_text(encoding="utf-8").splitlines()
        sources.append("\n".join(line for line in lines if not line.lstrip().startswith("#")))
    return "\n".join(sources) + "\n"


def resource_block(code: str, address: str) -> str:
    """Return the top-level HCL resource block for `type.name`, or an empty string."""
    lines = code.splitlines()
    for index, line in enumerate(lines):
        match = _RESOURCE_HEADER.match(line)
        if not match or f"{match.group(1)}.{match.group(2)}" != address:
            continue
        block = [line]
        for body_line in lines[index + 1 :]:
            block.append(body_line)
            if body_line == "}":
                break
        return "\n".join(block)
    return ""
