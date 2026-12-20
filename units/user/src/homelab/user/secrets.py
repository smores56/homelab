"""Decrypt the user-domain SOPS cipher into the files its consumers read.

The canonical policy lives in ``homelab-tooling``; this module only applies the
``dotfiles`` profile to one checkout's ciphertext and maintains a marker cache
so an unchanged cipher does not prompt for a YubiKey touch on every bootstrap.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from .common import (
    config_root,
    digest_file,
    home,
    log,
    run,
    state_dir,
    state_root,
    uname_s,
    write_private,
)

PREFIX = "secrets"
PAT_NAME = "GITHUB_PERSONAL_PAT"


def _cipher() -> Path:
    override = os.environ.get("DOTFILES_SECRETS")
    return Path(override) if override else state_root() / "secrets" / "dotfiles.json"


def _paths() -> dict[str, Path]:
    config = config_root()
    return {
        "cipher": _cipher(),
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


def _value_of(text: str, key: str) -> str:
    for line in text.splitlines():
        if line.startswith(f"{key}="):
            value = line[len(key) + 1 :].rstrip("\r")
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            return value
    return ""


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


def _marker_ok(path: Path, marker: str, *, allow_none: bool) -> bool:
    if marker == "none" or marker.endswith(":none"):
        return allow_none
    if not path.is_file() or path.stat().st_size == 0:
        return False
    os.chmod(path, 0o600)
    return marker in {"tinyfish", "yes", PAT_NAME}


def _cache_satisfied(state_line: str, want: str, paths: dict[str, Path]) -> bool:
    if not state_line:
        return False
    fields = state_line.split()
    if len(fields) != 8:
        return False
    (
        have,
        token_marker,
        ssh_marker,
        zellij_marker,
        opencode_marker,
        remote_marker,
        assistant_marker,
        caldav_marker,
    ) = fields
    if want != have:
        return False
    checks = (
        _marker_ok(paths["token"], token_marker, allow_none=True),
        _marker_ok(paths["ssh_key"], ssh_marker, allow_none=False),
        _marker_ok(paths["zellij_token"], zellij_marker, allow_none=True),
        _marker_ok(paths["opencode_env"], opencode_marker, allow_none=False),
        _marker_ok(paths["opencode_remote"], remote_marker, allow_none=True),
        _marker_ok(paths["opencode_assistant"], assistant_marker, allow_none=True),
        _marker_ok(paths["caldav_password"], caldav_marker, allow_none=True),
    )
    return all(checks)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prune", action="store_true")
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    paths = _paths()
    if not paths["cipher"].is_file():
        return 0

    env_set, status = _mise_env(state_root())
    if status:
        return status
    assert env_set is not None

    if _work(env_set):
        _remove_work_files(paths)
        log(PREFIX, "work machine: removed the cipher's secrets and installed none")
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

    want = digest_file(paths["cipher"])
    state_line = (
        paths["state"].read_text(encoding="utf-8").strip() if paths["state"].is_file() else ""
    )
    if not args.prune and _cache_satisfied(state_line, want, paths):
        return 0

    env = {}
    if keycmd.is_file() and os.access(keycmd, os.X_OK):
        env["SOPS_AGE_KEY_CMD"] = os.environ.get("SOPS_AGE_KEY_CMD", str(keycmd))
    env["FIDO2_HMAC_PQ"] = os.environ.get("FIDO2_HMAC_PQ", "1")
    decrypted = run(
        ["sops", "--decrypt", "--output-type", "dotenv", str(paths["cipher"])],
        env=env,
    )
    if decrypted.returncode != 0:
        log(PREFIX, f"sops could not decrypt {paths['cipher']}")
        return 1
    text = decrypted.stdout

    tinyfish = _value_of(text, "TINYFISH_API_KEY")
    ssh_key = _unescape_ssh(_value_of(text, "SMORTRESS_SSH_KEY"))
    zellij = _value_of(text, "ZELLIJ_WEB_TOKEN")
    pat = _value_of(text, PAT_NAME)
    opencode_password = _value_of(text, "OPENCODE_SERVICE_PASSWORD")
    assistant_password = _value_of(text, "OPENCODE_ASSISTANT_PASSWORD")

    if not tinyfish or not ssh_key:
        log(
            PREFIX,
            f"{paths['cipher']} needs TINYFISH_API_KEY and SMORTRESS_SSH_KEY; leaving the secrets alone",
        )
        return 1

    write_private(paths["opencode_env"], f"TINYFISH_API_KEY={tinyfish}\n")
    opencode_marker = "tinyfish"

    def optional(name: str, value: str, marker_name: str) -> str:
        if value:
            write_private(paths[name], value + "\n")
            return "yes"
        if args.prune:
            paths[name].unlink(missing_ok=True)
            log(PREFIX, f"{paths['cipher']} has no {marker_name}; removed {paths[name]}")
        return "none"

    opencode_remote_marker = optional(
        "opencode_remote", opencode_password, "OPENCODE_SERVICE_PASSWORD"
    )
    opencode_assistant_marker = optional(
        "opencode_assistant", assistant_password, "OPENCODE_ASSISTANT_PASSWORD"
    )
    write_private(paths["ssh_key"], ssh_key + "\n")
    ssh_key_marker = "yes"
    zellij_marker = optional("zellij_token", zellij, "ZELLIJ_WEB_TOKEN")

    caldav_marker = "none"
    if "desktop-linux" in env_set.split(","):
        caldav = _value_of(text, "FASTMAIL_CALENDAR_APP_PASSWORD")
        caldav_marker = optional("caldav_password", caldav, "FASTMAIL_CALENDAR_APP_PASSWORD")

    token_marker = f"{PAT_NAME}:none"
    if pat:
        write_private(paths["token"], pat + "\n")
        token_marker = PAT_NAME
    elif args.prune:
        paths["token"].unlink(missing_ok=True)
        log(PREFIX, f"{paths['cipher']} has no {PAT_NAME}; removed {paths['token']}")
    else:
        log(
            PREFIX,
            f"{paths['cipher']} has no {PAT_NAME}; leaving {paths['token']} in place "
            "(--prune removes it)",
        )

    state_text = (
        f"{want} {token_marker} {ssh_key_marker} {zellij_marker} {opencode_marker} "
        f"{opencode_remote_marker} {opencode_assistant_marker} {caldav_marker}\n"
    )
    paths["state"].parent.mkdir(parents=True, exist_ok=True)
    paths["state"].write_text(state_text, encoding="utf-8")
    log(
        PREFIX,
        "wrote the OpenCode search key, the two server passwords and the desktop credentials",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
