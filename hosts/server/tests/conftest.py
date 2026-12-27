"""Shared fixtures for the server unit's pytest suites."""

from __future__ import annotations

import functools
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

SERVER_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = SERVER_ROOT.parents[1]


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return REPO_ROOT


@pytest.fixture(scope="session")
def server_root() -> Path:
    return SERVER_ROOT


@pytest.fixture(scope="session")
def tooling_env(repo_root: Path) -> dict[str, str]:
    env = dict(os.environ)
    paths = [repo_root / "packages/control/src", repo_root / "hosts/shared/src"]
    existing = env.get("PYTHONPATH")
    if existing:
        paths.extend(Path(item) for item in existing.split(os.pathsep) if item)
    env["PYTHONPATH"] = os.pathsep.join(str(path) for path in dict.fromkeys(paths))
    return env


@pytest.fixture(scope="session")
def tooling_cli(
    repo_root: Path, tooling_env: dict[str, str]
) -> Callable[..., subprocess.CompletedProcess[str]]:
    def run(
        *args: str,
        env: dict[str, str] | None = None,
        check: bool = False,
    ) -> subprocess.CompletedProcess[str]:
        merged = dict(tooling_env)
        if env:
            merged.update(env)
        completed = subprocess.run(
            [sys.executable, "-m", "homelab.control.cli", *args],
            cwd=repo_root,
            env=merged,
            capture_output=True,
            text=True,
            check=False,
        )
        if check and completed.returncode != 0:
            raise AssertionError(
                f"homelab.control.cli {' '.join(args)} failed ({completed.returncode}):\n"
                f"{completed.stdout}{completed.stderr}"
            )
        return completed

    return run


@pytest.fixture(scope="session")
def layout(tooling_cli: Callable[..., subprocess.CompletedProcess[str]]) -> Callable[..., str]:
    @functools.cache
    def run(*args: str) -> str:
        completed = tooling_cli("storage-layout", *args, check=True)
        return completed.stdout.rstrip("\n")

    return run


@pytest.fixture(scope="session")
def make_executable() -> Callable[[Path, str], Path]:
    def run(path: Path, content: str) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        path.chmod(0o755)
        return path

    return run
