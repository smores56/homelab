"""Offline guarantees for the operator's agent runtime drill.

The drill itself needs smortress, so this pins the contract a tree can answer:
its documented subcommands, root refusal, dry-run plans that execute nothing,
and the probes that treat an operator path as data rather than shell text.
"""

from __future__ import annotations

import glob
import inspect
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from homelab.tooling import agent_runtime_drill
from homelab.tooling.agent_runtime_drill import FILE_PROBE, RESTICPROFILE_IMAGE, TREE_PROBE

REPO = Path(__file__).resolve().parents[3]
SOURCE = REPO / "units/tooling/src/homelab/tooling/agent_runtime_drill.py"


def write_executable(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


@pytest.fixture
def shims(tmp_path: Path) -> tuple[Path, Path]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    calls = tmp_path / "calls"
    calls.write_text("", encoding="utf-8")
    for name in ("podman", "restic", "setpriv", "chown", "python3", "stat"):
        write_executable(
            bin_dir / name,
            f"""#!/usr/bin/env bash
printf '%s\\n' "{name} $*" >>"$DRILL_CALLS"
exit 0
""",
        )
    return bin_dir, calls


def drill_env(bin_dir: Path, calls: Path) -> dict[str, str]:
    merged = os.environ.copy()
    merged["PYTHONPATH"] = str(REPO / "units/tooling/src")
    merged["PATH"] = f"{bin_dir}:{os.environ['PATH']}"
    merged["DRILL_CALLS"] = str(calls)
    return merged


def run_drill(
    bin_dir: Path,
    calls: Path,
    *args: str,
) -> subprocess.CompletedProcess[str]:
    calls.write_text("", encoding="utf-8")
    return subprocess.run(
        [sys.executable, "-m", "homelab.tooling.cli", "agent-runtime-drill", *args],
        cwd=REPO,
        env=drill_env(bin_dir, calls),
        capture_output=True,
        text=True,
        check=False,
    )


def run_dry(
    bin_dir: Path,
    calls: Path,
    *args: str,
) -> subprocess.CompletedProcess[str]:
    return run_drill(bin_dir, calls, "--dry-run", *args)


def combined(proc: subprocess.CompletedProcess[str]) -> str:
    return proc.stdout + proc.stderr


def test_help_exits_zero_documents_subcommands_and_dry_run(
    shims: tuple[Path, Path],
) -> None:
    bin_dir, calls = shims
    proc = run_dry(bin_dir, calls, "--help")
    assert proc.returncode == 0, combined(proc)
    for subcommand in ("mounts", "credentials", "restore"):
        assert re.search(rf"^  {subcommand}\b", combined(proc), re.M)
    assert "--dry-run" in combined(proc)
    assert "default: /var/tmp" not in combined(proc)


@pytest.mark.parametrize("invocation", [("mounts",), ("credentials",), ("restore", "agent-local")])
def test_unprivileged_real_run_is_refused_and_names_privilege(
    shims: tuple[Path, Path],
    invocation: tuple[str, ...],
) -> None:
    if os.geteuid() == 0:
        pytest.skip("the suite is running as root")
    bin_dir, calls = shims
    proc = run_drill(bin_dir, calls, *invocation)
    assert proc.returncode != 0
    assert re.search(r"root|sudo", combined(proc), re.I)


@pytest.mark.parametrize(
    "args",
    [
        ("--nonsense",),
        ("restore",),
        ("--dry-run", "restore", "nonsense"),
        ("--dry-run", "restore", "agent-local", "--backend", "bogus"),
        ("--dry-run", "mounts", "agent-local"),
        ("--dry-run",),
    ],
)
def test_invalid_invocations_are_refused(
    shims: tuple[Path, Path],
    args: tuple[str, ...],
) -> None:
    bin_dir, calls = shims
    proc = run_drill(bin_dir, calls, *args)
    assert proc.returncode != 0
    assert calls.read_text(encoding="utf-8") == ""


def test_dry_run_mounts_plans_and_executes_nothing(shims: tuple[Path, Path]) -> None:
    bin_dir, calls = shims
    proc = run_dry(bin_dir, calls, "mounts")
    assert proc.returncode == 0, combined(proc)
    text = combined(proc)
    assert "/var/srv/github" in text
    assert "podman exec" in text
    assert calls.read_text(encoding="utf-8") == ""


def test_dry_run_credentials_plans_every_secret(shims: tuple[Path, Path]) -> None:
    bin_dir, calls = shims
    proc = run_dry(bin_dir, calls, "credentials")
    assert proc.returncode == 0, combined(proc)
    text = combined(proc)
    for secret in ("restic-password", "r2-credentials", "age-identity"):
        assert secret in text
    assert calls.read_text(encoding="utf-8") == ""


def test_dry_run_restore_plans_every_backend_and_source_disk(
    shims: tuple[Path, Path],
) -> None:
    bin_dir, calls = shims
    proc = run_dry(bin_dir, calls, "restore", "agent-local", "--backend", "all")
    assert proc.returncode == 0, combined(proc)
    text = combined(proc)
    for backend in ("ssd", "hdd", "r2"):
        assert f"--name resticprofile-restore-agent-local-{backend}" in text
    assert RESTICPROFILE_IMAGE in text
    assert "restore latest --tag unit:agent-local,verified" in text
    assert re.search(r"restoring into /var/lib/restic/(ssd|hdd)/", text)
    assert calls.read_text(encoding="utf-8") == ""


def test_dry_run_restore_honours_target(shims: tuple[Path, Path]) -> None:
    bin_dir, calls = shims
    proc = run_dry(
        bin_dir,
        calls,
        "restore",
        "agent-local",
        "--target",
        "/var/tmp/agent-drill-proof",
    )
    assert proc.returncode == 0, combined(proc)
    assert "/var/tmp/agent-drill-proof" in combined(proc)
    assert calls.read_text(encoding="utf-8") == ""


def test_probe_constants_treat_path_as_positional_data() -> None:
    for probe in (TREE_PROBE, FILE_PROBE):
        assert "$1" in probe
        variables = set(re.findall(r"\$\{?([A-Za-z0-9_]+)", probe))
        assert variables == {"1"}
    assert 'ls -A -- "$1" >/dev/null 2>&1' in TREE_PROBE
    assert 'cat -- "$1" >/dev/null 2>&1' in FILE_PROBE
    assert "eval(" not in SOURCE.read_text(encoding="utf-8")


def test_podman_probes_and_secrets_never_print_values() -> None:
    source = SOURCE.read_text(encoding="utf-8")
    assert source.count('"podman", "exec"') == source.count('"podman", "exec", "--user"')
    assert not re.search(r"(?:^|[^A-Za-z0-9_])(?:cat|head|tail|strings|xxd)\s+[\"$]", source)
    for forbidden in (
        "restic restore",
        "restic snapshots",
        "restic dump",
        "restic mount",
        "restic backup",
    ):
        assert forbidden not in source


def test_restore_static_guards_pin_the_safe_shape() -> None:
    source = SOURCE.read_text(encoding="utf-8")
    assert '["mountpoint", "-q", candidate]' in source
    assert "resolves to the root filesystem" in source
    assert "is not empty" in source
    assert "inside the live dataset" in source
    assert 'unit != "agent-local"' in source
    assert 'if backend in {"ssd", "hdd", "r2"}' in source
    assert "resticprofile-restore-{profile}" in source
    assert '["chown", "-R", "1000:1000", root]' in source
    assert "refuses a second restore into the same target" in source
    assert "opencode/bin" in source
    assert "MemoryIndex" not in source
    assert '[ "restic",' not in source


def test_transient_rule_and_definition_audit_pin_their_globs() -> None:
    source = SOURCE.read_text(encoding="utf-8")
    assert "def _container_is_transient(self, container: str)" in source
    assert "self._container_is_transient(container)" in source
    transient = inspect.getsource(agent_runtime_drill.Drill._container_is_transient)
    assert "Type=oneshot" in transient
    assert "--rm" not in transient
    assert "-backup-.*\\.service$|-backup@.*\\.timer$" in source
    for pattern in (
        "units/materia/state/components/agent/agent-*.container",
        "units/materia/state/components/agent/agent-*.service",
        "units/materia/state/components/host-jobs/*.service",
    ):
        assert pattern in source
        assert glob.glob(str(REPO / pattern))
