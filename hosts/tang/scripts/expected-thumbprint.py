#!/usr/bin/env python3
"""Check a staged Tang key set against /etc/homelab/expected-thumbprint.

Tang advertises every non-hidden ``*.jwk`` that can sign, and ``tang-show-keys``
prints those keys' RFC 7638 SHA-256 thumbprints. ``tangd-keygen`` names each file
after its thumbprint, and the runbook pins one advertised thumbprint in
``/etc/homelab/expected-thumbprint`` for greenboot to compare with the advert.

This check closes the gap before the next boot: it derives the thumbprints from
the files themselves, so a set copied under the wrong name, a rotated key, or a
hand-typed value that no staged signing key carries fails here instead of on an
unattended boot.

usage: expected-thumbprint.py [--keys-dir DIR] [--expected FILE]
"""

import argparse
import base64
import hashlib
import json
import pathlib
import sys

THUMBPRINT_MEMBERS = {
    "EC": ("crv", "kty", "x", "y"),
    "RSA": ("e", "kty", "n"),
    "oct": ("k", "kty"),
}


def thumbprint(jwk):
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


def can_sign(jwk):
    operations = jwk.get("key_ops") or []
    return "sign" in operations and "verify" in operations


def file_stem(path):
    name = path.name[1:] if path.name.startswith(".") else path.name
    return name.removesuffix(".jwk")


def read_keys(keys_dir):
    directory = pathlib.Path(keys_dir)
    try:
        paths = sorted(
            path for path in directory.iterdir() if path.is_file() and path.name.endswith(".jwk")
        )
    except OSError as error:
        raise ValueError(f"cannot read {directory}: {error.strerror}") from error
    if not paths:
        raise ValueError(f"no .jwk files in {directory}")
    keys = []
    for path in paths:
        try:
            jwk = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError) as error:
            raise ValueError(f"cannot read {path}: {error}") from error
        keys.append((path, jwk))
    return keys


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="verify a Tang key set against an expected advert thumbprint"
    )
    parser.add_argument("--keys-dir", default="/var/db/tang")
    parser.add_argument("--expected", default="/etc/homelab/expected-thumbprint")
    args = parser.parse_args(argv)

    try:
        keys = read_keys(args.keys_dir)
        advertised = []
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
            expected = "".join(pathlib.Path(args.expected).read_text().split())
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


if __name__ == "__main__":
    sys.exit(main())
