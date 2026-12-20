"""boot-inputs hashes the classifier's boot set and records build arguments."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SRC = REPO / "units" / "tooling" / "src"


def run_cli(args: list[str], *, cwd: Path = REPO) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(SRC)
    return subprocess.run(
        [sys.executable, "-m", "homelab.tooling.cli", *args],
        cwd=cwd,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )


def digest(*args: str) -> str:
    proc = run_cli(["boot-inputs", *args])
    assert proc.returncode == 0, proc.stderr
    assert re.fullmatch(r"[0-9a-f]{64}", proc.stdout.strip()), proc.stdout
    return proc.stdout.strip()


def test_hash_is_deterministic_and_base_and_args_are_inputs() -> None:
    first = digest("--host", "server", "--base", "sha256:aaa")
    assert first == digest("--host", "server", "--base", "sha256:aaa")
    assert digest("--host", "server", "--base", "sha256:bbb") != first
    with_arg = digest(
        "--host",
        "server",
        "--base",
        "sha256:aaa",
        "--arg",
        "PAM_RSSH_VERSION=pam_rssh-v0.3.2",
    )
    assert with_arg != first
    assert (
        digest(
            "--host",
            "server",
            "--base",
            "sha256:aaa",
            "--arg",
            "PAM_RSSH_VERSION=pam_rssh-v0.3.3",
        )
        != with_arg
    )
    bad_arg = run_cli(["boot-inputs", "--host", "server", "--arg", "NO_EQUALS"])
    assert bad_arg.returncode == 2
    assert "boot-inputs: --arg takes NAME=VALUE" in bad_arg.stderr


def test_listed_inputs_are_boot_set_not_runtime_or_app_tree() -> None:
    proc = run_cli(["boot-inputs", "--host", "server", "--list"])
    assert proc.returncode == 0, proc.stderr
    lines = proc.stdout.splitlines()
    assert "units/hosts/server/image/Containerfile" in lines
    assert "units/hosts/server/state/systemd/sops-decrypt.service" in lines
    assert "units/platform/state/pins.env" in lines
    assert "units/tooling/src/homelab/tooling/images.py" in lines
    assert "units/tooling/src/homelab/tooling/publish.py" in lines
    assert not any(line.startswith("units/hosts/laptop/state/sysext/") for line in lines)
    assert not any(line.startswith("units/tooling/tests/") for line in lines)


def test_symlink_input_is_hashed_by_target_without_following() -> None:
    proc = run_cli(["boot-inputs", "--host", "laptop", "--base", "sha256:aaa", "--list"])
    assert proc.returncode == 0, proc.stderr
    assert "units/hosts/laptop/state/rootfs/etc/umbriel/config.toml" in proc.stdout.splitlines()
    value = digest("--host", "laptop", "--base", "sha256:aaa")
    assert re.fullmatch(r"[0-9a-f]{64}", value)


def test_help_and_unknown_host() -> None:
    help_proc = run_cli(["boot-inputs", "--help"])
    assert help_proc.returncode == 0
    assert "homelab-tooling boot-inputs --host <host>" in help_proc.stdout
    unknown = run_cli(["boot-inputs", "--host", "nas"])
    assert unknown.returncode == 2
    assert "boot-inputs: unknown host: nas" in unknown.stderr


def test_build_labels_and_push_compares_the_hash() -> None:
    images = (SRC / "homelab" / "tooling" / "images.py").read_text()
    assert "org.smores.boot-inputs" in images
    assert "boot-inputs={boot_inputs_value}" in images
    workflows = (REPO / ".github" / "workflows" / "publish-bootc.yml").read_text()
    assert "BOOT_INPUTS: ${{ steps.build.outputs.boot-inputs }}" in workflows
    assert "boot inputs unchanged" in workflows
    assert workflows.count('echo "digest=') == 2
