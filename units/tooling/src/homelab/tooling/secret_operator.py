"""Operator commands for editing, staging, rotating and deriving secrets.

`secrets-operator` is the one operator path for a boot secret; `cloudflare-derive`
rewrites the boot bundle's `.r2` from the Cloudflare credential bundle. Both
refuse to print decrypted values.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from .secrets import (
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
        print(f"secrets-index: {name} is not an output or bundle", file=sys.stderr)
        return None
    return bundle


def _ciphertext_path(root: Path, bundle: str) -> Path | None:
    path = root / "units" / "secrets" / "state" / bundle
    if path.is_file():
        return path
    _die("secrets-operator", f"ciphertext for {bundle} is missing")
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
    stage_dst = _env_default("SMORTRESS_SECRETS_SRC", "/var/lib/homelab/secrets")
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
        path = _ciphertext_path(root, bundle)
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
        source = _ciphertext_path(root, bundle)
        if source is None:
            return 1
        code = _as_root(["install", "-d", "-m", "0700", stage_dst], root_cmd)
        if code != 0:
            return code
        code = _as_root(
            [
                "install",
                "-m",
                "0600",
                "-o",
                stage_owner,
                "-g",
                stage_group,
                str(source),
                f"{stage_dst}/{bundle}",
            ],
            root_cmd,
        )
        if code != 0:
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
        source = _ciphertext_path(root, bundle)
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
        ):
            code = call()
            if code != 0:
                return code
        return 0

    return usage()


def _sops_extract(
    sops_bin: str, source: Path, expression: str, *, suppress_errors: bool = False
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        [sops_bin, "-d", "--extract", expression, str(source)],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0 and not suppress_errors:
        detail = result.stderr.strip()
        if detail:
            print(detail, file=sys.stderr)
    return result


def _cloudflare_derive_command(argv: list[str]) -> int:
    del argv
    root = find_checkout_root()
    source = Path(
        _env_default(
            "CLOUDFLARE_SECRETS_FILE", str(root / "units" / "secrets" / "state" / "cloudflare.json")
        )
    )
    boot = Path(
        _env_default(
            "SMORTRESS_BOOT_BUNDLE", str(root / "units" / "secrets" / "state" / "boot.json")
        )
    )
    config = Path(_env_default("SMORTRESS_SOPS_CONFIG", str(root / ".sops.yaml")))
    sops_bin = _env_default("SOPS_BIN", "sops")

    for path in (source, boot, config):
        if not os.access(path, os.R_OK):
            _die("cloudflare-derive", f"cannot read {path}")
            return 1

    key_id_result = _sops_extract(sops_bin, source, '["restic-backup-rw-access-key-id"]')
    if key_id_result.returncode != 0:
        return key_id_result.returncode
    key_secret_result = _sops_extract(sops_bin, source, '["restic-backup-rw-secret-access-key"]')
    if key_secret_result.returncode != 0:
        return key_secret_result.returncode
    key_id = key_id_result.stdout.rstrip("\n")
    key_secret = key_secret_result.stdout.rstrip("\n")
    if not re.fullmatch(r"[0-9a-f]{32}", key_id):
        _die(
            "cloudflare-derive",
            "restic-backup-rw-access-key-id is not 32 hex characters",
        )
        return 1
    if not re.fullmatch(r"[0-9a-f]{64}", key_secret):
        _die(
            "cloudflare-derive",
            "restic-backup-rw-secret-access-key is not 64 hex characters",
        )
        return 1

    try:
        with tempfile.TemporaryDirectory(prefix="cloudflare-derive.") as tmp_name:
            tmp = Path(tmp_name)
            decrypt = subprocess.run(
                [sops_bin, "-d", "--input-type", "json", "--output-type", "json", str(boot)],
                capture_output=True,
                text=True,
            )
            if decrypt.returncode != 0:
                raise RuntimeError(decrypt.stderr.strip() or f"sops could not decrypt {boot}")
            try:
                document = json.loads(decrypt.stdout)
            except json.JSONDecodeError as exc:
                raise RuntimeError(f"{boot} did not decrypt to JSON: {exc}") from exc
            if not isinstance(document, dict):
                raise RuntimeError(f"{boot} did not decrypt to a JSON object")
            document["r2"] = {
                "r2_access_key_id": key_id,
                "r2_secret_access_key": key_secret,
            }
            document.pop("acme", None)
            next_json = tmp / "next.json"
            next_json.write_text(json.dumps(document), encoding="utf-8")
            os.chmod(next_json, 0o600)
            encrypt = subprocess.run(
                [
                    sops_bin,
                    "--config",
                    str(config),
                    "--encrypt",
                    "--input-type",
                    "json",
                    "--output-type",
                    "json",
                    "--filename-override",
                    str(boot),
                    str(next_json),
                ],
                capture_output=True,
            )
            if encrypt.returncode != 0:
                detail = encrypt.stderr.decode("utf-8", "replace").strip()
                raise RuntimeError(detail or "sops encrypt failed")
            next_enc = tmp / "next.enc"
            next_enc.write_bytes(encrypt.stdout)
            os.chmod(next_enc, 0o644)
            check = subprocess.run(
                [
                    sops_bin,
                    "-d",
                    "--input-type",
                    "json",
                    "--output-type",
                    "json",
                    "--extract",
                    '["r2"]["r2_access_key_id"]',
                    str(next_enc),
                ],
                capture_output=True,
                text=True,
            )
            if check.returncode != 0:
                raise RuntimeError(
                    check.stderr.strip() or "sops could not verify the derived bundle"
                )
            if check.stdout.rstrip("\n") != key_id:
                raise RuntimeError("the derived bundle did not round-trip")
            shutil.move(str(next_enc), str(boot))
    except (RuntimeError, OSError) as exc:
        _die("cloudflare-derive", str(exc))
        return 1

    _say("cloudflare-derive", f"derived {boot} .r2 from {source}")
    _say("cloudflare-derive", "next: homelab-tooling secrets-operator stage boot.json")
    return 0


def secrets_operator_command(argv: list[str]) -> int:
    return _secrets_operator_command(argv)


def cloudflare_derive_command(argv: list[str]) -> int:
    return _cloudflare_derive_command(argv)


COMMANDS = {
    "secrets-operator": secrets_operator_command,
    "cloudflare-derive": cloudflare_derive_command,
}
