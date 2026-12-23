"""Shared paths and small standard-library helpers for the user CLIs."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

UNIT_ROOT = Path(__file__).resolve().parents[3]
PROFILES = ("common", "personal", "work", "desktop-linux", "desktop-macos")
# Host-specific profiles live beside the host unit that owns their payload.
HOST_PROFILES = {
    "desktop-linux": ("laptop", "desktop-linux"),
    "desktop-macos": ("work", "desktop-macos"),
    "work": ("work", "work"),
}


def home() -> Path:
    return Path(os.environ.get("HOME", str(Path.home())))


def state_root() -> Path:
    override = os.environ.get("HOMELAB_DOTFILES_STATE")
    if override:
        return Path(override).resolve()
    return UNIT_ROOT / "state"


def group_root() -> Path:
    """The sibling dotfiles group root containing the engine and profiles."""
    return state_root().parent.parent


def profile_root(profile: str) -> Path:
    if profile not in PROFILES:
        raise ValueError(f"unknown dotfiles profile: {profile}")
    host = HOST_PROFILES.get(profile)
    if host is not None:
        host_name, profile_name = host
        return group_root().parent / "hosts" / host_name / "state" / "dotfiles" / profile_name
    return group_root() / profile


def profile_state(profile: str) -> Path:
    root = profile_root(profile)
    # A moved profile's state is its host dotfiles directory itself; shared
    # profile units keep their payload and config under state/.
    return root if profile in HOST_PROFILES else root / "state"


def profile_home(profile: str) -> Path:
    return profile_state(profile) / "home"


def profile_config(profile: str) -> Path:
    return profile_state(profile) / f"mise.{profile}.toml"


def live_source_roots() -> tuple[Path, ...]:
    """Canonical roots whose source paths are live for dotfile state pruning.

    The engine state root covers shared config/scripts; each sibling profile's
    state root covers both its ``state/home`` payload and its included mise
    config. Resolve every root so symlinked checkouts compare canonically.
    """
    roots = [state_root(), *(profile_state(profile) for profile in PROFILES)]
    return tuple(sorted({root.resolve() for root in roots}))


def selected_profiles() -> list[str]:
    """Return the role profiles from DOTFILES_ENVS, MISE_ENV or the local env list."""
    if "DOTFILES_ENVS" in os.environ:
        value = os.environ["DOTFILES_ENVS"]
    elif os.environ.get("MISE_ENV"):
        value = os.environ["MISE_ENV"]
    else:
        value = ""
        mise_dir = os.environ.get("MISE_CONFIG_DIR")
        local = (Path(mise_dir) if mise_dir else config_root() / "mise") / "miserc.local.toml"
        if local.is_file():
            try:
                data = tomllib.loads(local.read_text(encoding="utf-8"))
            except (OSError, tomllib.TOMLDecodeError):
                data = {}
            env = data.get("env")
            if isinstance(env, list):
                value = ",".join(item for item in env if isinstance(item, str))
    return [name for name in (part.strip() for part in value.split(",")) if name in PROFILES]


def config_root() -> Path:
    value = os.environ.get("XDG_CONFIG_HOME")
    return Path(value) if value else home() / ".config"


def state_dir() -> Path:
    value = os.environ.get("XDG_STATE_HOME")
    return Path(value) if value else home() / ".local" / "state"


def data_dir() -> Path:
    value = os.environ.get("XDG_DATA_HOME")
    return Path(value) if value else home() / ".local" / "share"


def cache_dir() -> Path:
    value = os.environ.get("XDG_CACHE_HOME")
    return Path(value) if value else home() / ".cache"


def log(prefix: str, message: str) -> None:
    print(f"{prefix}: {message}", file=sys.stderr)


def run(
    args: Sequence[str],
    *,
    env: Mapping[str, str] | None = None,
    cwd: Path | str | None = None,
    capture: bool = True,
    check: bool = False,
) -> subprocess.CompletedProcess[str]:
    full_env = os.environ.copy()
    if env:
        full_env.update({key: str(value) for key, value in env.items()})
    return subprocess.run(
        list(args),
        cwd=cwd,
        env=full_env,
        capture_output=capture,
        text=True,
        check=check,
    )


def uname_s() -> str:
    return run(["uname", "-s"]).stdout.strip()


def uname_n() -> str:
    return run(["uname", "-n"]).stdout.strip()


def uname_m() -> str:
    return run(["uname", "-m"]).stdout.strip()


def digest_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def digest_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_private(path: Path, text: str, *, mode: int = 0o600) -> None:
    """Write atomically with a fixed mode, creating missing parents privately."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    old_umask = os.umask(0o077)
    try:
        descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                handle.write(text)
            os.chmod(temporary, mode)
            os.replace(temporary, path)
        except BaseException:
            try:
                os.unlink(temporary)
            except FileNotFoundError:
                pass
            raise
    finally:
        os.umask(old_umask)


def install_file(source: Path, destination: Path, mode: int) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(f".{destination.name}.{os.getpid()}")
    shutil.copyfile(source, temporary)
    os.chmod(temporary, mode)
    os.replace(temporary, destination)


def ensure_executable(path: Path) -> None:
    path.chmod(0o755)


def expand_tilde(value: str) -> str:
    if value == "~":
        return str(home())
    if value.startswith("~/"):
        return str(home() / value[2:])
    return value


def split_paths(paths: Iterable[Path]) -> list[str]:
    return [str(path) for path in paths]
