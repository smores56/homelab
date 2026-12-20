"""Record and retire unit/agent links left by older dotfiles checkouts."""

from __future__ import annotations

import fnmatch
import os
import subprocess
import sys
from pathlib import Path

from .common import home, state_dir

OLD_UNITS = (
    "git-fetch.timer",
    "git-fetch.service",
    "ssh-agent.service",
    "wallpapers.timer",
    "wallpapers.service",
    "yubikey-touch-detector.service",
)
OLD_AGENTS = (
    "dev.sammohr.git-fetch",
    "dev.sammohr.tailscaled",
    "dev.sammohr.ssh-agent",
)


def _ours(path: Path, checkout: str) -> bool:
    if not path.is_symlink():
        return False
    target = os.readlink(path)
    if target.startswith(checkout + "/"):
        return True
    return any(
        fnmatch.fnmatch(target, pattern)
        for pattern in (
            "*/common/.config/systemd/user/*",
            "*/desktop-linux/.config/systemd/user/*",
            "*/common/Library/LaunchAgents/dev.sammohr.*",
        )
    )


def _unique_lines(path: Path) -> list[str]:
    if not path.is_file():
        return []
    return sorted(
        {
            line.strip()
            for line in path.read_text(encoding="utf-8", errors="replace").splitlines()
            if line.strip()
        }
    )


def _record(checkout: str) -> int:
    state = state_dir() / "dotfiles"
    state.mkdir(parents=True, exist_ok=True)
    units_file = state / "retire-units"
    agents_file = state / "retire-agents"
    units = set(_unique_lines(units_file))
    for unit in OLD_UNITS:
        path = home() / ".config" / "systemd" / "user" / unit
        if _ours(path, checkout):
            units.add(unit)
    agents = set(_unique_lines(agents_file))
    for label in OLD_AGENTS:
        path = home() / "Library" / "LaunchAgents" / f"{label}.plist"
        if _ours(path, checkout):
            agents.add(label)
    units_file.write_text("\n".join(sorted(units)) + ("\n" if units else ""), encoding="utf-8")
    agents_file.write_text("\n".join(sorted(agents)) + ("\n" if agents else ""), encoding="utf-8")
    return 0


def _run(args: list[str]) -> None:
    subprocess.run(args, capture_output=True, check=False)


def _apply() -> int:
    state = state_dir() / "dotfiles"
    units_file = state / "retire-units"
    agents_file = state / "retire-agents"
    user_units = home() / ".config" / "systemd" / "user"
    for unit in _unique_lines(units_file):
        _run(["systemctl", "--user", "stop", unit])
        _run(["systemctl", "--user", "disable", unit])
        (user_units / unit).unlink(missing_ok=True)
        for wants in user_units.glob(f"*.wants/{unit}"):
            if wants.is_symlink():
                wants.unlink(missing_ok=True)
    for label in _unique_lines(agents_file):
        _run(["launchctl", "bootout", f"gui/{os.getuid()}/{label}"])
        (home() / "Library" / "LaunchAgents" / f"{label}.plist").unlink(missing_ok=True)
    units_file.unlink(missing_ok=True)
    agents_file.unlink(missing_ok=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2 or args[0] not in {"record", "apply"}:
        print("usage: retire-old-units.sh <record|apply> <checkout>", file=sys.stderr)
        return 2
    mode, checkout = args
    return _record(checkout) if mode == "record" else _apply()


if __name__ == "__main__":
    raise SystemExit(main())
