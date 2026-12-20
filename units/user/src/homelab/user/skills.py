"""Merge ai-sdlc and dotfile skills into per-agent skill directories."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

from .common import config_root, home, log, state_root

GROUPS = ("common", "personal", "work", "desktop-linux", "desktop-macos")
PREFIX = "link-sdlc-skills"


def _checkout() -> Path:
    if "SDLC_CHECKOUT" not in os.environ or not os.environ.get("SDLC_CHECKOUT"):
        env_sh = home() / ".config" / "shell" / "env.sh"
        if env_sh.is_file() and os.access(env_sh, os.R_OK):
            result = subprocess.run(
                ["sh", "-c", '. "$1"; printf "%s" "${SDLC_CHECKOUT-}"', "sh", str(env_sh)],
                capture_output=True,
                text=True,
                check=False,
                env=os.environ,
            )
            if result.returncode == 0 and result.stdout:
                return Path(result.stdout)
    return Path(
        os.environ.get(
            "SDLC_CHECKOUT",
            str(home() / "Repos" / "github.com" / "smores56" / "ai-sdlc"),
        )
    )


def _groups() -> list[str]:
    groups = os.environ.get("MISE_ENV", "")
    if not groups:
        cfg = config_root() / "mise" / "config.local.toml"
        if cfg.is_file() and os.access(cfg, os.R_OK):
            for line in cfg.read_text(encoding="utf-8", errors="replace").splitlines():
                match = re.match(r"^\s*dotfile_groups\s*=\s*\[(.*)\]\s*$", line)
                if match:
                    groups = match.group(1).replace('"', "").replace(" ", "")
                    break
    return [
        group for group in groups.replace(",", " ").split() if group in GROUPS or group == "common"
    ]


def _link_skill(source: Path, destination: Path) -> None:
    target = destination / source.name
    if target.exists() and not target.is_symlink():
        log(PREFIX, f"{target} is not a link; leaving it")
        return
    if target.is_symlink():
        target.unlink()
    target.symlink_to(source)


def _link_skills(destination: Path, checkout: Path, root: Path, groups: list[str]) -> int:
    if destination.is_symlink():
        target = os.readlink(destination)
        if target == str(checkout / "skills"):
            destination.unlink()
        else:
            log(PREFIX, f"{destination} links to {target}; remove it and re-run")
            return 1
    if destination.exists() and not destination.is_dir():
        log(PREFIX, f"{destination} is not a directory")
        return 1
    destination.mkdir(parents=True, exist_ok=True)
    for link in destination.iterdir():
        if not link.is_symlink():
            continue
        target = os.readlink(link)
        if target.startswith(str(checkout / "skills") + "/"):
            link.unlink()
            continue
        if any(
            target.startswith(str(root / group / ".agents" / "skills") + "/") for group in GROUPS
        ):
            link.unlink()
    skills = checkout / "skills"
    if skills.is_dir():
        for skill in sorted(skills.iterdir()):
            if skill.is_dir():
                _link_skill(skill, destination)
    selected = ["common", *[group for group in groups if group != "common"]]
    for group in selected:
        source = root / group / ".agents" / "skills"
        if not source.is_dir():
            continue
        for skill in sorted(source.iterdir()):
            if skill.is_dir():
                _link_skill(skill, destination)
    return 0


def main(argv: list[str] | None = None) -> int:
    del argv
    root = state_root()
    checkout = _checkout()
    groups = _groups()
    claude = "work" in groups
    agents = home() / ".agents"
    agents.mkdir(parents=True, exist_ok=True)
    status = _link_skills(agents / "skills", checkout, root, groups)
    if status:
        return status
    if claude:
        claude_dir = home() / ".claude"
        claude_dir.mkdir(parents=True, exist_ok=True)
        status = _link_skills(claude_dir / "skills", checkout, root, groups)
        if status:
            return status
    if not (checkout / "skills").is_dir():
        log(PREFIX, f"{checkout}/skills is missing; run gc smores56/ai-sdlc")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
