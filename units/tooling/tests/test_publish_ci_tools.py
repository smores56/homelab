"""install-ci-tools pins, verifies, and installs the CI binaries."""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path

from homelab.tooling import ci_tools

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


def test_uv_pins_match_the_runtime_containerfile() -> None:
    containerfile = (REPO / "apps/images/agent-runtime/Containerfile").read_text()
    for variable, expected in (
        ("UV_VERSION", ci_tools.UV_VERSION),
        ("UV_SHA256", ci_tools.UV_SHA256),
    ):
        match = re.search(rf"^ARG {variable}=(.*)$", containerfile, re.M)
        assert match is not None
        assert match.group(1) == expected
    for value in (
        ci_tools.TOFU_SHA256,
        ci_tools.UV_SHA256,
        ci_tools.SHFMT_SHA256,
        ci_tools.ACTIONLINT_SHA256,
        ci_tools.BATS_SHA256,
        ci_tools.PARALLEL_SHA256,
        ci_tools.BATS_SUPPORT_SHA256,
        ci_tools.BATS_ASSERT_SHA256,
    ):
        assert re.fullmatch(r"[0-9a-f]{64}", value)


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


def test_unknown_tool_set_is_refused(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    dest = tmp_path / "local" / "bin"
    proc = run_cli(
        ["install-ci-tools", str(dest)],
        cwd=repo,
        env={"INSTALL_TOOLS": "weird"},
    )
    assert proc.returncode == 2
    assert "install-ci-tools: unknown tool set weird" in proc.stderr


def test_cosign_missing_pin_is_refused_before_fetch(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    bin_dir = make_bin(tmp_path)
    dest = tmp_path / "local" / "bin"
    log = tmp_path / "curl.log"
    proc = run_cli(
        ["install-ci-tools", str(dest)],
        cwd=repo,
        env={
            "INSTALL_TOOLS": "cosign",
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "CURL_LOG": str(log),
            "FAKE_PAYLOAD": "payload",
        },
    )
    assert proc.returncode == 2
    assert "COSIGN_VERSION is unset in units/platform/state/pins.env" in proc.stderr
    assert not log.exists()


def test_cosign_checksum_is_verified_and_binary_installed(tmp_path: Path) -> None:
    payload = "#!/bin/sh\necho fake cosign\n"
    sha = hashlib.sha256(payload.encode()).hexdigest()
    pins = f"COSIGN_VERSION=2.0.0\nCOSIGN_SHA256={sha}\nCOSIGN_ARM64_SHA256={sha}\n"
    repo = make_repo(tmp_path, pins)
    bin_dir = make_bin(tmp_path)
    dest = tmp_path / "local" / "bin"
    log = tmp_path / "curl.log"
    env = {
        "INSTALL_TOOLS": "cosign",
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "CURL_LOG": str(log),
        "FAKE_PAYLOAD": payload,
    }
    proc = run_cli(["install-ci-tools", str(dest)], cwd=repo, env=env)
    assert proc.returncode == 0, proc.stderr
    assert "fake cosign" in proc.stdout
    installed = dest / "cosign"
    assert installed.is_file()
    assert os.access(installed, os.X_OK)
    calls = log.read_text()
    assert "v2.0.0/cosign-linux-" in calls


def test_cosign_arm64_runner_selects_arm64_asset(tmp_path: Path) -> None:
    payload = "#!/bin/sh\necho fake arm64 cosign\n"
    arm_sha = hashlib.sha256(payload.encode()).hexdigest()
    pins = f"COSIGN_VERSION=2.0.0\nCOSIGN_SHA256={'0' * 64}\nCOSIGN_ARM64_SHA256={arm_sha}\n"
    repo = make_repo(tmp_path, pins)
    bin_dir = make_bin(tmp_path)
    uname = bin_dir / "uname"
    uname.write_text("#!/bin/sh\necho aarch64\n", encoding="utf-8")
    uname.chmod(0o755)
    dest = tmp_path / "local" / "bin"
    log = tmp_path / "curl.log"
    proc = run_cli(
        ["install-ci-tools", str(dest)],
        cwd=repo,
        env={
            "INSTALL_TOOLS": "cosign",
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "CURL_LOG": str(log),
            "FAKE_PAYLOAD": payload,
        },
    )
    assert proc.returncode == 0, proc.stderr
    assert "cosign-linux-arm64" in log.read_text()
    assert "cosign-linux-amd64" not in log.read_text()


def test_cosign_checksum_mismatch_is_refused(tmp_path: Path) -> None:
    pins = f"COSIGN_VERSION=2.0.0\nCOSIGN_SHA256={'0' * 64}\nCOSIGN_ARM64_SHA256={'0' * 64}\n"
    repo = make_repo(tmp_path, pins)
    bin_dir = make_bin(tmp_path)
    dest = tmp_path / "local" / "bin"
    log = tmp_path / "curl.log"
    proc = run_cli(
        ["install-ci-tools", str(dest)],
        cwd=repo,
        env={
            "INSTALL_TOOLS": "cosign",
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "CURL_LOG": str(log),
            "FAKE_PAYLOAD": "tampered payload",
        },
    )
    assert proc.returncode == 1
    assert "checksum mismatch for cosign" in proc.stderr
    assert not (dest / "cosign").exists()
