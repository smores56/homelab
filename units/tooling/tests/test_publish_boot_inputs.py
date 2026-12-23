"""boot-inputs hashes the committed final-image inputs only."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

from homelab.tooling import _publish

REPO = Path(__file__).resolve().parents[3]
SRC = REPO / "units" / "tooling" / "src"


def run_cli(
    args: list[str],
    *,
    cwd: Path = REPO,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    full_env = os.environ.copy()
    full_env["PYTHONPATH"] = str(SRC)
    full_env.pop("GITHUB_OUTPUT", None)
    if env:
        full_env.update(env)
    return subprocess.run(
        [sys.executable, "-m", "homelab.tooling.cli", "boot-inputs", *args],
        cwd=cwd,
        env=full_env,
        text=True,
        capture_output=True,
        check=False,
    )


def digest(*args: str, cwd: Path = REPO, env: dict[str, str] | None = None) -> str:
    proc = run_cli([*args], cwd=cwd, env=env)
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
        "PAM_RSSH_VERSION=pam_rssh-v1.2.1",
    )
    assert with_arg != first
    assert (
        digest(
            "--host",
            "server",
            "--base",
            "sha256:aaa",
            "--arg",
            "PAM_RSSH_VERSION=pam_rssh-v1.2.2",
        )
        != with_arg
    )
    bad_arg = run_cli(["--host", "server", "--arg", "NO_EQUALS"])
    assert bad_arg.returncode == 2
    assert "boot-inputs: --arg takes NAME=VALUE" in bad_arg.stderr


def test_listed_inputs_are_committed_final_image_inputs() -> None:
    server = run_cli(["--host", "server", "--list"])
    assert server.returncode == 0, server.stderr
    server_lines = server.stdout.splitlines()
    for expected in (
        "units/hosts/server/image/Containerfile",
        "units/platform/state/pins.env",
        "units/hosts/server/state/systemd/sops-decrypt.service",
        "units/hosts/server/state/rootfs/etc/tmpfiles.d/homelab.conf",
        "units/platform/state/systemd/boot-counter.service",
        "units/boot-helper/src/homelab/boot_helper/storage.py",
        ".github/workflows/publish-bootc.yml",
        ".github/workflows/publish.yml",
    ):
        assert expected in server_lines, expected
    for forbidden in (
        "units/hosts/server/image/modules.txt",
        "units/hosts/server/image/fragments/host.Containerfile",
        "units/hosts/server/image/boot-allowlist.toml",
        "units/platform/state/modules/Containerfile.in",
        "units/python-base/image/Containerfile",
        "units/agents/agent-runtime/image/Containerfile",
        "units/tooling/src/homelab/tooling/images.py",
        "units/tooling/tests/test_build_check.py",
        "units/materia/state/secrets/vault.yml",
        "units/hosts/laptop/state/sysext/layers/laptop-session-apps/manifest.toml",
    ):
        assert forbidden not in server_lines, forbidden
    assert not any("__pycache__" in line or line.endswith(".pyc") for line in server_lines)

    edge = run_cli(["--host", "edge", "--list"])
    assert edge.returncode == 0, edge.stderr
    edge_lines = edge.stdout.splitlines()
    assert "units/hosts/edge/image/Containerfile" in edge_lines
    assert "units/hosts/edge/state/systemd/deploy-page@.service" in edge_lines
    assert "units/platform/state/systemd/firewall-zones.service" in edge_lines
    assert not any("units/hosts/server/state/" in line for line in edge_lines)

    laptop = run_cli(["--host", "laptop", "--list"])
    assert laptop.returncode == 0, laptop.stderr
    laptop_lines = laptop.stdout.splitlines()
    assert "units/hosts/laptop/image/Containerfile" in laptop_lines
    assert "units/hosts/laptop/state/pins.env" in laptop_lines
    assert "units/hosts/laptop/state/sysext/layers.toml" in laptop_lines
    assert "units/platform/state/sysext/sysext-update.sh" in laptop_lines
    assert "units/hosts/laptop/state/systemd/sysext-update.service" in laptop_lines
    assert not any("units/hosts/laptop/state/sysext/layers/" in line for line in laptop_lines)

    for host in _publish.HOSTS:
        listed = run_cli(["--host", host, "--list"])
        assert listed.returncode == 0
        assert all("units/dotfiles/" not in line for line in listed.stdout.splitlines())


def test_help_and_removed_host() -> None:
    help_proc = run_cli(["--help"])
    assert help_proc.returncode == 0
    assert "homelab-tooling boot-inputs --host <host>" in help_proc.stdout
    unknown = run_cli(["--host", "tang"])
    assert unknown.returncode == 2
    assert "boot-inputs: unknown host: tang" in unknown.stderr


def test_digest_tracks_copied_input_bytes_only(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "units/tooling").mkdir(parents=True)
    (repo / "units/tooling/pyproject.toml").write_text(
        "[project]\nname='tooling'\n", encoding="utf-8"
    )
    (repo / "units/hosts/server/image").mkdir(parents=True)
    (repo / "units/hosts/server/state/rootfs/etc").mkdir(parents=True)
    (repo / "units/platform/state").mkdir(parents=True)
    (repo / ".github/workflows").mkdir(parents=True)
    (repo / "units/platform/state/pins.env").write_text(
        "UCORE_IMAGE=ghcr.io/ublue-os/ucore-minimal:stable\n", encoding="utf-8"
    )
    (repo / ".github/workflows/publish.yml").write_text("name: publish\n", encoding="utf-8")
    (repo / "units/hosts/server/state/rootfs/etc/profile").write_text("A=1\n", encoding="utf-8")
    (repo / "units/hosts/server/image/Containerfile").write_text(
        "ARG BASE_IMAGE=ghcr.io/ublue-os/ucore-minimal:stable\n"
        "FROM ${BASE_IMAGE} AS image\n"
        "COPY units/hosts/server/state/rootfs/ /\n"
        "FROM image AS validate\n"
        "COPY units/ /repo/units/\n"
        "FROM image\n",
        encoding="utf-8",
    )
    before = digest("--host", "server", "--base", "sha256:aaa", cwd=repo)

    runtime = repo / "units/materia/state/secrets"
    runtime.mkdir(parents=True)
    (runtime / "vault.yml").write_text("runtime\n", encoding="utf-8")
    (repo / "units/hosts/server/state/rootfs/usr/share/ignored").mkdir(parents=True)
    (repo / "units/hosts/server/state/rootfs/usr/share/ignored/x").write_text(
        "still copied\n", encoding="utf-8"
    )
    assert digest("--host", "server", "--base", "sha256:aaa", cwd=repo) != before
    (repo / "units/hosts/server/state/rootfs/usr/share/ignored/x").unlink()
    assert digest("--host", "server", "--base", "sha256:aaa", cwd=repo) == before
    (repo / "units/hosts/server/state/rootfs/etc/profile").write_text("A=2\n", encoding="utf-8")
    assert digest("--host", "server", "--base", "sha256:aaa", cwd=repo) != before


def test_build_labels_and_push_compares_the_hash() -> None:
    images = (SRC / "homelab" / "tooling" / "images.py").read_text()
    assert "org.smores.boot-inputs" in images
    assert "boot-inputs={boot_inputs_value}" in images
    workflows = (REPO / ".github" / "workflows" / "publish-bootc.yml").read_text()
    assert "BOOT_INPUTS: ${{ steps.build.outputs.boot-inputs }}" in workflows
    assert "boot inputs unchanged" in workflows
