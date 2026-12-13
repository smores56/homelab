"""The recovery blob: format, scrypt bounds, tamper behaviour, and the CLI guard.

The blob is public ciphertext, so every test here assumes an attacker can read
it. The properties that matter are that a wrong password and any edited header
fail closed, that the KDF parameters are bounded before scrypt allocates, that
a trivially guessable phrase is refused, and that no plaintext value appears in
the serialized blob.
"""

from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

from recovery.blob import (
    BlobError,
    decrypt_blob,
    encrypt_blob,
    password_strength_error,
    read_blob,
    write_blob,
)

STRONG = "correct horse battery staple anchor window"
# Tests use a cheap KDF; production defaults are asserted separately.
FAST = {"name": "scrypt", "n": 16384, "r": 8, "p": 1}
PLAINTEXT: dict[str, Any] = {
    "repository": "s3:https://example.invalid/bucket/repo",
    "username": "sam@sammohr.dev",
    "restic_password": "repo-password",
    "r2": {
        "endpoint": "https://example.invalid",
        "access_key_id": "AKIAEXAMPLE",
        "secret_access_key": "secret-example",
        "region": "auto",
    },
}


class BlobTests(unittest.TestCase):
    def test_round_trip(self) -> None:
        blob = encrypt_blob(PLAINTEXT, STRONG, kdf=FAST)
        self.assertEqual(decrypt_blob(blob, STRONG), PLAINTEXT)
        self.assertEqual(blob["version"], 1)
        self.assertEqual(blob["kdf"]["name"], "scrypt")
        self.assertEqual(blob["cipher"]["name"], "aes-256-gcm")

    def test_no_plaintext_in_serialized_blob(self) -> None:
        blob = encrypt_blob(PLAINTEXT, STRONG, kdf=FAST)
        serialized = json.dumps(blob)
        for value in (
            PLAINTEXT["repository"],
            PLAINTEXT["username"],
            PLAINTEXT["restic_password"],
            PLAINTEXT["r2"]["endpoint"],
            PLAINTEXT["r2"]["access_key_id"],
            PLAINTEXT["r2"]["secret_access_key"],
        ):
            self.assertNotIn(value, serialized)

    def test_wrong_password_fails_closed(self) -> None:
        blob = encrypt_blob(PLAINTEXT, STRONG, kdf=FAST)
        with self.assertRaises(BlobError):
            decrypt_blob(blob, "correct horse battery staple anchor windox")

    def test_tampered_ciphertext_fails_closed(self) -> None:
        blob = encrypt_blob(PLAINTEXT, STRONG, kdf=FAST)
        raw = bytearray(base64.b64decode(blob["ciphertext"]))
        raw[0] ^= 1
        blob["ciphertext"] = base64.b64encode(bytes(raw)).decode()
        with self.assertRaises(BlobError):
            decrypt_blob(blob, STRONG)

    def test_tampered_header_fails_closed(self) -> None:
        blob = encrypt_blob(PLAINTEXT, STRONG, kdf=FAST)
        blob["kdf"]["n"] = 32768
        with self.assertRaises(BlobError):
            decrypt_blob(blob, STRONG)

    def test_kdf_bounds_are_checked_before_allocation(self) -> None:
        blob = encrypt_blob(PLAINTEXT, STRONG, kdf=FAST)
        blob["kdf"]["n"] = 2**30
        with self.assertRaises(BlobError):
            decrypt_blob(blob, STRONG)

    def test_every_kdf_component_is_bounded(self) -> None:
        for field, value in (("n", 2), ("r", 64), ("p", 3)):
            with self.subTest(field=field):
                blob = encrypt_blob(PLAINTEXT, STRONG, kdf=FAST)
                blob["kdf"][field] = value
                with self.assertRaises(BlobError):
                    decrypt_blob(blob, STRONG)

    def test_unknown_kdf_field_is_refused(self) -> None:
        with self.assertRaises(BlobError):
            encrypt_blob(PLAINTEXT, STRONG, kdf={**FAST, "extra": 1})

    def test_kdf_without_salt_gets_one(self) -> None:
        blob = encrypt_blob(PLAINTEXT, STRONG, kdf=FAST)
        self.assertIn("salt", blob["kdf"])
        self.assertEqual(decrypt_blob(blob, STRONG), PLAINTEXT)

    def test_unknown_version_is_refused(self) -> None:
        blob = encrypt_blob(PLAINTEXT, STRONG, kdf=FAST)
        blob["version"] = 2
        with self.assertRaises(BlobError):
            decrypt_blob(blob, STRONG)

    def test_version_must_be_an_int(self) -> None:
        blob = encrypt_blob(PLAINTEXT, STRONG, kdf=FAST)
        blob["version"] = 1.0
        with self.assertRaises(BlobError):
            decrypt_blob(blob, STRONG)

    def test_missing_cipher_is_refused(self) -> None:
        blob = encrypt_blob(PLAINTEXT, STRONG, kdf=FAST)
        del blob["cipher"]
        with self.assertRaises(BlobError):
            decrypt_blob(blob, STRONG)

    def test_tag_truncation_fails_closed(self) -> None:
        blob = encrypt_blob(PLAINTEXT, STRONG, kdf=FAST)
        blob["ciphertext"] = blob["ciphertext"][:-4]
        with self.assertRaises(BlobError):
            decrypt_blob(blob, STRONG)

    def test_invalid_base64_is_refused(self) -> None:
        blob = encrypt_blob(PLAINTEXT, STRONG, kdf=FAST)
        blob["kdf"]["salt"] = "!!!"
        with self.assertRaises(BlobError):
            decrypt_blob(blob, STRONG)

    def test_missing_plaintext_field_is_refused(self) -> None:
        broken = dict(PLAINTEXT)
        del broken["restic_password"]
        with self.assertRaises(BlobError):
            encrypt_blob(broken, STRONG, kdf=FAST)

    def test_default_kdf_is_strong(self) -> None:
        blob = encrypt_blob(PLAINTEXT, STRONG)
        self.assertEqual(blob["kdf"]["n"], 131072)
        self.assertEqual(blob["kdf"]["r"], 8)
        self.assertEqual(blob["kdf"]["p"], 1)

    def test_salt_and_nonce_are_fresh(self) -> None:
        first = encrypt_blob(PLAINTEXT, STRONG, kdf=FAST)
        second = encrypt_blob(PLAINTEXT, STRONG, kdf=FAST)
        self.assertNotEqual(first["kdf"]["salt"], second["kdf"]["salt"])
        self.assertNotEqual(first["cipher"]["nonce"], second["cipher"]["nonce"])

    def test_write_read_round_trip(self) -> None:
        blob = encrypt_blob(PLAINTEXT, STRONG, kdf=FAST)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "recovery.secret"
            write_blob(path, blob)
            self.assertEqual(read_blob(path), blob)
            self.assertEqual(path.stat().st_mode & 0o777, 0o644)
            self.assertEqual(list(Path(tmp).glob(".recovery.secret.*")), [])

    def test_invalid_json_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "recovery.secret"
            path.write_text("not json")
            with self.assertRaises(BlobError):
                read_blob(path)

    def test_large_blob_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "recovery.secret"
            path.write_bytes(b"x" * ((1 << 20) + 1))
            with self.assertRaises(BlobError):
                read_blob(path)

    def test_non_utf8_blob_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "recovery.secret"
            path.write_bytes(b"\xff")
            with self.assertRaises(BlobError):
                read_blob(path)


class PasswordTests(unittest.TestCase):
    def test_weak_passwords_are_refused(self) -> None:
        for password in (
            "short",
            "a" * 24,
            "only five words here",
            "one two three four five six",
            "aaa bbb ccc ddd eee fff",
            "password1 password2 password3 password4 password5 password6",
            "abcdefghijklmnopqrstuvwx",
        ):
            with self.subTest(password=password):
                self.assertIsNotNone(password_strength_error(password))

    def test_six_words_are_accepted(self) -> None:
        self.assertIsNone(password_strength_error(STRONG))

    def test_24_distinct_characters_are_accepted(self) -> None:
        self.assertIsNone(password_strength_error("Tr0ub4dor&3CorrectHorse!"))

    def test_encrypt_refuses_a_weak_password(self) -> None:
        with self.assertRaises(BlobError):
            encrypt_blob(PLAINTEXT, "short", kdf=FAST)


class CliTests(unittest.TestCase):
    def test_cli_refuses_a_weak_password_before_reading_sops(self) -> None:
        root = Path(__file__).resolve().parents[5]
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            password_file = tmp_path / "password"
            password_file.write_text("short\n")
            password_file.chmod(0o600)
            bin_dir = tmp_path / "bin"
            bin_dir.mkdir()
            marker = tmp_path / "sops-called"
            sops = bin_dir / "sops"
            sops.write_text(f"#!/bin/sh\ntouch '{marker}'\nexit 1\n")
            sops.chmod(0o755)
            out = tmp_path / "recovery.secret"
            env = dict(os.environ)
            env["PYTHONPATH"] = str(root / "infra/lib/python")
            env["PATH"] = f"{bin_dir}:{env['PATH']}"
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "recovery.blob",
                    "--password-file",
                    str(password_file),
                    "--out",
                    str(out),
                ],
                cwd=root,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("too guessable", result.stderr.lower())
            self.assertFalse(out.exists())
            self.assertFalse(marker.exists())


if __name__ == "__main__":
    unittest.main()
