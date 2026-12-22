"""Render a Butane source into an Ignition config.

The smortress template reads operator files and the account hash ciphertext;
the edge document is public and carries no account or secret.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from ._common import CliExit, env_default, load_shell_env, repo_root
from .home_layout import home

PROG = "render-ignition"
HASH_CIPHERTEXT_REL = "units/materia/state/secrets/vault.yml"
FIXTURE_HASH = "$6$synthetic$aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
DERIVED_IMAGE_RE = re.compile(
    r"^[a-z0-9][a-z0-9./-]*(:[A-Za-z0-9][A-Za-z0-9._-]*|@sha256:[0-9a-f]{64})$"
)
DISK_RE = re.compile(r"^/dev/disk/by-id/[A-Za-z0-9._:-]+$")
HASH_RE = re.compile(r"^\$6\$[^$]{1,16}\$[./A-Za-z0-9]{86}$")
TANG_URL_RE = re.compile(r"^https?://[A-Za-z0-9.:-]+$")
THUMBPRINT_RE = re.compile(r"^[A-Za-z0-9_-]{43}$")
PLACEHOLDER_RE = re.compile(r"@[A-Z_]+@")


def _die(message: str) -> None:
    print(f"{PROG}: {message}", file=sys.stderr)
    raise CliExit(1)


def _usage() -> None:
    print(
        """usage: render-ignition [--check] [--synthetic] [--stock] [--no-account] [--output FILE]
  --check      validate with butane instead of writing output
  --synthetic  use committed fixtures; no units/hosts/server/state/ignition/operator values required
  --stock      uCore installer media only: install onto the base and drop the
               autorebase units. Plain FCOS media MUST keep them.
  --no-account render units/hosts/edge/state/ignition/edge.bu: the public, committed edge document.
               No console account, no sops, no fixture fallback, and the image
               reference must come from EDGE_REF (<registry>/<repo>:<tag> or
               <registry>/<repo>@sha256:<digest>).
  --output     output path (default: units/hosts/server/state/ignition/smortress.ign, or
               units/hosts/edge/state/ignition/edge.json with --no-account)""",
        file=sys.stderr,
    )
    raise CliExit(2)


def _require_file(path: Path) -> None:
    try:
        if path.is_file() and path.stat().st_size > 0:
            return
    except OSError:
        pass
    _die(f"missing or empty operator file: {path}")


def _read_line(path: Path) -> str:
    try:
        with path.open("r", encoding="utf-8") as handle:
            line = handle.readline()
    except OSError:
        return ""
    return line[:-1] if line.endswith("\n") else line


def _strip_ref(reference: str) -> str:
    if "@sha256:" in reference:
        reference = reference.split("@sha256:", 1)[0]
    if ":" in reference:
        reference = reference.rsplit(":", 1)[0]
    return reference


def _main(argv: list[str]) -> int:
    check = False
    synthetic = False
    stock = False
    no_account = False
    output = ""
    index = 0
    while index < len(argv):
        arg = argv[index]
        if arg == "--check":
            check = True
        elif arg == "--synthetic":
            synthetic = True
        elif arg == "--stock":
            stock = True
        elif arg == "--no-account":
            no_account = True
        elif arg == "--output":
            if index + 1 >= len(argv):
                print(f"{PROG}: --output needs a value", file=sys.stderr)
                return 1
            index += 1
            output = argv[index]
        elif arg in {"-h", "--help"}:
            _usage()
        else:
            _usage()
        index += 1

    repo = repo_root()
    if not output:
        if no_account:
            output = str(repo / "units/hosts/edge/state/ignition/edge.json")
        else:
            output = str(repo / "units/hosts/server/state/ignition/smortress.ign")

    butane = env_default("BUTANE", "butane")
    if shutil.which(butane) is None:
        print("butane is not installed; install butane or set BUTANE", file=sys.stderr)
        return 1
    sops_bin = env_default("SOPS_BIN", "sops")
    hash_ciphertext = repo / HASH_CIPHERTEXT_REL

    if no_account and synthetic:
        _die(
            "--no-account refuses --synthetic: the edge document is published, so a fixture "
            "render would commit a digest no image was pushed to"
        )
    if no_account and stock:
        _die(
            "--no-account refuses --stock: the edge install rebases onto the published edge "
            "digest, not onto the base"
        )

    pins = load_shell_env(repo / "units/platform/state/pins.env")
    server_facts = load_shell_env(repo / "units/platform/state/hosts.d/server.env")
    ucore_image = pins.get("UCORE_IMAGE", "")
    image_repo = server_facts.get("IMAGE_REPO", "")

    tmp = Path(tempfile.mkdtemp(prefix="render-ignition."))
    try:
        template = repo / "units/hosts/server/state/ignition/smortress.bu"
        derived_image = ""
        disk = ""
        password_hash = ""
        tang_url = ""
        tang_thumbprint = ""
        sops_error = ""
        require_missing = False
        del require_missing

        if no_account:
            template = repo / "units/hosts/edge/state/ignition/edge.bu"
            _require_file(template)
            cosign = repo / "units/platform/state/containers/cosign.pub"
            if not cosign.is_file() or cosign.stat().st_size == 0:
                _die(
                    "units/platform/state/containers/cosign.pub is missing; the document "
                    "installs it as the key its policy trusts"
                )
            derived_image = os.environ.get("EDGE_REF", "")
            if not derived_image:
                _die(
                    "--no-account needs EDGE_REF=<registry>/<repo>:<tag>: the published edge "
                    "reference, `:latest` after the signature verifies"
                )
            if "@SMORES_PASSWORD_HASH@" in template.read_text(encoding="utf-8"):
                _die(
                    f"{template} carries an account hash placeholder; the edge document has no "
                    "account, and the only values that could fill it are a sops decrypt or a fixture"
                )
        elif synthetic:
            template = tmp / "units/hosts/server/state/ignition/smortress.bu"
            template.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(repo / "units/hosts/server/state/ignition/smortress.bu", template)
            derived_image = f"{image_repo}@sha256:{'0' * 64}"
            disk = "/dev/disk/by-id/nvme-SyntheticDisk"
            password_hash = FIXTURE_HASH
            tang_url = "http://10.0.0.193:7654"
            tang_thumbprint = "A" * 43
        else:
            _require_file(repo / "units/platform/state/containers/cosign.pub")
            operator = repo / "units/hosts/server/state/ignition/operator"
            for name in (
                "derived-image",
                "disk",
                "tang-thumbprint",
                "ssh_authorized_keys",
                "boot-secrets",
            ):
                _require_file(operator / name)
            if shutil.which(sops_bin) is None:
                _die("sops is not installed; install sops or set SOPS_BIN")
            if stock:
                if shutil.which("skopeo") is None:
                    _die("--stock resolves the uCore tag to a digest; install skopeo")
                inspected = subprocess.run(
                    ["skopeo", "inspect", "--format", "{{.Digest}}", f"docker://{ucore_image}"],
                    stdout=subprocess.PIPE,
                    text=True,
                    check=False,
                )
                if inspected.returncode != 0:
                    _die(
                        f"cannot resolve {ucore_image} to a digest; the installer must boot a digest"
                    )
                base_digest = inspected.stdout.rstrip("\n")
                derived_image = f"{ucore_image.split(':', 1)[0]}@{base_digest}"
            else:
                derived_image = _read_line(operator / "derived-image")
            disk = _read_line(operator / "disk")
            sops = subprocess.run(
                [
                    sops_bin,
                    "--decrypt",
                    "--extract",
                    '["hosts"]["server"]["smores"]["password_hash"]',
                    str(hash_ciphertext),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            if sops.returncode == 0:
                password_hash = sops.stdout.rstrip("\n")
            else:
                sops_error = sops.stderr
                if check:
                    password_hash = FIXTURE_HASH
                    print(
                        f"{PROG}: warning: could not read the account hash from "
                        f"{HASH_CIPHERTEXT_REL}",
                        file=sys.stderr,
                    )
                    print(
                        f"{PROG}: warning: --check validates the template with a fixture hash; "
                        "the install render needs the ciphertext and an age identity",
                        file=sys.stderr,
                    )
                else:
                    for line in sops_error.splitlines():
                        print(f"  {line}", file=sys.stderr)
                    _die(
                        f"cannot read the smores password hash from {HASH_CIPHERTEXT_REL}; "
                        "mint it with sops (units/hosts/server/runbook.md) and re-run with "
                        "SOPS_AGE_KEY_FILE pointing at the admin identity"
                    )
            tang_url = "http://10.0.0.193:7654"
            if (operator / "tang-url").is_file() and (operator / "tang-url").stat().st_size > 0:
                tang_url = _read_line(operator / "tang-url")
            tang_thumbprint = _read_line(operator / "tang-thumbprint")
            _require_file(operator / "ssh_authorized_keys")

        if not DERIVED_IMAGE_RE.fullmatch(derived_image):
            _die(
                "derived image must be <registry>/<repo>:<tag> or "
                f"<registry>/<repo>@sha256:<digest>: {derived_image}"
            )
        if not stock and _strip_ref(derived_image) == _strip_ref(ucore_image):
            _die(
                "derived image is the uCore base itself; publish the derived image first, "
                "or use --stock on uCore installer media"
            )
        if not no_account:
            if not DISK_RE.fullmatch(disk):
                _die(f"disk must be a /dev/disk/by-id path: {disk}")
            if not HASH_RE.fullmatch(password_hash):
                _die("the smores password hash must be sha512crypt (openssl passwd -6)")
            if not TANG_URL_RE.fullmatch(tang_url):
                _die(f"Tang URL must be http(s)://host:port: {tang_url}")
            if not THUMBPRINT_RE.fullmatch(tang_thumbprint):
                _die(f"Tang thumbprint must be 43 base64url characters: {tang_thumbprint}")

        files_dir = tmp / "files"
        for directory in (
            "units/platform/state/containers/registries.d",
            "units/platform/state/ssh/authorized-keys.d",
            "units/hosts/server/state/ignition/operator",
        ):
            (files_dir / directory).mkdir(parents=True, exist_ok=True)
        policy = subprocess.run(
            [str(repo / "units/platform/state/containers/render-policy.sh"), "server"],
            stdout=subprocess.PIPE,
            text=True,
            check=False,
        )
        policy_out = files_dir / "units/platform/state/containers/policy.json"
        policy_out.write_text(policy.stdout, encoding="utf-8")
        if policy.returncode != 0:
            return policy.returncode
        shutil.copyfile(
            repo / "units/platform/state/containers/registries.d/ghcr.io-homelab.yaml",
            files_dir / "units/platform/state/containers/registries.d/ghcr.io-homelab.yaml",
        )
        shutil.copyfile(
            repo / "units/platform/state/ssh/authorized-keys.d/smores",
            files_dir / "units/platform/state/ssh/authorized-keys.d/smores",
        )
        shutil.copyfile(
            repo / "units/platform/state/ssh/authorized-keys.d/warpgate",
            files_dir / "units/platform/state/ssh/authorized-keys.d/warpgate",
        )
        shutil.copyfile(
            repo / "units/platform/state/containers/cosign.pub",
            files_dir / "units/platform/state/containers/cosign.pub",
        )
        if synthetic:
            (
                files_dir / "units/hosts/server/state/ignition/operator/ssh_authorized_keys"
            ).write_text(
                "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFixtureOnlyForButaneValidation "
                "homelab-fixture\n",
                encoding="utf-8",
            )
            (files_dir / "units/hosts/server/state/ignition/operator/boot-secrets").write_text(
                "age-encryption.org/v1\n--- synthetic-fixture-not-a-key ---\n",
                encoding="utf-8",
            )
        elif not no_account:
            shutil.copyfile(
                repo / "units/hosts/server/state/ignition/operator/ssh_authorized_keys",
                files_dir / "units/hosts/server/state/ignition/operator/ssh_authorized_keys",
            )
            shutil.copyfile(
                repo / "units/hosts/server/state/ignition/operator/boot-secrets",
                files_dir / "units/hosts/server/state/ignition/operator/boot-secrets",
            )

        work = tmp / template.name
        text = template.read_text(encoding="utf-8")
        text = text.replace("@DERIVED_IMAGE@", derived_image)
        if not no_account:
            text = text.replace("@DISK_BY_ID@", disk)
            text = text.replace("@SMORES_HOME@", home("smores"))
            text = text.replace("@SMORES_PASSWORD_HASH@", password_hash)
            text = text.replace("@TANG_URL@", tang_url)
            text = text.replace("@TANG_THUMBPRINT@", tang_thumbprint)
        if stock:
            filtered: list[str] = []
            skipping = False
            for line in text.splitlines(keepends=True):
                if "# BEGIN AUTOREBASE" in line:
                    skipping = True
                if not skipping:
                    filtered.append(line)
                if skipping and "# END AUTOREBASE" in line:
                    skipping = False
            text = "".join(filtered)
            if "rpm-ostree rebase" in text:
                _die("--stock left an autorebase unit in the rendered config")
        placeholders = [
            (number, line)
            for number, line in enumerate(text.splitlines(), start=1)
            if PLACEHOLDER_RE.search(line)
        ]
        if placeholders:
            for number, line in placeholders:
                print(f"{number}:{line}", file=sys.stderr)
            _die("unsubstituted placeholder remains")
        work.write_text(text, encoding="utf-8")

        version = subprocess.run(
            [butane, "--version"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            check=False,
        )
        if "0.29." not in (version.stdout or ""):
            print(f"{PROG}: warning: butane is not the pinned 0.29.x", file=sys.stderr)

        if check:
            checked = subprocess.run(
                [butane, "--check", "--strict", "--files-dir", str(files_dir), str(work)],
                check=False,
            )
            if checked.returncode != 0:
                return checked.returncode
            print(f"{PROG}: butane accepted {template}")
            return 0

        rendered = subprocess.run(
            [butane, "--pretty", "--strict", "--files-dir", str(files_dir), str(work)],
            stdout=subprocess.PIPE,
            check=False,
        )
        if rendered.returncode != 0:
            return rendered.returncode
        if no_account:
            output_path = Path(output)
            output_path.write_bytes(rendered.stdout)
            os.chmod(output_path, 0o644)
            print(f"wrote {output}", file=sys.stderr)
            digest = hashlib.sha512(rendered.stdout).hexdigest()
            print(f"sha512 {output}: sha512-{digest}", file=sys.stderr)
            print(
                "next: pass that value as --ignition-hash on the install line in "
                'units/hosts/edge/runbook.md, "Install the edge from the live ISO"',
                file=sys.stderr,
            )
            return 0

        output_path = Path(output)
        output_path.write_bytes(rendered.stdout)
        os.chmod(output_path, 0o600)
        print(f"wrote {output}", file=sys.stderr)
        print(
            f"next: sudo coreos-installer install {disk} --ignition-file {output} "
            "--append-karg ip=dhcp --append-karg rd.neednet=1",
            file=sys.stderr,
        )
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def command(argv: list[str]) -> int:
    try:
        return _main(argv)
    except CliExit as exc:
        return exc.code


COMMANDS = {"render-ignition": command}
