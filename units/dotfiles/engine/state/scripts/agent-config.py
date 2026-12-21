#!/usr/bin/env python3
"""Render and repair the coding agent's credential-free OpenCode and SSH config.

The coding container gets only the shared template plus the host-specific
agent-tools MCP endpoint. Legacy direct-credential files and the old bashrc
GH_TOKEN loader are removed here because they live in the agent-owned home that
root must repair without following symlinks. The SSH config maps Warpgate target
aliases to the broker URL, port, user shape and broker key path.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile

ENDPOINTS = {
    "smortress": "http://10.89.79.2:18014/mcp",
    "smorespro": "https://agent-tools.stonecat-jazz.ts.net/mcp",
}
LEGACY_FILES = (
    ".config/gh/token",
    ".config/opencode/.env",
    ".config/shell/env.sh",
)
SHELL_FILES = (".bashrc", ".bash_profile")
# Older images and dotfiles installed gh into the agent's persistent mise home.
# The runtime image has no gh, but the home-backed install, cache and shim would
# still put it on PATH inside agent-coding.
LEGACY_TOOL_DIRS = (
    ".local/share/mise/installs/gh",
    ".local/share/mise/downloads/gh",
)
LEGACY_TOOL_SHIMS = (".local/share/mise/shims/gh",)
WARPGATE_HOST = "access.stonecat-jazz.ts.net"
WARPGATE_PORT = 2222
WARPGATE_TARGETS = ("smortress", "smoresnet", "smorespro")
WARPGATE_SSH_CONFIG = f"""# Managed by homelab install-agent-account.sh; local edits are replaced.
# Each hostname is a Warpgate target; a grant decides whether it opens.
Host {" ".join(WARPGATE_TARGETS)}
    HostName {WARPGATE_HOST}
    Port {WARPGATE_PORT}
    User agent:%n
    IdentityFile ~/.ssh/id_ed25519_warpgate
    IdentitiesOnly yes
    StrictHostKeyChecking yes
    UserKnownHostsFile ~/.ssh/known_hosts
"""


def _safe_path(root: str, relative: str) -> str:
    current = root
    for part in relative.split("/"):
        current = os.path.join(current, part)
        if os.path.lexists(current) and os.path.islink(current):
            raise SystemExit(f"refusing symlinked agent path: {current}")
    return current


def _safe_shim_path(root: str, relative: str) -> str:
    _safe_path(root, os.path.dirname(relative))
    return os.path.join(root, relative)


def _atomic_write(path: str, text: str, mode: int, uid: int, gid: int) -> None:
    if os.path.lexists(path) and os.path.islink(path):
        raise SystemExit(f"refusing symlinked agent path: {path}")
    directory = os.path.dirname(path)
    fd, temporary = tempfile.mkstemp(prefix=".agent-config.", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.chmod(temporary, mode)
        os.chown(temporary, uid, gid)
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def render(template: str, host: str, destination: str, uid: int, gid: int) -> None:
    if host not in ENDPOINTS:
        raise SystemExit(f"unknown agent host: {host}")
    with open(template, encoding="utf-8") as handle:
        config = json.load(handle)
    if not isinstance(config, dict):
        raise SystemExit("agent OpenCode template is not a JSON object")
    config.pop("websearch", None)
    mcp = config.get("mcp")
    if not isinstance(mcp, dict):
        mcp = {}
    mcp["servers"] = {
        "agent-tools": {
            "type": "remote",
            "url": ENDPOINTS[host],
            "oauth": False,
            "codemode": False,
        }
    }
    config["mcp"] = mcp
    text = json.dumps(config, indent=2) + "\n"
    _atomic_write(destination, text, 0o644, uid, gid)


def ssh_config(destination: str, uid: int, gid: int) -> None:
    _atomic_write(destination, WARPGATE_SSH_CONFIG, 0o600, uid, gid)


def strip_token_loader(text: str) -> str:
    output: list[str] = []
    skipping = False
    saw_if = False
    if_depth = 0
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        if not skipping and (
            stripped.startswith("# Load the agent's GitHub token")
            or stripped.startswith("# The token is a fine-grained PAT")
        ):
            skipping = True
            saw_if = False
            if_depth = 0
            continue
        if skipping:
            if stripped.startswith("if ") or stripped == "if":
                saw_if = True
                if_depth += 1
            elif saw_if and (stripped == "fi" or stripped.startswith("fi ")):
                if_depth -= 1
                if if_depth <= 0:
                    skipping = False
            elif not saw_if and stripped == "unset _gh_token_file":
                skipping = False
            continue
        if "_gh_token_file" in line or "GH_TOKEN" in line:
            continue
        output.append(line)
    return "".join(output)


def cleanup(home: str, uid: int, gid: int) -> None:
    for relative in LEGACY_FILES:
        path = _safe_path(home, relative)
        if not os.path.lexists(path):
            continue
        if not os.path.isfile(path):
            raise SystemExit(f"refusing non-regular legacy agent file: {path}")
        os.unlink(path)
    for relative in LEGACY_TOOL_DIRS:
        path = _safe_path(home, relative)
        if not os.path.lexists(path):
            continue
        if not os.path.isdir(path):
            raise SystemExit(f"refusing non-directory legacy agent tool path: {path}")
        shutil.rmtree(path)
    for relative in LEGACY_TOOL_SHIMS:
        path = _safe_shim_path(home, relative)
        if not os.path.lexists(path):
            continue
        if os.path.isdir(path) and not os.path.islink(path):
            raise SystemExit(f"refusing directory legacy agent tool shim: {path}")
        os.unlink(path)
    for relative in SHELL_FILES:
        path = _safe_path(home, relative)
        if not os.path.lexists(path):
            continue
        if not os.path.isfile(path):
            raise SystemExit(f"refusing non-regular agent shell file: {path}")
        with open(path, encoding="utf-8") as handle:
            original = handle.read()
        cleaned = strip_token_loader(original)
        if cleaned == original:
            continue
        if not cleaned.strip():
            os.unlink(path)
            continue
        mode = os.stat(path).st_mode & 0o777
        _atomic_write(path, cleaned, mode, uid, gid)


def main(argv: list[str]) -> int:
    if len(argv) == 6 and argv[0] == "render":
        render(argv[1], argv[2], argv[3], int(argv[4]), int(argv[5]))
        return 0
    if len(argv) == 4 and argv[0] == "ssh-config":
        ssh_config(argv[1], int(argv[2]), int(argv[3]))
        return 0
    if len(argv) == 4 and argv[0] == "cleanup":
        cleanup(argv[1], int(argv[2]), int(argv[3]))
        return 0
    print(
        "usage: agent-config.py render TEMPLATE HOST DESTINATION UID GID\n"
        "       agent-config.py ssh-config DESTINATION UID GID\n"
        "       agent-config.py cleanup HOME UID GID",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
