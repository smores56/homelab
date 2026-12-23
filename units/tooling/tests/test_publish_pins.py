"""refresh-pins resolves the moving base tag behind a host pins file."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
SRC = REPO / "units" / "tooling" / "src"
DIGEST = "sha256:" + "c" * 64
SHARED_PINS = """\
# shared pins
UCORE_TAG=stable
UCORE_IMAGE=ghcr.io/ublue-os/ucore-minimal:${UCORE_TAG}
EDGE_IMAGE=ghcr.io/ublue-os/ucore-minimal:stable
"""
LAPTOP_PINS = """\
# laptop pins
FEDORA_VERSION=45
BASE_IMAGE=ghcr.io/ublue-os/ucore-minimal:stable
"""


def write_executable(path: Path, body: str) -> None:
    path.write_text(body, encoding="utf-8")
    path.chmod(0o755)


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


def minimal_path(tmp_path: Path, extra: dict[str, str] | None = None) -> Path:
    bin_dir = tmp_path / "path-bin"
    bin_dir.mkdir(exist_ok=True)
    git = shutil.which("git")
    assert git
    link = bin_dir / "git"
    if not link.exists():
        link.symlink_to(git)
    for name, body in (extra or {}).items():
        write_executable(bin_dir / name, body)
    return bin_dir


@pytest.fixture()
def pins_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "units/platform/state").mkdir(parents=True)
    (repo / "units/hosts/laptop/state").mkdir(parents=True)
    (repo / "units/platform/state/pins.env").write_text(SHARED_PINS, encoding="utf-8")
    (repo / "units/hosts/laptop/state/pins.env").write_text(LAPTOP_PINS, encoding="utf-8")
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    return repo


def fake_skopeo_body() -> str:
    return (
        "#!/bin/sh\n"
        'if [ "${SKOPEO_FAIL:-0}" = "1" ]; then exit 1; fi\n'
        'printf "%s\\n" "${SKOPEO_DIGEST:-' + DIGEST + '}"\n'
    )


def test_help_usage_and_removed_write_flag(pins_repo: Path, tmp_path: Path) -> None:
    path = minimal_path(tmp_path)
    env = {"PATH": str(path)}
    help_proc = run_cli(["refresh-pins", "--help"], cwd=pins_repo, env=env)
    assert help_proc.returncode == 0
    assert "homelab-tooling refresh-pins [server|edge|laptop]" in help_proc.stdout
    assert "--check" in help_proc.stdout
    assert "--write" not in help_proc.stdout
    for args, fragment in (
        (["refresh-pins", "nosuch"], "usage: homelab-tooling refresh-pins"),
        (["refresh-pins", "server", "laptop"], "one host at a time"),
        (["refresh-pins", "--check", "--check"], "--check is given once"),
        (["refresh-pins", "server", "--write"], "usage: homelab-tooling refresh-pins"),
    ):
        proc = run_cli(args, cwd=pins_repo, env=env)
        assert proc.returncode == 2, args
        assert fragment in proc.stderr


def test_pins_program_carries_no_write_logic() -> None:
    source = (SRC / "homelab/tooling/pins.py").read_text(encoding="utf-8")
    assert "WRITABLE_PIN_KEYS" not in source
    assert "_rewrite_pins" not in source
    assert "--write" not in source


def test_host_without_skopeo_prints_tag_and_never_writes(pins_repo: Path, tmp_path: Path) -> None:
    path = minimal_path(tmp_path)
    env = {"PATH": str(path)}
    shared = pins_repo / "units/platform/state/pins.env"
    laptop = pins_repo / "units/hosts/laptop/state/pins.env"
    original_shared = shared.read_text()
    original_laptop = laptop.read_text()
    printed = run_cli(["refresh-pins", "server"], cwd=pins_repo, env=env)
    assert printed.returncode == 0, printed.stderr
    assert printed.stdout.strip() == "ghcr.io/ublue-os/ucore-minimal:stable"
    assert "skopeo is not installed" in printed.stderr
    assert "no pin needs refreshing" in printed.stderr
    checked = run_cli(["refresh-pins", "server", "--check"], cwd=pins_repo, env=env)
    assert checked.returncode == 0
    assert "resolves to unresolved" in checked.stdout
    edge = run_cli(["refresh-pins", "edge", "--check"], cwd=pins_repo, env=env)
    assert edge.returncode == 0
    assert "base ghcr.io/ublue-os/ucore-minimal:stable resolves to unresolved" in edge.stdout
    laptop_proc = run_cli(["refresh-pins", "laptop"], cwd=pins_repo, env=env)
    assert laptop_proc.returncode == 0
    assert laptop_proc.stdout.strip() == "ghcr.io/ublue-os/ucore-minimal:stable"
    assert shared.read_text() == original_shared
    assert laptop.read_text() == original_laptop


def test_host_with_skopeo_prints_resolved_digest(pins_repo: Path, tmp_path: Path) -> None:
    path = minimal_path(tmp_path, {"skopeo": fake_skopeo_body()})
    env = {"PATH": str(path), "SKOPEO_DIGEST": DIGEST}
    printed = run_cli(["refresh-pins", "server"], cwd=pins_repo, env=env)
    assert printed.returncode == 0, printed.stderr
    assert printed.stdout.strip() == f"ghcr.io/ublue-os/ucore-minimal:stable@{DIGEST}"
    checked = run_cli(["refresh-pins", "server", "--check"], cwd=pins_repo, env=env)
    assert checked.returncode == 0
    assert f"resolves to {DIGEST}" in checked.stdout

    fail = run_cli(["refresh-pins", "server"], cwd=pins_repo, env={**env, "SKOPEO_FAIL": "1"})
    assert fail.returncode == 2
    assert "cannot read ghcr.io/ublue-os/ucore-minimal:stable from the registry" in fail.stderr
    bad = run_cli(["refresh-pins", "server"], cwd=pins_repo, env={**env, "SKOPEO_DIGEST": "nope"})
    assert bad.returncode == 2
    assert "no usable digest" in bad.stderr


def test_laptop_base_tag_resolves_without_touching_release_pins(
    pins_repo: Path, tmp_path: Path
) -> None:
    path = minimal_path(tmp_path, {"skopeo": fake_skopeo_body()})
    env = {"PATH": str(path), "SKOPEO_DIGEST": DIGEST}
    laptop = pins_repo / "units/hosts/laptop/state/pins.env"
    original = laptop.read_text()
    printed = run_cli(["refresh-pins", "laptop"], cwd=pins_repo, env=env)
    assert printed.returncode == 0, printed.stderr
    assert printed.stdout.strip() == f"ghcr.io/ublue-os/ucore-minimal:stable@{DIGEST}"
    assert laptop.read_text() == original
    checked = run_cli(["refresh-pins", "laptop", "--check"], cwd=pins_repo, env=env)
    assert checked.returncode == 0
    assert f"base ghcr.io/ublue-os/ucore-minimal:stable resolves to {DIGEST}" in checked.stdout


def test_base_tag_refusals(pins_repo: Path, tmp_path: Path) -> None:
    path = minimal_path(tmp_path, {"skopeo": fake_skopeo_body()})
    env = {"PATH": str(path), "SKOPEO_DIGEST": DIGEST}
    shared = pins_repo / "units/platform/state/pins.env"
    original = shared.read_text()
    try:
        for value, fragment in (
            ("ghcr.io/x/ucore:latest", "must be a stream tag, not :latest"),
            ("ghcr.io/x/ucore@sha256:abc", "must be a stream tag, not a digest"),
            ("ustream", "is not a tagged reference"),
        ):
            shared.write_text(
                original.replace("ghcr.io/ublue-os/ucore-minimal:${UCORE_TAG}", value)
            )
            proc = run_cli(["refresh-pins", "server"], cwd=pins_repo, env=env)
            assert proc.returncode == 2, value
            assert fragment in proc.stderr
    finally:
        shared.write_text(original)

    laptop = pins_repo / "units/hosts/laptop/state/pins.env"
    laptop_original = laptop.read_text()
    try:
        laptop.write_text(
            laptop_original.replace(
                "ghcr.io/ublue-os/ucore-minimal:stable",
                "ghcr.io/ublue-os/ucore-minimal:stable-nvidia",
            )
        )
        proc = run_cli(["refresh-pins", "laptop"], cwd=pins_repo, env=env)
        assert proc.returncode == 2
        assert "BASE_IMAGE must match the shared uCore stream" in proc.stderr
    finally:
        laptop.write_text(laptop_original)
