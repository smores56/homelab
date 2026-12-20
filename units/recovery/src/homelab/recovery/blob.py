"""The encrypted recovery secrets blob.

The blob is public: it ships in the signed edge image so a reboot does not need
an operator. Its only secret is the family password, which is stretched with
scrypt and used to seal one JSON object with AES-256-GCM. The KDF header,
including the salt, is authenticated as additional data, so editing a parameter
turns a decryptable blob into a failed tag rather than a cheaper key.

This module has no I/O beyond the small file helpers and the operator CLI. The
reader package imports it for decrypt; the CLI is the only producer, and the
only place SOPS is read.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import getpass
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

VERSION = 1
KDF_NAME = "scrypt"
CIPHER_NAME = "aes-256-gcm"
KEY_BYTES = 32
SALT_BYTES = 32
NONCE_BYTES = 12

# 2^17 with r=8 is 128 MiB and about a second on the edge. The bounds are the
# intended format, not a range to experiment in: a tampered header may not ask
# the reader for more memory or CPU than the production blob uses.
DEFAULT_KDF: dict[str, Any] = {"name": KDF_NAME, "n": 131072, "r": 8, "p": 1}
KDF_BOUNDS = {"n": (2**14, 2**17), "r": (1, 8), "p": (1, 2)}
KDF_FIELDS = frozenset({"name", "n", "r", "p", "salt"})
SCRYPT_MAXMEM = 256 * 1024 * 1024
MAX_BLOB_BYTES = 1 << 20
MAX_CIPHERTEXT_BYTES = 1 << 20
NUMBER_WORDS = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")

REPOSITORY = (
    "s3:https://385f7d47e2e8438fbda5d6f76d760434.r2.cloudflarestorage.com/homelab-restic/smortress"
)
ENDPOINT = "https://385f7d47e2e8438fbda5d6f76d760434.r2.cloudflarestorage.com"
USERNAME = "sam@sammohr.dev"
REGION = "auto"
BLOB_PATH = Path("units/hosts/edge/state/rootfs/usr/share/homelab/recovery.secret")

VAULT_PATH = Path("units/materia/state/secrets/vault.yml")
RESTIC_EXTRACT = '["hosts"]["server"]["restic"]["password"]'
R2_ID_EXTRACT = '["recovery"]["cloudflare"]["r2_access_keys"]["restic_backup_ro"]["access_key_id"]'
R2_SECRET_EXTRACT = (
    '["recovery"]["cloudflare"]["r2_access_keys"]["restic_backup_ro"]["secret_access_key"]'
)


class BlobError(Exception):
    """A blob, password, or source value the reader must refuse."""


def _looks_like_sequence(words: list[str]) -> bool:
    """Reject the obvious ordered phrases zxcvbn's length estimate overrates."""
    lowered = [word.lower() for word in words]
    for start in range(len(NUMBER_WORDS) - len(lowered) + 1):
        if tuple(lowered) == NUMBER_WORDS[start : start + len(lowered)]:
            return True
    repeated = sum(1 for word in lowered if len(word) >= 3 and len(set(word)) == 1)
    if repeated >= 3:
        return True
    stems: dict[str, int] = {}
    for word in lowered:
        match = re.fullmatch(r"([a-z]{4,})(\d+)", word)
        if match:
            stems[match.group(1)] = stems.get(match.group(1), 0) + 1
    return any(count >= 4 for count in stems.values())


def _zxcvbn_score(password: str) -> int:
    try:
        from zxcvbn import zxcvbn
    except ImportError as exc:
        raise BlobError("the recovery blob generator requires the zxcvbn package") from exc
    result = zxcvbn(password)
    if result["score"] < 4 or result["guesses_log10"] < 12:
        return 0
    return int(result["score"])


def password_strength_error(password: str) -> str | None:
    """Why this password is too weak to protect a public blob, or None.

    zxcvbn supplies the entropy estimate; ordered phrases it overrates are
    rejected explicitly. A password still needs six distinct words of at least
    three characters, or 24 characters with twelve distinct characters.
    """
    if _looks_like_sequence(password.split()):
        return "password is a predictable sequence; use a generated passphrase"
    if _zxcvbn_score(password) < 4:
        return "password is too guessable for a public blob"
    words = password.split()
    if (
        len(words) >= 6
        and len({word.lower() for word in words}) >= 6
        and all(len(word) >= 3 for word in words)
    ):
        return None
    if len(password) >= 24 and len(set(password)) >= 12:
        return None
    return (
        "password must be six distinct words or at least 24 characters with 12 distinct characters"
    )


def _b64encode(value: bytes) -> str:
    return base64.b64encode(value).decode("ascii")


def _b64decode(value: Any, field: str) -> bytes:
    if not isinstance(value, str):
        raise BlobError(f"{field} must be base64 text")
    try:
        return base64.b64decode(value.encode("ascii"), validate=True)
    except (ValueError, UnicodeEncodeError, binascii.Error) as exc:
        raise BlobError(f"{field} is not valid base64") from exc


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _check_kdf(kdf: Any) -> dict[str, Any]:
    if not isinstance(kdf, dict):
        raise BlobError("kdf must be an object")
    if kdf.get("name") != KDF_NAME:
        raise BlobError("unsupported kdf")
    if set(kdf) - KDF_FIELDS:
        raise BlobError("kdf has unknown fields")
    for field, (low, high) in KDF_BOUNDS.items():
        value = kdf.get(field)
        if not _is_int(value) or not low <= value <= high:
            raise BlobError(f"kdf {field} is out of bounds")
    salt = _b64decode(kdf.get("salt"), "kdf salt")
    if not 16 <= len(salt) <= 64:
        raise BlobError("kdf salt is the wrong length")
    return kdf


def _check_blob(blob: Any) -> dict[str, Any]:
    if not isinstance(blob, dict):
        raise BlobError("blob must be an object")
    if not _is_int(blob.get("version")) or blob["version"] != VERSION:
        raise BlobError("unsupported blob version")
    _check_kdf(blob.get("kdf"))
    cipher = blob.get("cipher")
    if not isinstance(cipher, dict) or cipher.get("name") != CIPHER_NAME:
        raise BlobError("unsupported cipher")
    nonce = _b64decode(cipher.get("nonce"), "cipher nonce")
    if len(nonce) != NONCE_BYTES:
        raise BlobError("cipher nonce is the wrong length")
    ciphertext = _b64decode(blob.get("ciphertext"), "ciphertext")
    if not ciphertext or len(ciphertext) > MAX_CIPHERTEXT_BYTES:
        raise BlobError("ciphertext is empty or too large")
    return blob


def _aad(version: int, kdf: dict[str, Any]) -> bytes:
    return json.dumps(
        {"version": version, "kdf": kdf}, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def _derive_key(password: str, kdf: dict[str, Any]) -> bytes:
    salt = _b64decode(kdf["salt"], "kdf salt")
    try:
        return hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=kdf["n"],
            r=kdf["r"],
            p=kdf["p"],
            dklen=KEY_BYTES,
            maxmem=SCRYPT_MAXMEM,
        )
    except ValueError as exc:
        raise BlobError("kdf parameters are not usable") from exc


def _check_plaintext(plaintext: Any) -> dict[str, Any]:
    if not isinstance(plaintext, dict):
        raise BlobError("plaintext must be an object")
    for field in ("repository", "username", "restic_password"):
        value = plaintext.get(field)
        if not isinstance(value, str) or not value:
            raise BlobError(f"plaintext {field} is missing")
    r2 = plaintext.get("r2")
    if not isinstance(r2, dict):
        raise BlobError("plaintext r2 is missing")
    for field in ("endpoint", "access_key_id", "secret_access_key", "region"):
        value = r2.get(field)
        if not isinstance(value, str) or not value:
            raise BlobError(f"plaintext r2 {field} is missing")
    return plaintext


def build_plaintext(
    restic_password: str,
    access_key_id: str,
    secret_access_key: str,
    *,
    repository: str = REPOSITORY,
    endpoint: str = ENDPOINT,
    username: str = USERNAME,
    region: str = REGION,
) -> dict[str, Any]:
    """The one object the blob seals."""
    return _check_plaintext(
        {
            "repository": repository,
            "username": username,
            "restic_password": restic_password,
            "r2": {
                "endpoint": endpoint,
                "access_key_id": access_key_id,
                "secret_access_key": secret_access_key,
                "region": region,
            },
        }
    )


def encrypt_blob(
    plaintext: dict[str, Any],
    password: str,
    *,
    kdf: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Seal a plaintext object with the family password."""
    problem = password_strength_error(password)
    if problem is not None:
        raise BlobError(problem)
    _check_plaintext(plaintext)
    kdf = {**DEFAULT_KDF} if kdf is None else {**kdf}
    if "salt" not in kdf:
        kdf["salt"] = _b64encode(os.urandom(SALT_BYTES))
    _check_kdf(kdf)
    key = _derive_key(password, kdf)
    nonce = os.urandom(NONCE_BYTES)
    body = json.dumps(plaintext, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ciphertext = AESGCM(key).encrypt(nonce, body, _aad(VERSION, kdf))
    return {
        "version": VERSION,
        "kdf": kdf,
        "cipher": {"name": CIPHER_NAME, "nonce": _b64encode(nonce)},
        "ciphertext": _b64encode(ciphertext),
    }


def decrypt_blob(blob: dict[str, Any], password: str) -> dict[str, Any]:
    """Open a blob; a wrong password and any edited byte fail the same way."""
    _check_blob(blob)
    kdf = blob["kdf"]
    key = _derive_key(password, kdf)
    nonce = _b64decode(blob["cipher"]["nonce"], "cipher nonce")
    ciphertext = _b64decode(blob["ciphertext"], "ciphertext")
    try:
        body = AESGCM(key).decrypt(nonce, ciphertext, _aad(blob["version"], kdf))
    except InvalidTag as exc:
        raise BlobError("wrong password or tampered blob") from exc
    try:
        plaintext = json.loads(body)
    except json.JSONDecodeError as exc:
        raise BlobError("plaintext is not JSON") from exc
    return _check_plaintext(plaintext)


def read_blob(path: Path) -> dict[str, Any]:
    """Read and structurally validate a blob file."""
    try:
        if path.stat().st_size > MAX_BLOB_BYTES:
            raise BlobError(f"{path} is too large")
        blob = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError) as exc:
        raise BlobError(f"cannot read {path}: {exc}") from exc
    return _check_blob(blob)


def write_blob(path: Path, blob: dict[str, Any]) -> None:
    """Write the public ciphertext atomically; the mode is the image's, not a secret's."""
    _check_blob(blob)
    path.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps(blob, indent=2, sort_keys=True) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(body)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_name, 0o644)
        os.replace(tmp_name, path)
        dir_fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except FileNotFoundError:
            pass
        raise


def read_sops(path: Path, extract: str) -> str:
    """One value from a SOPS document, without ever printing it."""
    try:
        result = subprocess.run(
            ["sops", "-d", "--extract", extract, str(path)],
            check=True,
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise BlobError(f"cannot read {path} with sops: {exc}") from exc
    value = result.stdout.rstrip("\n")
    if not value:
        raise BlobError(f"{path} has no value at {extract}")
    return value


def _password_from_args(args: argparse.Namespace) -> str:
    if args.password_file is not None:
        password_file = Path(args.password_file)
        try:
            info = password_file.stat()
            if not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) & 0o077:
                raise BlobError("the password file must be a regular file with mode 0600")
            if info.st_uid != os.getuid():
                raise BlobError("the password file must be owned by the caller")
            return password_file.read_text(encoding="utf-8").splitlines()[0]
        except (OSError, IndexError) as exc:
            raise BlobError(f"cannot read the password file: {exc}") from exc
    first = getpass.getpass("family password: ")
    second = getpass.getpass("family password again: ")
    if first != second:
        raise BlobError("the passwords do not match")
    return first


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Seal the edge recovery secrets with the family password."
    )
    parser.add_argument("--out", type=Path, default=BLOB_PATH)
    parser.add_argument(
        "--password-file",
        type=Path,
        help="read the password from this file instead of prompting (tests)",
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path("."),
        help="where units/materia/state/secrets/vault.yml lives",
    )
    args = parser.parse_args(argv)

    try:
        password = _password_from_args(args)
        problem = password_strength_error(password)
        if problem is not None:
            raise BlobError(problem)
        vault = args.repo_root / VAULT_PATH
        restic_password = read_sops(vault, RESTIC_EXTRACT)
        access_key_id = read_sops(vault, R2_ID_EXTRACT)
        secret_access_key = read_sops(vault, R2_SECRET_EXTRACT)
        plaintext = build_plaintext(restic_password, access_key_id, secret_access_key)
        write_blob(args.out, encrypt_blob(plaintext, password))
    except BlobError as exc:
        print(f"recovery blob: {exc}", file=sys.stderr)
        return 2
    print(f"wrote {args.out} (version {VERSION})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
