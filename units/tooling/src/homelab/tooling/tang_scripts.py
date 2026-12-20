"""Tang operator and runtime commands migrated from units/hosts/tang/state/scripts.

``tang-render-ignition`` avoids colliding with the deploy lane's
``render-ignition`` command: it renders only ``units/hosts/tang/state/ignition/tang.bu``.
``expected-thumbprint`` is also installed on the Tang image as a tiny shim so
the runbook can prove the staged key set on the Pi without copying a script.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from collections.abc import Mapping
from pathlib import Path

THUMBPRINT_MEMBERS = {
    "EC": ("crv", "kty", "x", "y"),
    "RSA": ("e", "kty", "n"),
    "oct": ("k", "kty"),
}

RENDER_USAGE = """usage: homelab-tooling tang-render-ignition [--check] [--operator-dir DIR] [--output FILE]
  --check         validate the rendered document with butane; write nothing
  --operator-dir  where piv-9a-key, wifi-psk and password-hash live
                  (default: units/hosts/tang/state/ignition/operator)
  --output        rendered document path (default: units/hosts/tang/state/ignition/tang.ign)"""

PROVISION_USAGE = """usage: homelab-tooling provision-sd [--media DEVICE] [--image FILE] [--target BOARD]
  --media   block device to write, such as /dev/sdX; omitted means verify only
  --image   an already-downloaded image; it is still hash-checked
  --target  arm-image-installer target (default: rpi3)"""


class _RenderError(Exception):
    """A rendered-input or template validation failure."""


def thumbprint(jwk: Mapping[str, object]) -> str:
    members = THUMBPRINT_MEMBERS.get(jwk.get("kty"))
    if members is None:
        raise ValueError(f"unsupported key type {jwk.get('kty')!r}")
    missing = [name for name in members if name not in jwk]
    if missing:
        raise ValueError(f"missing {', '.join(missing)}")
    canonical = json.dumps(
        {name: jwk[name] for name in members}, separators=(",", ":"), sort_keys=True
    )
    digest = hashlib.sha256(canonical.encode()).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def can_sign(jwk: Mapping[str, object]) -> bool:
    operations = jwk.get("key_ops") or []
    return isinstance(operations, list) and "sign" in operations and "verify" in operations


def file_stem(path: Path) -> str:
    name = path.name[1:] if path.name.startswith(".") else path.name
    return name.removesuffix(".jwk")


def read_keys(keys_dir: str) -> list[tuple[Path, dict[str, object]]]:
    directory = Path(keys_dir)
    try:
        paths = sorted(
            path for path in directory.iterdir() if path.is_file() and path.name.endswith(".jwk")
        )
    except OSError as error:
        raise ValueError(f"cannot read {directory}: {error.strerror}") from error
    if not paths:
        raise ValueError(f"no .jwk files in {directory}")
    keys: list[tuple[Path, dict[str, object]]] = []
    for path in paths:
        try:
            jwk = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError) as error:
            raise ValueError(f"cannot read {path}: {error}") from error
        if not isinstance(jwk, dict):
            raise ValueError(f"cannot read {path}: not a JSON object")
        keys.append((path, jwk))
    return keys


def expected_thumbprint_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="verify a Tang key set against an expected advert thumbprint"
    )
    parser.add_argument("--keys-dir", default="/var/db/tang")
    parser.add_argument("--expected", default="/etc/homelab/expected-thumbprint")
    args = parser.parse_args(argv)

    try:
        keys = read_keys(args.keys_dir)
        advertised: list[tuple[Path, str]] = []
        for path, jwk in keys:
            derived = thumbprint(jwk)
            if derived != file_stem(path):
                raise ValueError(
                    f"{path.name} is named {file_stem(path)} but its thumbprint is {derived}"
                )
            if not path.name.startswith(".") and can_sign(jwk):
                advertised.append((path, derived))
        if not advertised:
            raise ValueError(f"no advertised signing key in {args.keys_dir}")
        try:
            expected = "".join(Path(args.expected).read_text().split())
        except OSError as error:
            raise ValueError(f"cannot read {args.expected}: {error.strerror}") from error
        if not expected:
            raise ValueError(f"{args.expected} is empty")
        for path, derived in advertised:
            if derived == expected:
                print(f"{expected} matches {path.name}")
                return 0
        carried = ", ".join(f"{derived} ({path.name})" for path, derived in advertised)
        raise ValueError(
            f"{args.expected} holds {expected}; advertised signing keys carry {carried}"
        )
    except ValueError as error:
        print(f"expected-thumbprint: {error}", file=sys.stderr)
        return 1


def expected_thumbprint(argv: list[str]) -> int:
    try:
        return expected_thumbprint_main(argv)
    except SystemExit as error:
        code = error.code
        if code is None:
            return 0
        return code if isinstance(code, int) else 1


def _repo_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "units" / "hosts" / "tang" / "state" / "ignition" / "tang.bu").is_file():
            return parent
    return Path.cwd()


def _tang_host_dir(host_dir: Path | None = None) -> Path:
    if host_dir is not None:
        return Path(host_dir)
    return _repo_root() / "units" / "hosts" / "tang" / "state"


def _nonempty(path: Path) -> bool:
    try:
        return path.is_file() and path.stat().st_size > 0
    except OSError:
        return False


def _render_document(
    template: str,
    piv_path: Path,
    psk_path: Path,
    hash_path: Path,
) -> str:
    keys = [line.strip() for line in piv_path.read_text(encoding="utf-8").splitlines()]
    keys = [key for key in keys if key]
    if not keys:
        raise _RenderError("piv-9a-key holds no public key")
    key_pattern = re.compile(r"ssh-ed25519 [A-Za-z0-9+/]+={0,2}(?: [^\n]*)?")
    for key in keys:
        if not key_pattern.fullmatch(key):
            raise _RenderError(f"not an ssh-ed25519 public key: {key}")
        if "'" in key:
            raise _RenderError("an ssh public key comment may not carry a single quote")

    psk = psk_path.read_text(encoding="utf-8").rstrip("\n")
    if "\n" in psk or "\r" in psk:
        raise _RenderError("wifi-psk must be one line")
    if not (8 <= len(psk) <= 63 or re.fullmatch(r"[0-9a-fA-F]{64}", psk)):
        raise _RenderError("wifi-psk must be 8-63 characters or 64 hex digits")

    password_hash = hash_path.read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"\$6\$[^$]{1,16}\$[./A-Za-z0-9]{86}", password_hash):
        raise _RenderError("password-hash must be sha512crypt (openssl passwd -6)")

    text = template
    key_line = "        - __SMORES_PIV_9A_KEY__"
    if text.count(key_line) != 1:
        raise _RenderError("the template no longer carries one PIV key placeholder line")
    text = text.replace(key_line, "\n".join(f"        - '{key}'" for key in keys))

    for placeholder, value in (
        ("__SMORESNET_PSK__", psk),
        ("__SMORES_PASSWORD_HASH__", password_hash),
    ):
        if text.count(placeholder) != 1:
            raise _RenderError(f"the template no longer carries one {placeholder} placeholder")
        text = text.replace(placeholder, value)

    if re.search(r"__[A-Z0-9_]+__", text):
        raise _RenderError("an operator placeholder is still in the rendered document")
    return text


def _operator_display(operator_dir: Path, repo: Path) -> str:
    text = str(operator_dir)
    prefix = f"{repo}/"
    if text.startswith(prefix):
        return text[len(prefix) :]
    return text


def render_ignition(argv: list[str], host_dir: Path | None = None) -> int:
    check = False
    operator_arg: str | None = None
    output_arg: str | None = None
    index = 0
    while index < len(argv):
        argument = argv[index]
        if argument == "--check":
            check = True
        elif argument in {"-h", "--help"}:
            print(RENDER_USAGE, file=sys.stderr)
            return 2
        elif argument == "--operator-dir":
            if index + 1 >= len(argv):
                print("homelab-tooling: --operator-dir needs a value", file=sys.stderr)
                return 1
            operator_arg = argv[index + 1]
            index += 1
        elif argument == "--output":
            if index + 1 >= len(argv):
                print("homelab-tooling: --output needs a value", file=sys.stderr)
                return 1
            output_arg = argv[index + 1]
            index += 1
        else:
            print(RENDER_USAGE, file=sys.stderr)
            return 2
        index += 1

    host = _tang_host_dir(host_dir)
    repo = _repo_root()
    if operator_arg is None:
        operator_dir = host / "ignition" / "operator"
    else:
        operator_dir = Path(operator_arg)
    output_text = output_arg if output_arg is not None else str(host / "ignition" / "tang.ign")

    display = _operator_display(operator_dir, repo)
    for name in ("piv-9a-key", "wifi-psk", "password-hash"):
        if not _nonempty(operator_dir / name):
            print(f"missing or empty operator input: {display}/{name}", file=sys.stderr)
            return 1

    butane = os.environ.get("BUTANE") or "butane"
    if shutil.which(butane) is None:
        print("butane is not installed; install butane or set BUTANE", file=sys.stderr)
        return 1

    template_path = host / "ignition" / "tang.bu"
    try:
        template = template_path.read_text(encoding="utf-8")
        rendered = _render_document(
            template,
            operator_dir / "piv-9a-key",
            operator_dir / "wifi-psk",
            operator_dir / "password-hash",
        )
    except (OSError, _RenderError) as error:
        print(f"render-ignition: {error}", file=sys.stderr)
        return 1

    with tempfile.TemporaryDirectory() as scratch:
        bu_path = Path(scratch) / "tang.bu"
        bu_path.write_text(rendered, encoding="utf-8")
        os.chmod(bu_path, 0o600)
        if check:
            try:
                completed = subprocess.run(
                    [butane, "--check", "--strict", str(bu_path)], check=False
                )
            except OSError as error:
                print(f"render-ignition: {error}", file=sys.stderr)
                return 127
            if completed.returncode != 0:
                return completed.returncode
            print(
                "render-ignition: butane accepted units/hosts/tang/state/ignition/tang.bu",
                file=sys.stderr,
            )
            return 0

        output_path = Path(output_text)
        try:
            os.makedirs(output_path.parent, mode=0o700, exist_ok=True)
        except OSError as error:
            print(f"render-ignition: {error}", file=sys.stderr)
            return 1
        descriptor, temporary = tempfile.mkstemp(prefix=".tang.", dir=output_path.parent)
        os.close(descriptor)
        try:
            try:
                with open(temporary, "wb") as output_handle:
                    completed = subprocess.run(
                        [butane, "--pretty", "--strict", str(bu_path)],
                        stdout=output_handle,
                        stderr=None,
                        check=False,
                    )
            except OSError as error:
                print(f"render-ignition: {error}", file=sys.stderr)
                return 127
            if completed.returncode != 0:
                return completed.returncode
            os.chmod(temporary, 0o600)
            os.replace(temporary, output_path)
            os.chmod(output_path, 0o600)
        finally:
            try:
                os.unlink(temporary)
            except FileNotFoundError:
                pass
        print(f"wrote {output_text}", file=sys.stderr)
        return 0


def tang_render_ignition(argv: list[str]) -> int:
    return render_ignition(argv)


def _load_pins(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("export "):
            stripped = stripped[len("export ") :].lstrip()
        if "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        values[key] = value
    return values


def _is_block_device(path: str) -> bool:
    try:
        return stat.S_ISBLK(os.stat(path).st_mode)
    except OSError:
        return False


def provision_sd(argv: list[str], host_dir: Path | None = None) -> int:
    media = ""
    image_arg = ""
    target = "rpi3"
    index = 0
    while index < len(argv):
        argument = argv[index]
        if argument in {"-h", "--help"}:
            print(PROVISION_USAGE, file=sys.stderr)
            return 2
        if argument == "--media":
            if index + 1 >= len(argv):
                print("--media needs a value", file=sys.stderr)
                return 1
            media = argv[index + 1]
            index += 1
        elif argument == "--image":
            if index + 1 >= len(argv):
                print("--image needs a value", file=sys.stderr)
                return 1
            image_arg = argv[index + 1]
            index += 1
        elif argument == "--target":
            if index + 1 >= len(argv):
                print("--target needs a value", file=sys.stderr)
                return 1
            target = argv[index + 1]
            index += 1
        else:
            print(PROVISION_USAGE, file=sys.stderr)
            return 2
        index += 1

    host = _tang_host_dir(host_dir)
    try:
        pins = _load_pins(host / "pins.env")
    except OSError as error:
        print(f"provision-sd: cannot read {host / 'pins.env'}: {error}", file=sys.stderr)
        return 1
    url = pins.get("FEDORA_IOT_RAW_URL", "")
    expected_sha = pins.get("FEDORA_IOT_RAW_SHA256", "")
    if re.fullmatch(r"https://[A-Za-z0-9./_-]+\.raw\.xz", url) is None:
        print(
            "provision-sd: pins.env FEDORA_IOT_RAW_URL is not an https raw image URL",
            file=sys.stderr,
        )
        return 1
    if re.fullmatch(r"[0-9a-f]{64}", expected_sha) is None:
        print(
            "provision-sd: pins.env FEDORA_IOT_RAW_SHA256 is not a sha256",
            file=sys.stderr,
        )
        return 1

    def verify(file_path: str) -> bool:
        digest = hashlib.sha256()
        try:
            with open(file_path, "rb") as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(chunk)
        except OSError:
            print(
                f"provision-sd: refusing to write: {file_path} does not match the "
                f"pinned sha256 {expected_sha}",
                file=sys.stderr,
            )
            return False
        if digest.hexdigest() != expected_sha:
            print(
                f"provision-sd: refusing to write: {file_path} does not match the "
                f"pinned sha256 {expected_sha}",
                file=sys.stderr,
            )
            return False
        return True

    part: str | None = None
    scratch: str | None = None
    try:
        if image_arg:
            if not os.path.isfile(image_arg):
                print(f"provision-sd: no image at {image_arg}", file=sys.stderr)
                return 1
            if not verify(image_arg):
                return 1
            image_path = image_arg
        else:
            cache_base = os.environ.get("XDG_CACHE_HOME") or tempfile.gettempdir()
            cache = os.path.join(cache_base, "homelab-tang")
            try:
                os.makedirs(cache, exist_ok=True)
            except OSError as error:
                print(f"provision-sd: cannot create {cache}: {error}", file=sys.stderr)
                return 1
            image_path = os.path.join(cache, os.path.basename(url))
            if not os.path.isfile(image_path):
                part = image_path + ".part"
                print(f"provision-sd: downloading {url}", file=sys.stderr)
                try:
                    downloaded = subprocess.run(
                        [
                            "curl",
                            "--fail",
                            "--location",
                            "--proto",
                            "=https",
                            "--retry",
                            "3",
                            "--output",
                            part,
                            url,
                        ],
                        check=False,
                    )
                except OSError as error:
                    print(f"provision-sd: {error}", file=sys.stderr)
                    return 127
                if downloaded.returncode != 0:
                    return downloaded.returncode
                if not verify(part):
                    return 1
                os.replace(part, image_path)
                part = None
            elif not verify(image_path):
                return 1

        if not media:
            print(f"provision-sd: verified {image_path}", file=sys.stderr)
            print(
                "provision-sd: no --media, so verification only; pass --media /dev/sdX "
                "to write the card",
                file=sys.stderr,
            )
            return 0

        if not _is_block_device(media):
            print(f"provision-sd: --media is not a block device: {media}", file=sys.stderr)
            return 1
        if shutil.which("arm-image-installer") is None:
            print("provision-sd: arm-image-installer is not installed", file=sys.stderr)
            return 1

        scratch = tempfile.mkdtemp()
        ignition_path = os.path.join(scratch, "tang.ign")
        rendered = render_ignition(["--output", ignition_path], host_dir=host)
        if rendered != 0:
            return rendered
        try:
            installed = subprocess.run(
                [
                    "arm-image-installer",
                    f"--image={image_path}",
                    f"--target={target}",
                    f"--media={media}",
                    "--resizefs",
                    f"--ignition={ignition_path}",
                ],
                check=False,
            )
        except OSError as error:
            print(f"provision-sd: {error}", file=sys.stderr)
            return 127
        if installed.returncode != 0:
            return installed.returncode
        print(
            f"provision-sd: wrote {media}; the installer embedded /ignition/config.ign",
            file=sys.stderr,
        )
        return 0
    finally:
        if part is not None:
            try:
                os.unlink(part)
            except FileNotFoundError:
                pass
        if scratch is not None:
            shutil.rmtree(scratch, ignore_errors=True)


COMMANDS = {
    "expected-thumbprint": expected_thumbprint,
    "provision-sd": provision_sd,
    "tang-render-ignition": tang_render_ignition,
}
