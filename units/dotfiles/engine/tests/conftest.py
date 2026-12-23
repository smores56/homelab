"""Shared fixtures for the user unit's behavior suites."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

import pytest

# Tests import helper functions from this module directly; keep it importable
# under pytest's importlib import mode.
_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)


@pytest.fixture(scope="session")
def repo_root() -> Path:
    here = Path(__file__).resolve()
    for candidate in (here, *here.parents):
        manifest = candidate / "pyproject.toml"
        if manifest.is_file() and "[tool.uv.workspace]" in manifest.read_text(encoding="utf-8"):
            return candidate
    raise RuntimeError("could not find the homelab workspace root")


@pytest.fixture(scope="session")
def user_unit(repo_root: Path) -> Path:
    return repo_root / "units" / "dotfiles" / "engine"


@pytest.fixture(scope="session")
def dotfiles_group(user_unit: Path) -> Path:
    return user_unit.parent


@pytest.fixture(scope="session")
def state_root(user_unit: Path) -> Path:
    return user_unit / "state"


@pytest.fixture
def isolated_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    for variable in (
        "XDG_CONFIG_HOME",
        "XDG_STATE_HOME",
        "XDG_DATA_HOME",
        "XDG_CACHE_HOME",
        "DOTFILES_ENVS",
        "MISE_ENV",
        "HOMELAB_DOTFILES_STATE",
        "MISE_CONFIG_DIR",
        "HOMELAB_CHECKOUT",
        "SMORES_REPOS_ROOT",
        "SMORES_REPOS_DEPTH",
        "SUDO_PINS_FILE",
        "SUDO_CREDENTIAL_WAIT",
        "YUBIKEY_USB_ROOT",
    ):
        monkeypatch.delenv(variable, raising=False)
    return home


@pytest.fixture
def clean_env() -> Callable[..., dict[str, str]]:
    """Build a fresh environment with no host XDG or mise state leaking in."""

    def build(home: Path, *, path: str | None = None, **overrides: str) -> dict[str, str]:
        env = {
            "HOME": str(home),
            "PATH": path
            or f"{Path(sys.executable).parent}:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
            "TERM": "dumb",
            "LANG": "C.UTF-8",
            "TMPDIR": str(home / "tmp"),
        }
        (home / "tmp").mkdir(parents=True, exist_ok=True)
        env.update(overrides)
        return env

    return build


def write_executable(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


def run_env(
    args: list[str],
    *,
    env: Mapping[str, str],
    cwd: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=cwd,
        env=dict(env),
        capture_output=True,
        text=True,
        check=False,
    )
