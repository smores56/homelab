"""Manage and verify the resident YubiKey sudo handles."""

from __future__ import annotations

import os
import re
import stat
import subprocess
import sys
import time
from pathlib import Path

from .common import home, log, run

PREFIX_ADD = "bootstrap"
PREFIX_PINS = "check-sudo-pins"
HANDLE_RE = re.compile(r"^id_smortress_sudo(?:_[0-9]+)?$")


def _key_material(line: str) -> str:
    parts = line.split()
    return " ".join(parts[:2]) if len(parts) >= 2 else ""


def _handle_files() -> list[Path]:
    ssh = home() / ".ssh"
    if not ssh.is_dir():
        return []
    handles: list[Path] = []
    for path in sorted(ssh.glob("id_smortress_sudo*")):
        if path.name.endswith(".pub") or not path.is_file():
            continue
        if HANDLE_RE.fullmatch(path.name):
            handles.append(path)
    return handles


def _agent_socket() -> Path:
    return home() / ".ssh" / "agent.sock"


def add_credential_main(argv: list[str] | None = None) -> int:
    del argv
    sock = _agent_socket()
    wait = int(os.environ.get("SUDO_CREDENTIAL_WAIT", "20"))
    tries = 0
    while not (sock.exists() and stat.S_ISSOCK(sock.stat().st_mode)) and tries < wait:
        time.sleep(0.1)
        tries += 1
    if not (sock.exists() and stat.S_ISSOCK(sock.stat().st_mode)):
        return 0
    env = {"SSH_AUTH_SOCK": str(sock)}
    loaded = run(["ssh-add", "-L"], env=env, capture=True)
    loaded_material = (
        {_key_material(line) for line in loaded.stdout.splitlines()}
        if loaded.returncode == 0
        else set()
    )
    found = False
    for key in _handle_files():
        found = True
        pub = key.with_name(key.name + ".pub")
        if pub.is_file():
            material = _key_material(pub.read_text(encoding="utf-8", errors="replace"))
            if material and material in loaded_material:
                continue
        result = run(["ssh-add", str(key)], env=env, capture=False)
        if result.returncode != 0:
            log(PREFIX_ADD, f"could not add {key}; run: ssh-add {key}")
    if not found:
        log(
            PREFIX_ADD,
            "no ~/.ssh/id_smortress_sudo* handle; sudo falls back to the password",
        )
    return 0


def _pins_path() -> Path:
    override = os.environ.get("SUDO_PINS_FILE")
    if override:
        return Path(override)
    repo = os.environ.get("HOMELAB_REPO")
    if not repo:
        try:
            from .common import UNIT_ROOT

            top = subprocess.run(
                ["git", "-C", str(UNIT_ROOT), "rev-parse", "--show-toplevel"],
                capture_output=True,
                text=True,
                check=False,
            )
            repo = top.stdout.strip() if top.returncode == 0 and top.stdout.strip() else None
        except OSError:
            repo = None
    if not repo:
        repo = str(home() / "Repos" / "github.com" / "smores56" / "homelab")
    return (
        Path(repo)
        / "units"
        / "hosts"
        / "server"
        / "state"
        / "rootfs"
        / "etc"
        / "ssh"
        / "sudo_authorized_keys"
    )


def _parse_pins(path: Path) -> dict[str, str]:
    pins: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        fields = line.split()
        if len(fields) < 2 or fields[0].startswith("#"):
            continue
        key = f"{fields[0]} {fields[1]}"
        if key not in pins:
            pins[key] = fields[2] if len(fields) >= 3 else f"key {fields[1][:20]}"
    return pins


def _local_handles() -> tuple[dict[str, str], list[str]]:
    handles: dict[str, str] = {}
    problems: list[str] = []
    for key in _handle_files():
        pub = key.with_name(key.name + ".pub")
        if not pub.is_file():
            problems.append(f"{key.name} has no .pub; cannot compare it")
            continue
        text = pub.read_text(encoding="utf-8", errors="replace").strip()
        fields = text.split()
        if len(fields) < 2:
            problems.append(f"{key.name}.pub holds no key; cannot compare it")
            continue
        material = f"{fields[0]} {fields[1]}"
        handles[material] = fields[2] if len(fields) >= 3 else key.name
    return handles, problems


def _served_keys() -> tuple[dict[str, str], list[str]]:
    sock = _agent_socket()
    if not (sock.exists() and stat.S_ISSOCK(sock.stat().st_mode)):
        return {}, []
    result = run(["ssh-add", "-L"], env={"SSH_AUTH_SOCK": str(sock)}, capture=True)
    if result.returncode == 0:
        served: dict[str, str] = {}
        for line in result.stdout.splitlines():
            fields = line.split()
            if len(fields) < 2:
                continue
            material = f"{fields[0]} {fields[1]}"
            served[material] = fields[2] if len(fields) >= 3 else f"key {fields[1][:20]}"
        return served, []
    if result.returncode == 1:
        return {}, ["the agent holds no keys; sudo falls back to the password"]
    return {}, ["the agent did not answer; cannot check what it holds"]


def _report_missing(primary: dict[str, str], other: dict[str, str], message: str) -> list[str]:
    return [message % label for material, label in other.items() if material not in primary]


def check_pins_main(argv: list[str] | None = None) -> int:
    del argv
    pins_path = _pins_path()
    if not pins_path.is_file():
        log(
            PREFIX_PINS,
            f"no pins at {pins_path}; the platform checkout is missing or the path is wrong",
        )
        return 2
    if not os.access(pins_path, os.R_OK):
        log(PREFIX_PINS, f"cannot read {pins_path}")
        return 2
    try:
        pins = _parse_pins(pins_path)
    except OSError:
        log(PREFIX_PINS, f"cannot read {pins_path}")
        return 2
    if not pins:
        log(PREFIX_PINS, f"{pins_path} holds no keys; cannot check")
        return 1

    local, local_problems = _local_handles()
    drift = False
    for problem in local_problems:
        log(PREFIX_PINS, problem)
        drift = True
    served, served_messages = _served_keys()
    for message in served_messages:
        log(PREFIX_PINS, message)

    if not local and not served and not drift:
        log(PREFIX_PINS, "no ~/.ssh/id_smortress_sudo* handle and no agent key; nothing to compare")
        return 0

    messages = [
        *_report_missing(
            local,
            pins,
            "%s is pinned on smortress but has no handle here; that key cannot sudo from this machine",
        ),
        *_report_missing(
            pins,
            local,
            "%s is not pinned on smortress; its touch falls back to the password",
        ),
        *_report_missing(
            served,
            pins,
            "%s is pinned on smortress but the agent does not hold it; sudo falls back to the password",
        ),
        *_report_missing(
            pins,
            served,
            "%s is not pinned on smortress; its touch falls back to the password",
        ),
    ]
    for message in messages:
        log(PREFIX_PINS, message)
        drift = True
    if drift:
        log(
            PREFIX_PINS,
            "fix the drift: fetch the resident handles with ssh-keygen -K and rename them "
            "id_smortress_sudo_<n>, or pin/retire the key in "
            "units/hosts/server/state/rootfs/etc/ssh/sudo_authorized_keys (fetch that checkout first)",
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(add_credential_main(sys.argv[1:]))
