from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

import pytest


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


@pytest.fixture
def render_plane(repo_root: Path) -> Callable[[Path], None]:
    def render(out: Path) -> None:
        out.mkdir(parents=True, exist_ok=True)
        proc = subprocess.run(
            [
                sys.executable,
                str(repo_root / "units/platform/src/homelab/platform/render_units.py"),
                "--facts",
                str(repo_root / "units/platform/state/hosts.d/edge.env"),
                "--templates",
                str(repo_root / "units/platform/state/systemd/units"),
                "--out",
                str(out),
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        assert proc.returncode == 0, proc.stderr

    return render


@pytest.fixture
def run_tooling() -> Callable[..., subprocess.CompletedProcess[str]]:
    def run(
        args: list[str],
        *,
        input_text: str | None = None,
        env: Mapping[str, str] | None = None,
        cwd: Path | str | None = None,
    ) -> subprocess.CompletedProcess[str]:
        full_env = os.environ.copy()
        if env is not None:
            full_env.update(env)
        return subprocess.run(
            [sys.executable, "-m", "homelab.tooling.cli", *args],
            input=input_text,
            text=True,
            capture_output=True,
            env=full_env,
            cwd=cwd,
            check=False,
        )

    return run
