"""install-ci-tools pins, verifies, and installs the CI binaries."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

from homelab.tooling import ci_tools
from homelab.tooling._core import load_shell_env

REPO = Path(__file__).resolve().parents[3]
SRC = REPO / "units" / "tooling" / "src"


def run_cli(
    args: list[str],
    *,
    cwd: Path,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    full_env = os.environ.copy()
    full_env.pop("GITHUB_OUTPUT", None)
    full_env["PYTHONPATH"] = str(SRC)
    if env:
        full_env.update(env)
    return subprocess.run(
        [sys.executable, "-m", "homelab.tooling.cli", *args],
        cwd=cwd,
        env=full_env,
        text=True,
        capture_output=True,
        check=False,
    )


def make_repo(tmp_path: Path, pins: str = "") -> Path:
    repo = tmp_path / "repo"
    (repo / "units/platform/state").mkdir(parents=True)
    (repo / "units/platform/state/pins.env").write_text(pins, encoding="utf-8")
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    return repo


def fake_curl_script() -> str:
    return (
        f"#!{sys.executable}\n"
        "import os, sys\n"
        "args = sys.argv[1:]\n"
        "with open(os.environ['CURL_LOG'], 'a', encoding='utf-8') as handle:\n"
        "    handle.write(' '.join(args) + '\\n')\n"
        "out = args[args.index('-o') + 1]\n"
        "with open(out, 'w', encoding='utf-8') as handle:\n"
        "    handle.write(os.environ['FAKE_PAYLOAD'])\n"
    )


def make_bin(tmp_path: Path) -> Path:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    curl = bin_dir / "curl"
    curl.write_text(fake_curl_script(), encoding="utf-8")
    curl.chmod(0o755)
    return bin_dir


def test_pins_and_digests_are_declared() -> None:
    pins = load_shell_env(REPO / "units/platform/state/pins.env", {})
    assert pins.get("UV_VERSION")
    assert f":{pins['UV_VERSION']}@" in pins["UV_IMAGE"]
    for version in ("SOPS_VERSION", "AGE_VERSION", "RESTIC_VERSION", "RESTICPROFILE_VERSION"):
        assert pins.get(version), version
    for value in (
        ci_tools.TOFU_SHA256,
        ci_tools.UV_SHA256,
        ci_tools.SHFMT_SHA256,
        ci_tools.ACTIONLINT_SHA256,
    ):
        assert re.fullmatch(r"[0-9a-f]{64}", value)
    source = (SRC / "homelab/tooling/ci_tools.py").read_text(encoding="utf-8")
    assert "cosign" not in source.lower()


def test_dest_is_required(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    proc = run_cli(["install-ci-tools"], cwd=repo)
    assert proc.returncode == 2
    assert "usage: homelab-tooling install-ci-tools DEST_BIN" in proc.stderr


def test_dest_must_be_named_bin(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    dest = tmp_path / "tools"
    proc = run_cli(["install-ci-tools", str(dest)], cwd=repo)
    assert proc.returncode == 2
    assert "install-ci-tools: dest must be a directory named bin" in proc.stderr
    assert not dest.exists()


def test_missing_pin_is_refused_before_fetch(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    bin_dir = make_bin(tmp_path)
    dest = tmp_path / "local" / "bin"
    log = tmp_path / "curl.log"
    proc = run_cli(
        ["install-ci-tools", str(dest)],
        cwd=repo,
        env={
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "CURL_LOG": str(log),
            "FAKE_PAYLOAD": "payload",
        },
    )
    assert proc.returncode == 2
    assert "SOPS_VERSION is unset in units/platform/state/pins.env" in proc.stderr
    assert not log.exists()


def test_checksum_mismatch_is_refused(tmp_path: Path) -> None:
    pins = (
        "\n".join(
            f"{name}={value}"
            for name, value in (
                ("SOPS_VERSION", "3.13.3"),
                ("SOPS_SHA256", "0" * 64),
                ("AGE_VERSION", "1.3.2"),
                ("AGE_SHA256", "0" * 64),
                ("RESTIC_VERSION", "0.19.1"),
                ("RESTIC_SHA256", "0" * 64),
                ("UV_VERSION", "0.13.8"),
                ("RESTICPROFILE_VERSION", "0.35.0"),
                ("RESTICPROFILE_SHA256", "0" * 64),
            )
        )
        + "\n"
    )
    repo = make_repo(tmp_path, pins)
    bin_dir = make_bin(tmp_path)
    dest = tmp_path / "local" / "bin"
    log = tmp_path / "curl.log"
    proc = run_cli(
        ["install-ci-tools", str(dest)],
        cwd=repo,
        env={
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "CURL_LOG": str(log),
            "FAKE_PAYLOAD": "tampered payload",
        },
    )
    assert proc.returncode == 1
    assert "checksum mismatch for tofu.zip" in proc.stderr
    assert not (dest / "tofu").exists()
