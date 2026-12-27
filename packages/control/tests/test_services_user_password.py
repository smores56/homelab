"""Behavior tests for the user-password server command."""

from __future__ import annotations

import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
REPO = TESTS.parents[2]


def run_cli(
    command: str,
    *args: str,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    child = os.environ.copy()
    source = str(REPO / "packages" / "control" / "src")
    existing = child.get("PYTHONPATH", "")
    child["PYTHONPATH"] = os.pathsep.join(part for part in (source, existing) if part)
    if env:
        child.update(env)
    return subprocess.run(
        [sys.executable, "-m", "homelab.control.cli", command, *args],
        cwd=REPO,
        env=child,
        capture_output=True,
        text=True,
        check=False,
    )


def write_stub(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def valid_hash() -> str:
    return "$6$syntheticsalt$" + ("a" * 86)


def make_chpasswd_stub(tmp_path: Path) -> tuple[Path, Path, Path]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    argv_log = tmp_path / "argv.log"
    stdin_log = tmp_path / "stdin.log"
    write_stub(
        bin_dir / "chpasswd",
        f"""#!/bin/sh
printf '%s\\n' "$@" > "{argv_log}"
cat > "{stdin_log}"
exit "${{FAKE_CHPASSWD_RC:-0}}"
""",
    )
    return bin_dir, argv_log, stdin_log


def password_env(hash_file: Path, bin_dir: Path, **extra: str) -> dict[str, str]:
    env = {
        "SMORTRESS_PASSWORD_HASH_FILE": str(hash_file),
        "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}",
    }
    env.update(extra)
    return env


def test_reapplies_hash_through_chpasswd_stdin_without_hash_in_argv(tmp_path: Path) -> None:
    bin_dir, argv_log, stdin_log = make_chpasswd_stub(tmp_path)
    hash_file = tmp_path / "smores-password-hash.yaml"
    password_hash = valid_hash()
    hash_file.write_text(password_hash + "\n", encoding="utf-8")
    result = run_cli("user-password", env=password_env(hash_file, bin_dir))
    assert result.returncode == 0, result.stderr
    assert (
        result.stdout.strip()
        == "user-password: re-applied the smores password field from ciphertext"
    )
    assert argv_log.read_text(encoding="utf-8").splitlines() == ["-e"]
    assert stdin_log.read_text(encoding="utf-8") == f"smores:{password_hash}\n"
    assert password_hash not in argv_log.read_text(encoding="utf-8")
    assert password_hash not in result.stdout + result.stderr


def test_accepts_hash_without_trailing_newline_and_strips_trailing_newlines(tmp_path: Path) -> None:
    bin_dir, _, stdin_log = make_chpasswd_stub(tmp_path)
    password_hash = valid_hash()
    hash_file = tmp_path / "hash.yaml"
    hash_file.write_text(password_hash, encoding="utf-8")
    assert run_cli("user-password", env=password_env(hash_file, bin_dir)).returncode == 0
    assert stdin_log.read_text(encoding="utf-8") == f"smores:{password_hash}\n"

    hash_file.write_text(password_hash + "\n\n\n", encoding="utf-8")
    assert run_cli("user-password", env=password_env(hash_file, bin_dir)).returncode == 0
    assert stdin_log.read_text(encoding="utf-8") == f"smores:{password_hash}\n"


@pytest.mark.parametrize(
    "content",
    [
        "",
        "\n",
        "not-a-hash\n",
        "$5$syntheticsalt$" + ("a" * 86) + "\n",
        "$6$seventeenchars123$" + ("a" * 86) + "\n",
        "$6$salt$" + ("a" * 85) + "\n",
        "$6$salt$" + ("a" * 85) + "!\n",
        valid_hash() + "\nextra\n",
    ],
)
def test_refuses_missing_empty_or_non_sha512crypt_values(tmp_path: Path, content: str) -> None:
    bin_dir, argv_log, stdin_log = make_chpasswd_stub(tmp_path)
    hash_file = tmp_path / "hash.yaml"
    if content != "":
        hash_file.write_text(content, encoding="utf-8")
    result = run_cli("user-password", env=password_env(hash_file, bin_dir))
    assert result.returncode == 1
    if content == "":
        assert "is missing or empty; sops-decrypt did not write it" in result.stderr
    else:
        assert "does not hold a sha512crypt hash; refusing to touch smores" in result.stderr
    assert not argv_log.exists()
    assert not stdin_log.exists()


def test_chpasswd_failure_is_propagated_without_success_line(tmp_path: Path) -> None:
    bin_dir, _, _ = make_chpasswd_stub(tmp_path)
    hash_file = tmp_path / "hash.yaml"
    hash_file.write_text(valid_hash() + "\n", encoding="utf-8")
    result = run_cli(
        "user-password",
        env=password_env(hash_file, bin_dir, FAKE_CHPASSWD_RC="7"),
    )
    assert result.returncode == 7
    assert "user-password:" not in result.stdout
