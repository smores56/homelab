"""Decrypt the central vault into the files the user domain consumes.

This module applies the ``dotfiles.engine`` and shared assistant outputs from
the homelab checkout's central vault and keeps a per-output marker so a
re-apply with all outputs present skips the identity check and SOPS. It never
logs a decrypted value.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

from .common import (
    UNIT_ROOT,
    config_root,
    home,
    log,
    run,
    state_dir,
    state_root,
    uname_s,
    write_private,
)

PREFIX = "secrets"
VAULT_RELATIVE = Path("units/materia/state/secrets/vault.yml")
TINYFISH_KEY = ("dotfiles", "engine", "tinyfish", "api_key")
GITHUB_KEY = ("dotfiles", "engine", "github", "personal_pat")
OPENCODE_REMOTE_KEY = ("dotfiles", "engine", "opencode", "remote_password")
ASSISTANT_KEY = ("components", "agent", "agent-assistant-password")
SSH_KEY = ("dotfiles", "engine", "ssh", "smortress_private_key")
ZELLIJ_KEY = ("dotfiles", "engine", "zellij", "web_token")
CALDAV_KEY = ("dotfiles", "engine", "fastmail", "calendar_app_password")


def _vault_path() -> Path:
    """Resolve the central vault in the homelab checkout. A moved engine replaces this seam."""
    return UNIT_ROOT.parents[1] / VAULT_RELATIVE


def _paths() -> dict[str, Path]:
    config = config_root()
    return {
        "vault": _vault_path(),
        "opencode_env": config / "opencode" / ".env",
        "opencode_remote": config / "opencode" / "remote-password",
        "opencode_assistant": config / "opencode" / "assistant-password",
        "token": config / "gh" / "token",
        "ssh_key": home() / ".ssh" / "id_smortress",
        "zellij_token": config / "zellij" / "web-token",
        "caldav_password": config / "noctalia" / "fastmail-caldav-password",
        "key": config / "sops" / "keys.age",
        "state": state_dir() / "dotfiles" / "secrets.sha256",
    }


def _mise_env(paths_root: Path) -> tuple[str | None, int]:
    if "MISE_ENV" in os.environ:
        return os.environ["MISE_ENV"], 0
    result = run(
        [
            "mise",
            "exec",
            "--",
            "sh",
            "-c",
            'printf %s "${MISE_ENV-}"',
        ],
        cwd=paths_root,
        env={"MISE_EXEC_AUTO_INSTALL": "false"},
    )
    if result.returncode != 0:
        log(
            PREFIX,
            "cannot read the environment set from mise; run: "
            "mise exec -- sh scripts/decrypt-secrets.sh",
        )
        return None, 1
    return result.stdout, 0


def _work(env_set: str) -> bool:
    return "work" in env_set.split(",") or uname_s() == "Darwin"


def _remove_work_files(paths: dict[str, Path]) -> None:
    for name in (
        "opencode_env",
        "opencode_remote",
        "opencode_assistant",
        "ssh_key",
        "zellij_token",
        "caldav_password",
        "state",
        "token",
    ):
        paths[name].unlink(missing_ok=True)
    config = config_root()
    for relative in (
        "sops/fido2-identity.txt",
        "sops/keys.age",
        "sops/age/keys.txt",
    ):
        (config / relative).unlink(missing_ok=True)
    ssh = home() / ".ssh"
    if ssh.is_dir():
        for handle in ssh.glob("id_smortress_sudo*"):
            handle.unlink(missing_ok=True)


def _unescape_ssh(value: str) -> str:
    if "\\" not in value:
        return value
    escapes = {"n": "\n", "r": "\r", "t": "\t", "\\": "\\", '"': '"', "'": "'"}
    result: list[str] = []
    index = 0
    while index < len(value):
        character = value[index]
        if character == "\\" and index + 1 < len(value):
            following = value[index + 1]
            if following in escapes:
                result.append(escapes[following])
                index += 2
                continue
        result.append(character)
        index += 1
    return "".join(result)


def _lookup(document: dict[str, Any], path: tuple[str, ...]) -> str:
    current: Any = document
    for segment in path:
        if not isinstance(current, dict):
            return ""
        current = current.get(segment)
    return current if isinstance(current, str) else ""


def _managed_values(document: dict[str, Any]) -> dict[str, str]:
    """Read the managed dotfiles outputs from one decrypted central document."""
    return {
        "tinyfish": _lookup(document, TINYFISH_KEY),
        "github": _lookup(document, GITHUB_KEY),
        "opencode_remote": _lookup(document, OPENCODE_REMOTE_KEY),
        "assistant": _lookup(document, ASSISTANT_KEY),
        "ssh": _unescape_ssh(_lookup(document, SSH_KEY)),
        "zellij": _lookup(document, ZELLIJ_KEY),
        "caldav": _lookup(document, CALDAV_KEY),
    }


def _load_document(vault: Path, env: dict[str, str]) -> dict[str, Any] | None:
    decrypted = run(
        ["sops", "--decrypt", "--output-type", "json", str(vault)],
        env=env,
    )
    if decrypted.returncode != 0:
        log(PREFIX, f"sops could not decrypt {vault}")
        return None
    try:
        document = json.loads(decrypted.stdout)
    except json.JSONDecodeError:
        log(PREFIX, f"sops did not return a JSON document for {vault}")
        return None
    if not isinstance(document, dict):
        log(PREFIX, f"sops did not return a mapping for {vault}")
        return None
    return document


def _marker_ok(path: Path, marker: str, *, allow_none: bool) -> bool:
    if marker == "none" or marker.endswith(":none"):
        return allow_none
    if marker not in {"tinyfish", "yes"}:
        return False
    if not path.is_file() or path.stat().st_size == 0:
        return False
    os.chmod(path, 0o600)
    return True


def _cache_satisfied(state_line: str, paths: dict[str, Path], env_set: str) -> bool:
    if not state_line:
        return False
    fields = state_line.split()
    if len(fields) == 8:
        # Legacy marker files led with the old ciphertext digest; ignore it and
        # map the old token marker to the current present/absent marker.
        fields = fields[1:]
        token = fields[0]
        fields[0] = "none" if token == "none" or token.endswith(":none") else "yes"
    if len(fields) != 7:
        return False
    (
        token_marker,
        ssh_marker,
        zellij_marker,
        opencode_marker,
        remote_marker,
        assistant_marker,
        caldav_marker,
    ) = fields
    desktop = "desktop-linux" in env_set.split(",")
    if caldav_marker == "skipped":
        caldav_ok = not desktop
    else:
        caldav_ok = _marker_ok(paths["caldav_password"], caldav_marker, allow_none=True)
    checks = (
        _marker_ok(paths["token"], token_marker, allow_none=True),
        _marker_ok(paths["ssh_key"], ssh_marker, allow_none=False),
        _marker_ok(paths["zellij_token"], zellij_marker, allow_none=True),
        _marker_ok(paths["opencode_env"], opencode_marker, allow_none=False),
        _marker_ok(paths["opencode_remote"], remote_marker, allow_none=True),
        _marker_ok(paths["opencode_assistant"], assistant_marker, allow_none=True),
        caldav_ok,
    )
    return all(checks)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prune", action="store_true")
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="decrypt and reinstall outputs even when every output is present",
    )
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    paths = _paths()
    env_set, status = _mise_env(state_root())
    if status:
        return status
    assert env_set is not None

    if _work(env_set):
        _remove_work_files(paths)
        log(PREFIX, "work machine: removed the vault outputs and installed none")
        return 0

    if not paths["vault"].is_file():
        return 0

    state_line = (
        paths["state"].read_text(encoding="utf-8").strip() if paths["state"].is_file() else ""
    )
    if not args.prune and not args.refresh and _cache_satisfied(state_line, paths, env_set):
        return 0

    keycmd = home() / ".local" / "bin" / "sops-age-key"
    if keycmd.is_file() and os.access(keycmd, os.X_OK):
        check = run([str(keycmd), "--check"])
        if check.returncode != 0:
            reason = (check.stdout + check.stderr).strip() or "unknown"
            log(PREFIX, f"no usable SOPS identity: {reason}")
            log(PREFIX, "leaving the secrets alone")
            return 0
    elif not os.access(paths["key"], os.R_OK):
        log(PREFIX, f"no {paths['key']} on this machine; leaving the secrets alone")
        return 0

    env = {}
    if keycmd.is_file() and os.access(keycmd, os.X_OK):
        env["SOPS_AGE_KEY_CMD"] = os.environ.get("SOPS_AGE_KEY_CMD", str(keycmd))
    env["FIDO2_HMAC_PQ"] = os.environ.get("FIDO2_HMAC_PQ", "1")
    document = _load_document(paths["vault"], env)
    if document is None:
        return 1
    values = _managed_values(document)

    tinyfish = values["tinyfish"]
    ssh_key = values["ssh"]
    if not tinyfish or not ssh_key:
        log(
            PREFIX,
            f"{paths['vault']} needs {'.'.join(TINYFISH_KEY)} and {'.'.join(SSH_KEY)}; "
            "leaving the secrets alone",
        )
        return 1

    write_private(paths["opencode_env"], f"TINYFISH_API_KEY={tinyfish}\n")
    opencode_marker = "tinyfish"

    def optional(name: str, value: str, key: tuple[str, ...]) -> str:
        if value:
            write_private(paths[name], value + "\n")
            return "yes"
        if args.prune:
            paths[name].unlink(missing_ok=True)
            log(PREFIX, f"{paths['vault']} has no {'.'.join(key)}; removed {paths[name]}")
        return "none"

    opencode_remote_marker = optional(
        "opencode_remote", values["opencode_remote"], OPENCODE_REMOTE_KEY
    )
    opencode_assistant_marker = optional("opencode_assistant", values["assistant"], ASSISTANT_KEY)
    write_private(paths["ssh_key"], ssh_key + "\n")
    ssh_key_marker = "yes"
    zellij_marker = optional("zellij_token", values["zellij"], ZELLIJ_KEY)

    caldav_marker = "skipped"
    if "desktop-linux" in env_set.split(","):
        caldav_marker = optional("caldav_password", values["caldav"], CALDAV_KEY)

    token_marker = "none"
    if values["github"]:
        write_private(paths["token"], values["github"] + "\n")
        token_marker = "yes"
    elif args.prune:
        paths["token"].unlink(missing_ok=True)
        log(PREFIX, f"{paths['vault']} has no {'.'.join(GITHUB_KEY)}; removed {paths['token']}")
    else:
        log(
            PREFIX,
            f"{paths['vault']} has no {'.'.join(GITHUB_KEY)}; leaving {paths['token']} in place "
            "(--prune removes it)",
        )

    state_text = (
        f"{token_marker} {ssh_key_marker} {zellij_marker} {opencode_marker} "
        f"{opencode_remote_marker} {opencode_assistant_marker} {caldav_marker}\n"
    )
    paths["state"].parent.mkdir(parents=True, exist_ok=True)
    paths["state"].write_text(state_text, encoding="utf-8")
    log(PREFIX, "wrote the managed outputs from the central vault")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
