"""Operator commands for editing, staging, rotating and rekeying secrets.

`secrets-operator` is the one operator path for the central vault; it refuses
to print decrypted values. Boot outputs are projected into the host-staged
age-encrypted bundle by `boot-secrets render` as part of `stage` and `rotate`,
so rotating a boot credential requires no bootc rebuild.
"""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

from . import boot_secrets
from .secrets import (
    BOOT_BUNDLE,
    check_secrets,
    find_checkout_root,
    index_bundle,
    index_consumers,
    index_list_lines,
    load_index,
    sops_policy_command,
)

OPERATOR_USAGE = """\
usage: homelab-tooling secrets-operator list
       homelab-tooling secrets-operator edit <output>
       homelab-tooling secrets-operator stage <output-or-bundle> [--no-restart]
       homelab-tooling secrets-operator rotate <output>
       homelab-tooling secrets-operator rekey [--rotate]
       homelab-tooling secrets-operator verify
"""


def _say(prog: str, message: str) -> None:
    print(f"{prog}: {message}")


def _die(prog: str, message: str) -> None:
    print(f"{prog}: {message}", file=sys.stderr)


def _env_default(name: str, default: str) -> str:
    return os.environ.get(name) or default


def _resolve_bundle(index: dict, name: str) -> str | None:
    bundle = index_bundle(index, name)
    if bundle is None:
        print(f"secrets-operator: {name} is not an output or bundle", file=sys.stderr)
        return None
    if bundle != BOOT_BUNDLE:
        print(f"secrets-operator: {name} resolves to unknown bundle {bundle!r}", file=sys.stderr)
        return None
    return bundle


def _central_vault(root: Path) -> Path | None:
    path = root / "units" / "materia" / "state" / "secrets" / "vault.yml"
    if path.is_file():
        return path
    _die("secrets-operator", "the central vault ciphertext is missing")
    return None


def _as_root(args: list[str], root_cmd: str) -> int:
    if os.geteuid() == 0 or not root_cmd:
        command = args
    else:
        command = [*shlex.split(root_cmd), *args]
    return subprocess.run(command).returncode


def _secrets_operator_command(argv: list[str]) -> int:
    root = find_checkout_root()
    index_path = Path(
        _env_default(
            "SMORTRESS_SECRETS_INDEX", str(root / "units" / "secrets" / "state" / "index.json")
        )
    )
    sops_bin = _env_default("SOPS_BIN", "sops")
    age_bin = _env_default("AGE_BIN", "age")
    stage_dst = _env_default(
        "SMORTRESS_BOOT_SECRETS_DEST",
        _env_default(
            "SMORTRESS_BOOT_SECRETS",
            _env_default("SMORTRESS_SECRETS_SRC", "/var/lib/homelab/boot-secrets"),
        ),
    )
    systemctl_bin = _env_default("SMORTRESS_SYSTEMCTL", "systemctl")
    root_cmd = os.environ["SMORTRESS_ROOT_CMD"] if "SMORTRESS_ROOT_CMD" in os.environ else "sudo"
    stage_owner = _env_default("SMORTRESS_STAGE_OWNER", "root")
    stage_group = _env_default("SMORTRESS_STAGE_GROUP", "root")

    if not argv:
        print(OPERATOR_USAGE, file=sys.stderr, end="")
        return 2
    command, args = argv[0], argv[1:]

    def usage() -> int:
        print(OPERATOR_USAGE, file=sys.stderr, end="")
        return 2

    if command == "list":
        index = load_index(index_path)
        for line in index_list_lines(index):
            print(line)
        return 0

    if command == "edit":
        if len(args) != 1:
            return usage()
        if os.geteuid() == 0:
            _die(
                "secrets-operator", "edit as the operator, not as root (root holds the machine key)"
            )
            return 1
        index = load_index(index_path)
        bundle = _resolve_bundle(index, args[0])
        if bundle is None:
            return 1
        path = _central_vault(root)
        if path is None:
            return 1
        return subprocess.run([sops_bin, str(path)]).returncode

    if command == "stage":
        if not args:
            return usage()
        name = args[0]
        restart = True
        for option in args[1:]:
            if option == "--no-restart":
                restart = False
            else:
                return usage()
        index = load_index(index_path)
        bundle = _resolve_bundle(index, name)
        if bundle is None:
            return 1
        if _central_vault(root) is None:
            return 1
        with tempfile.TemporaryDirectory(prefix="homelab-boot-secrets.") as scratch:
            staged = Path(scratch) / "boot-secrets"
            try:
                boot_secrets.render_bundle(
                    root,
                    index_path=index_path,
                    vault_path=root / "units" / "materia" / "state" / "secrets" / "vault.yml",
                    output_path=staged,
                    sops_bin=sops_bin,
                    age_bin=age_bin,
                )
            except (boot_secrets.BootSecretsError, OSError) as exc:
                _die("secrets-operator", str(exc))
                return 1
            parent = Path(stage_dst).parent
            if not parent.exists():
                code = _as_root(["install", "-d", "-m", "0711", str(parent)], root_cmd)
                if code != 0:
                    return code
            staged_tmp = f"{stage_dst}.new"
            code = _as_root(
                [
                    "install",
                    "-m",
                    "0600",
                    "-o",
                    stage_owner,
                    "-g",
                    stage_group,
                    str(staged),
                    staged_tmp,
                ],
                root_cmd,
            )
            if code != 0:
                return code
            code = _as_root(["mv", "-f", staged_tmp, stage_dst], root_cmd)
            if code != 0:
                _as_root(["rm", "-f", staged_tmp], root_cmd)
                return code
        _say("secrets-operator", f"staged {bundle} into {stage_dst}")
        if restart:
            code = _as_root([systemctl_bin, "restart", "sops-decrypt.service"], root_cmd)
            if code != 0:
                return code
            _say("secrets-operator", "restarted sops-decrypt.service")
        _say("secrets-operator", "restart the consumers that read this bundle:")
        for line in index_consumers(index, bundle):
            print(line)
        return 0

    if command == "rotate":
        if len(args) != 1:
            return usage()
        index = load_index(index_path)
        bundle = _resolve_bundle(index, args[0])
        if bundle is None:
            return 1
        source = _central_vault(root)
        if source is None:
            return 1
        result = subprocess.run(
            [sops_bin, "--config", str(root / ".sops.yaml"), "rotate", "--in-place", str(source)]
        )
        if result.returncode != 0:
            return result.returncode
        _say("secrets-operator", f"generated a new data key for {source}")
        return _secrets_operator_command(["stage", args[0]])

    if command == "rekey":
        return sops_policy_command(["rekey", "--repo", str(root), *args])

    if command == "verify":
        for call in (
            lambda: sops_policy_command(["check", "--repo", str(root)]),
            lambda: check_secrets(root, shadow=False),
            lambda: check_secrets(root, shadow=True),
            lambda: boot_secrets.boot_secrets_command(["check", "--repo", str(root)]),
        ):
            code = call()
            if code != 0:
                return code
        return 0

    return usage()


def secrets_operator_command(argv: list[str]) -> int:
    return _secrets_operator_command(argv)


COMMANDS = {
    "secrets-operator": secrets_operator_command,
}
