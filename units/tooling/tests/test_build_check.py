"""Committed host build checks import authoritative repository inputs."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from homelab.tooling import build_check

REPO = Path(__file__).resolve().parents[3]
SRC = REPO / "units" / "tooling" / "src"


def run_cli(
    args: list[str],
    *,
    cwd: Path,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    full_env = os.environ.copy()
    full_env["PYTHONPATH"] = str(SRC)
    if env:
        full_env.update(env)
    return subprocess.run(
        [sys.executable, "-m", "homelab.tooling.cli", "build-check", *args],
        cwd=cwd,
        env=full_env,
        text=True,
        capture_output=True,
        check=False,
    )


@pytest.fixture()
def repo_copy(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    shutil.copytree(
        REPO / "units",
        repo / "units",
        symlinks=True,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache"),
    )
    shutil.copytree(
        REPO / ".github" / "workflows",
        repo / ".github" / "workflows",
    )
    for name in ("pyproject.toml", "uv.lock"):
        shutil.copy2(REPO / name, repo / name)
    return repo


def mutate(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text, (path, old)
    path.write_text(text.replace(old, new), encoding="utf-8")


def make_image_root(tmp_path: Path, host: str) -> Path:
    root = tmp_path / f"{host}-image-root"
    suffix = 1
    while root.exists():
        suffix += 1
        root = tmp_path / f"{host}-image-root-{suffix}"
    (root / "etc/containers").mkdir(parents=True)
    (root / "etc/containers/policy.json").write_text(
        json.dumps({"default": [{"type": "insecureAcceptAnything"}]}),
        encoding="utf-8",
    )
    python = root / "usr/libexec/homelab/venv/bin/python"
    python.parent.mkdir(parents=True)
    python.write_text("", encoding="utf-8")
    site = root / "usr/libexec/homelab/venv/lib/python3.14/site-packages/homelab"
    (site / "boot_helper").mkdir(parents=True)
    (site / "boot_helper/__init__.py").write_text("", encoding="utf-8")
    if host == "laptop":
        layers = root / "usr/share/homelab/sysext/layers.toml"
        layers.parent.mkdir(parents=True)
        layers.write_text('host = "laptop"\n', encoding="utf-8")
        update = root / "usr/libexec/sysext-update"
        update.parent.mkdir(parents=True, exist_ok=True)
        update.write_text("#!/bin/sh\n", encoding="utf-8")
    return root


def test_committed_tree_passes_every_host() -> None:
    for host in build_check.HOSTS:
        assert build_check.check_host(REPO, host) == [], host
    for host in ("server", "edge", "laptop", "tang"):
        proc = run_cli([host, "--repo", str(REPO)], cwd=REPO)
        assert proc.returncode == 0, (host, proc.stderr)
        assert f"build-check: {host}: passed" in proc.stdout


def test_help_usage_and_unknown_host() -> None:
    help_proc = run_cli(["--help"], cwd=REPO)
    assert help_proc.returncode == 0
    assert "usage: homelab-tooling build-check" in help_proc.stdout
    missing = run_cli([], cwd=REPO)
    assert missing.returncode == 2
    assert "usage: homelab-tooling build-check" in missing.stderr
    unknown = run_cli(["nas", "--repo", str(REPO)], cwd=REPO)
    assert unknown.returncode == 2
    assert "build-check: unknown host: nas" in unknown.stderr
    bad_flag = run_cli(["server", "--wat"], cwd=REPO)
    assert bad_flag.returncode == 2
    assert "build-check: unknown argument" in bad_flag.stderr


def test_image_root_boot_contract_passes_and_refuses_tooling(tmp_path: Path) -> None:
    for host in ("server", "edge", "laptop"):
        image_root = make_image_root(tmp_path, host)
        proc = run_cli([host, "--repo", str(REPO), "--image-root", str(image_root)], cwd=REPO)
        assert proc.returncode == 0, (host, proc.stderr)
    root = make_image_root(tmp_path, "server")
    (root / "usr/libexec/homelab/venv/lib/python3.14/site-packages/homelab/tooling").mkdir()
    (root / "usr/libexec/homelab/venv/bin/check_runtime.py").write_text("", encoding="utf-8")
    proc = run_cli(["server", "--repo", str(REPO), "--image-root", str(root)], cwd=REPO)
    assert proc.returncode == 1
    assert "contains homelab.tooling" in proc.stderr
    assert "contains check module check_runtime.py" in proc.stderr


def test_missing_validation_stage_and_lint_fail(repo_copy: Path) -> None:
    containerfile = repo_copy / "units/hosts/server/image/Containerfile"
    mutate(containerfile, "RUN bootc container lint\n", "")
    proc = run_cli(["server", "--repo", str(repo_copy)], cwd=repo_copy)
    assert proc.returncode == 1
    assert "missing bootc container lint" in proc.stderr

    containerfile.write_text(
        (REPO / "units/hosts/server/image/Containerfile")
        .read_text(encoding="utf-8")
        .replace("FROM image AS validate\n", "FROM image AS scratch\n"),
        encoding="utf-8",
    )
    proc = run_cli(["server", "--repo", str(repo_copy)], cwd=repo_copy)
    assert proc.returncode == 1
    assert "must have one discarded validation stage" in proc.stderr


def test_validation_must_run_build_check_and_final_stage_must_be_from_image(
    repo_copy: Path,
) -> None:
    containerfile = repo_copy / "units/hosts/edge/image/Containerfile"
    mutate(containerfile, "build-check edge", "build-check server")
    proc = run_cli(["edge", "--repo", str(repo_copy)], cwd=repo_copy)
    assert proc.returncode == 1
    assert "does not run build-check edge" in proc.stderr

    containerfile.write_text(
        (REPO / "units/hosts/edge/image/Containerfile")
        .read_text(encoding="utf-8")
        .replace("FROM image\n", "", 1),
        encoding="utf-8",
    )
    proc = run_cli(["edge", "--repo", str(repo_copy)], cwd=repo_copy)
    assert proc.returncode == 1
    assert "must end with the final FROM image stage" in proc.stderr


def test_pin_and_base_mismatches_fail(repo_copy: Path) -> None:
    pins = repo_copy / "units/platform/state/pins.env"
    mutate(pins, "PYTHON_VERSION=3.14.10", "PYTHON_VERSION=3.14.11")
    proc = run_cli(["server", "--repo", str(repo_copy)], cwd=repo_copy)
    assert proc.returncode == 1
    assert "ARG PYTHON_VERSION default" in proc.stderr
    pins.write_text((REPO / "units/platform/state/pins.env").read_text(), encoding="utf-8")

    edge = repo_copy / "units/hosts/edge/image/Containerfile"
    mutate(
        edge,
        "ARG BASE_IMAGE=ghcr.io/ublue-os/ucore-minimal:stable",
        "ARG BASE_IMAGE=ghcr.io/ublue-os/ucore-minimal:stable-nvidia",
    )
    proc = run_cli(["edge", "--repo", str(repo_copy)], cwd=repo_copy)
    assert proc.returncode == 1
    assert "must not use the server-only stable-nvidia fallback" in proc.stderr

    server = repo_copy / "units/hosts/server/image/Containerfile"
    server.write_text(
        (REPO / "units/hosts/server/image/Containerfile")
        .read_text(encoding="utf-8")
        .replace("ghcr.io/ublue-os/ucore-minimal:stable-nvidia", "ghcr.io/other/base"),
        encoding="utf-8",
    )
    proc = run_cli(["server", "--repo", str(repo_copy)], cwd=repo_copy)
    assert proc.returncode == 1
    assert "must document the server-only stable-nvidia fallback" in proc.stderr


def test_removed_renderer_signing_and_custom_image_artifacts_fail(repo_copy: Path) -> None:
    for relative in (
        "units/platform/state/hosts.d/edge.env",
        "units/platform/state/modules/Containerfile.in",
        "units/platform/state/containers/cosign.pub",
        "units/hosts/server/image/boot-allowlist.toml",
        "units/hosts/laptop/state/rootfs/etc/example.in",
    ):
        path = repo_copy / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("fixture\n", encoding="utf-8")
        proc = run_cli(["edge", "--repo", str(repo_copy)], cwd=repo_copy)
        assert proc.returncode == 1, relative
    assert "artifact must be absent" in proc.stderr or "template must be absent" in proc.stderr


def test_policy_signing_tokens_and_extra_fields_fail(repo_copy: Path) -> None:
    policy = repo_copy / "units/platform/state/containers/policy.json"
    policy.write_text(
        json.dumps(
            {
                "default": [{"type": "insecureAcceptAnything"}],
                "transports": {"docker": {"sigstoreSigned": {}}},
            }
        ),
        encoding="utf-8",
    )
    proc = run_cli(["laptop", "--repo", str(repo_copy)], cwd=repo_copy)
    assert proc.returncode == 1
    assert "not the minimal default-allow policy" in proc.stderr
    assert "carries signing policy token sigstoreSigned" in proc.stderr


def test_tooling_copy_or_bad_uv_sync_fails(repo_copy: Path) -> None:
    containerfile = repo_copy / "units/hosts/server/image/Containerfile"
    containerfile.write_text(
        containerfile.read_text(encoding="utf-8").replace(
            "COPY units/hosts/server/state/rootfs/ /\n",
            "COPY units/hosts/server/state/rootfs/ /\nCOPY units/tooling/ /opt/tooling/\n",
            1,
        ),
        encoding="utf-8",
    )
    proc = run_cli(["server", "--repo", str(repo_copy)], cwd=repo_copy)
    assert proc.returncode == 1
    assert "copies a removed image or workspace tooling tree: units/tooling/" in proc.stderr
    mutate(
        containerfile,
        "uv sync --frozen --package homelab-boot-helper --no-dev --no-editable",
        "uv sync --frozen --no-dev --no-editable",
    )
    proc = run_cli(["server", "--repo", str(repo_copy)], cwd=repo_copy)
    assert proc.returncode == 1
    assert "syncs more than the boot-helper package" in proc.stderr


def test_copy_sources_and_unit_references_fail_on_missing_targets(repo_copy: Path) -> None:
    unit = repo_copy / "units/hosts/server/state/systemd/image-update.service"
    mutate(unit, "ExecStart=/usr/bin/bootc", "ExecStart=/usr/libexec/missing-helper")
    proc = run_cli(["server", "--repo", str(repo_copy)], cwd=repo_copy)
    assert proc.returncode == 1
    assert "runs uninstalled helper /usr/libexec/missing-helper" in proc.stderr

    unit.write_text(
        (REPO / "units/hosts/server/state/systemd/image-update.service")
        .read_text(encoding="utf-8")
        .replace("OnFailure=deploy-page@%n.service", "OnFailure=ghost@%n.service"),
        encoding="utf-8",
    )
    proc = run_cli(["server", "--repo", str(repo_copy)], cwd=repo_copy)
    assert proc.returncode == 1
    assert "fails into missing unit" in proc.stderr

    source = repo_copy / "units/hosts/server/state/rootfs/etc/example.conf"
    source.write_text("fixture\n", encoding="utf-8")
    containerfile = repo_copy / "units/hosts/server/image/Containerfile"
    mutate(
        containerfile,
        "COPY units/hosts/server/state/rootfs/ /",
        "COPY units/hosts/server/state/rootfs/ /\nCOPY units/no-such-source /etc/no-such",
    )
    proc = run_cli(["server", "--repo", str(repo_copy)], cwd=repo_copy)
    assert proc.returncode == 1
    assert "COPY source does not exist: units/no-such-source" in proc.stderr

    mutate(containerfile, "image-update.timer", "missing-update.timer")
    proc = run_cli(["server", "--repo", str(repo_copy)], cwd=repo_copy)
    assert proc.returncode == 1
    assert "image-update.timer is not enabled" in proc.stderr


def test_laptop_layers_must_be_exactly_three_with_bounded_payloads(repo_copy: Path) -> None:
    layers = repo_copy / "units/hosts/laptop/state/sysext/layers"
    extra = layers / "laptop-network"
    (extra / "usr").mkdir(parents=True)
    (extra / "manifest.toml").write_text(
        'name = "laptop-network"\nrequired = true\ncapability = "/usr/bin/tailscale"\n',
        encoding="utf-8",
    )
    (extra / "packages.txt").write_text("tailscale\n", encoding="utf-8")
    (extra / "payload.tsv").write_text(
        "units/hosts/laptop/state/sysext/layers/laptop-network/manifest.toml\t/usr/share/homelab/x\n",
        encoding="utf-8",
    )
    proc = run_cli(["laptop", "--repo", str(repo_copy)], cwd=repo_copy)
    assert proc.returncode == 1
    assert "must be exactly" in proc.stderr
    assert "laptop-network layer must be absent" in proc.stderr

    shutil.rmtree(extra)
    layer = layers / "laptop-session-apps"
    payload = layer / "payload.tsv"
    payload.write_text(
        payload.read_text(encoding="utf-8")
        + "units/hosts/laptop/state/sysext/layers/laptop-session-apps/manifest.toml\t/etc/os-release\n",
        encoding="utf-8",
    )
    proc = run_cli(["laptop", "--repo", str(repo_copy)], cwd=repo_copy)
    assert proc.returncode == 1
    assert "rejects /etc destination /etc/os-release" in proc.stderr

    payload.write_text(
        "units/hosts/laptop/state/sysext/layers/laptop-session-apps/manifest.toml\t/usr/bin/tool\n",
        encoding="utf-8",
    )
    desktop = layers / "laptop-desktop-runtime/payload.tsv"
    desktop.write_text(
        desktop.read_text(encoding="utf-8")
        + "units/hosts/laptop/state/sysext/layers/laptop-desktop-runtime/manifest.toml\t/usr/bin/tool\n",
        encoding="utf-8",
    )
    proc = run_cli(["laptop", "--repo", str(repo_copy)], cwd=repo_copy)
    assert proc.returncode == 1
    assert "shipped by both" in proc.stderr


def test_server_edge_and_tang_reject_removed_pipelines(repo_copy: Path) -> None:
    sysext = repo_copy / "units/hosts/server/state/sysext/layers"
    sysext.mkdir(parents=True)
    proc = run_cli(["server", "--repo", str(repo_copy)], cwd=repo_copy)
    assert proc.returncode == 1
    assert "server must not carry sysext support" in proc.stderr

    tang_image = repo_copy / "units/hosts/tang/image"
    tang_image.mkdir(parents=True)
    proc = run_cli(["tang", "--repo", str(repo_copy)], cwd=repo_copy)
    assert proc.returncode == 1
    assert "Tang must not have a bootc image directory" in proc.stderr
