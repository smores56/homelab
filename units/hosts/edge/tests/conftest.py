from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

import pytest


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return Path(__file__).resolve().parents[4]


@pytest.fixture
def render_plane(repo_root: Path) -> Callable[[Path], None]:
    def render(out: Path) -> None:
        out.mkdir(parents=True, exist_ok=True)
        for source in (
            sorted((repo_root / "units/platform/state/systemd").glob("*")),
            sorted((repo_root / "units/hosts/edge/state/systemd").glob("*")),
        ):
            for path in source:
                if path.is_file() and path.suffix in {".service", ".timer", ".socket", ".path"}:
                    (out / path.name).write_text(path.read_text(encoding="utf-8"), encoding="utf-8")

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
