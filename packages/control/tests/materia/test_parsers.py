"""Real external parser checks with explicit skips when a tool is absent."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from homelab.control.inventory.materia_source import parse_unit_file

MINIMUM_QUADLET_VERSION = (6, 0)


def test_systemd_analyze_accepts_every_component_service_and_timer(
    state_root: Path, tmp_path: Path
) -> None:
    systemd_analyze = shutil.which("systemd-analyze")
    if systemd_analyze is None:
        pytest.skip("systemd-analyze is not on PATH (CI installs systemd)")

    units = sorted(
        [
            *(state_root.glob("components/*/*.service")),
            *(state_root.glob("components/*/*.timer")),
        ]
    )
    assert units
    root = tmp_path / "systemd-root"
    unit_dir = root / "etc/systemd/system"
    unit_dir.mkdir(parents=True)
    unit_names: list[str] = []
    stub_paths: set[str] = set()
    for path in units:
        target = unit_dir / path.name
        shutil.copyfile(path, target)
        unit_names.append(path.name)
        parsed = parse_unit_file(path)
        for section in parsed.sections:
            for key in (
                "ExecStart",
                "ExecStartPre",
                "ExecStartPost",
                "ExecStop",
                "ExecStopPost",
                "ExecReload",
            ):
                for raw_value in parsed.values(section, key):
                    value = raw_value.lstrip("-@+!:")
                    if not value.strip():
                        continue
                    token = value.split()[0]
                    if token.startswith("/"):
                        stub_paths.add(token)
    assert len(unit_names) == len(set(unit_names))
    for executable in sorted(stub_paths):
        stub = root / executable.lstrip("/")
        stub.parent.mkdir(parents=True, exist_ok=True)
        stub.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        stub.chmod(0o755)

    completed = subprocess.run(
        [
            systemd_analyze,
            "verify",
            f"--root={root}",
            "--recursive-errors=no",
            *sorted(unit_names),
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr


def _quadlet_generator() -> str | None:
    for candidate in (
        "/usr/libexec/podman/quadlet",
        "/usr/lib/systemd/system-generators/podman-system-generator",
    ):
        if os.access(candidate, os.X_OK):
            return candidate
    for name in ("podman-system-generator", "podman-quadlet", "quadlet"):
        discovered = shutil.which(name)
        if discovered is not None:
            return discovered
    return None


def _quadlet_generator_version(generator: str) -> tuple[int, ...] | None:
    completed = subprocess.run(
        [generator, "--version"],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    match = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", completed.stdout + completed.stderr)
    if completed.returncode != 0 or match is None:
        return None
    return tuple(int(part or 0) for part in match.groups())


def test_podman_quadlet_generator_accepts_every_native_quadlet(
    state_root: Path, tmp_path: Path
) -> None:
    generator = _quadlet_generator()
    if generator is None:
        pytest.skip("podman Quadlet generator is not available on this host (CI installs Podman)")
    version = _quadlet_generator_version(generator)
    if version is None or version < MINIMUM_QUADLET_VERSION:
        pytest.skip(
            f"podman Quadlet generator {version} predates the Podman "
            f"{'.'.join(map(str, MINIMUM_QUADLET_VERSION))}+ keys the host units use"
        )

    quadlets = sorted(
        [
            *(state_root.glob("components/*/*.container")),
            *(state_root.glob("components/*/*.network")),
        ]
    )
    assert quadlets
    source_dir = tmp_path / "quadlets"
    output_dir = tmp_path / "out"
    source_dir.mkdir()
    output_dir.mkdir()
    for path in quadlets:
        shutil.copyfile(path, source_dir / path.name)
    environment = os.environ.copy()
    environment["QUADLET_UNIT_DIRS"] = str(source_dir)
    completed = subprocess.run(
        [generator, str(output_dir)],
        capture_output=True,
        text=True,
        env=environment,
        check=False,
        timeout=120,
    )
    combined = completed.stdout + completed.stderr
    assert completed.returncode == 0, combined
    assert "unsupported key" not in combined
    assert "processing encountered some errors" not in combined
    assert any(output_dir.iterdir()), "Quadlet generator produced no units"


def test_materia_validate_smoke_skips_when_the_cli_is_unavailable(
    state_root: Path,
) -> None:
    materia = shutil.which("materia")
    if materia is None:
        pytest.skip(
            "materia CLI is not on PATH; live-host validation needs systemd D-Bus and Podman sockets"
        )
    environment = os.environ.copy()
    environment.update(
        {
            "MATERIA_ATTRIBUTES": "sops",
            "MATERIA_SOPS__BASE_DIR": "secrets",
            "MATERIA_SOPS__VAULTS": "vault.yml",
        }
    )
    completed = subprocess.run(
        [materia, "validate", "--source", str(state_root)],
        capture_output=True,
        text=True,
        env=environment,
        check=False,
        timeout=120,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr


def test_bash_syntax_accepts_every_native_script(state_root: Path) -> None:
    bash = shutil.which("bash")
    if bash is None:
        pytest.skip("bash is not on PATH")
    scripts = sorted(state_root.glob("components/*/*.sh"))
    assert scripts
    for script in scripts:
        completed = subprocess.run(
            [bash, "-n", str(script)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert completed.returncode == 0, f"{script}: {completed.stderr}"
