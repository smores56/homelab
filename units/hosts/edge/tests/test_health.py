"""Behavior tests for the edge's shared greenboot health check."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    shutil.which("bash") is None,
    reason="bash is required to run the shared greenboot health script",
)


@dataclass
class HealthEnv:
    repo_root: Path
    log: Path
    marker: Path
    env: dict[str, str]

    @property
    def check(self) -> Path:
        return self.repo_root / "units/platform/state/greenboot/required.d/10-health.sh"

    @property
    def assertions(self) -> Path:
        return self.repo_root / "units/platform/state/greenboot/assertions.d/edge/10-health.sh"

    def run(self, **overrides: str) -> subprocess.CompletedProcess[str]:
        env = dict(self.env)
        env.update(overrides)
        return subprocess.run(
            ["bash", str(self.check)],
            check=False,
            capture_output=True,
            text=True,
            env=env,
        )

    def probe_lines(self) -> list[str]:
        text = self.log.read_text(encoding="utf-8")
        return [line for line in text.splitlines() if line]

    def reset_log(self) -> None:
        self.log.write_text("", encoding="utf-8")


def _script(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    path.chmod(0o755)


@pytest.fixture
def health_env(tmp_path: Path, repo_root: Path) -> HealthEnv:
    bin_dir = tmp_path / "bin"
    _script(
        bin_dir / "curl",
        """#!/usr/bin/env bash
for argument; do
    case $argument in
        https://*) url=$argument ;;
    esac
done
status=${STUB_CURL_STATUS:-}
if [[ -z $status ]]; then
    case $url in
        https://photos.sammohr.dev/*) status=${STUB_UPSTREAM_STATUS:-200} ;;
        https://opds.sammohr.dev/*) status=${STUB_UPSTREAM_STATUS:-401} ;;
        https://recovery.sammohr.dev/*) status=${STUB_UPSTREAM_STATUS:-401} ;;
        https://wallpapers.sammohr.dev/*) status=${STUB_UPSTREAM_STATUS:-200} ;;
        https://bootstrap.sammohr.dev/*) status=302 ;;
        https://resume.sammohr.dev/*) status=302 ;;
        https://keyboards.sammohr.dev/*) status=${STUB_KEYBOARDS_STATUS:-301} ;;
        https://sammohr.dev/*) status=${STUB_APEX_STATUS:-200} ;;
        https://mta-sts.sammohr.dev/.well-known/mta-sts.txt) status=200 ;;
        *) status=200 ;;
    esac
fi
printf '%s\\n' "$url" >>"$STUB_LOG"
printf '%s' "$status"
exit "${STUB_CURL_EXIT:-0}"
""",
    )
    _script(
        bin_dir / "systemctl",
        """#!/usr/bin/env bash
for argument; do last=$argument; done
[[ $last == "${STUB_INACTIVE:-none}" ]] && exit 3
exit 0
""",
    )
    _script(bin_dir / "tailscale", '#!/usr/bin/env bash\nexit "${STUB_TAILSCALE_EXIT:-0}"\n')
    log = tmp_path / "probes"
    log.write_text("", encoding="utf-8")
    marker = tmp_path / "first-sync.complete"
    marker.write_text("", encoding="utf-8")
    env = os.environ.copy()
    env.update(
        {
            "GREENBOOT_EDGE_BUDGET": "0",
            "GREENBOOT_ASSERTIONS_DIR": str(
                repo_root / "units/platform/state/greenboot/assertions.d/edge"
            ),
            "GREENBOOT_EDGE_SYNC_MARKER": str(marker),
            "STUB_LOG": str(log),
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
        }
    )
    return HealthEnv(repo_root=repo_root, log=log, marker=marker, env=env)


def _combined(proc: subprocess.CompletedProcess[str]) -> str:
    return proc.stdout + proc.stderr


def test_serving_edge_passes(health_env: HealthEnv) -> None:
    proc = health_env.run()
    assert proc.returncode == 0, _combined(proc)
    assert len(health_env.probe_lines()) == 9
    output = _combined(proc)
    assert "photos.sammohr.dev: answered 200 (advisory" in output
    assert "opds.sammohr.dev: answered 401 (advisory" in output
    assert "recovery.sammohr.dev: answered 401 (advisory" in output
    assert "wallpapers.sammohr.dev: answered 200 (advisory" in output
    assert any(
        "https://mta-sts.sammohr.dev/.well-known/mta-sts.txt" in line
        for line in health_env.probe_lines()
    )


def test_upstreams_502_never_fail_boot(health_env: HealthEnv) -> None:
    proc = health_env.run(STUB_UPSTREAM_STATUS="502")
    assert proc.returncode == 0, _combined(proc)
    output = _combined(proc)
    assert "photos.sammohr.dev: answered 502 (advisory" in output
    assert "opds.sammohr.dev: answered 502 (advisory" in output
    assert "recovery.sammohr.dev: answered 502 (advisory" in output
    assert "wallpapers.sammohr.dev: answered 502 (advisory" in output
    lines = health_env.probe_lines()
    for name in ("photos", "opds", "recovery", "wallpapers"):
        assert sum(f"{name}.sammohr.dev" in line for line in lines) == 1


def test_wrong_status_fails_deployment(health_env: HealthEnv) -> None:
    proc = health_env.run(STUB_CURL_STATUS="500")
    assert proc.returncode != 0
    assert "expected 302" in _combined(proc)


def test_apex_wrong_status_fails(health_env: HealthEnv) -> None:
    proc = health_env.run(STUB_APEX_STATUS="502")
    assert proc.returncode != 0
    assert "sammohr.dev: answered 502, expected 200" in _combined(proc)


def test_redirect_wrong_status_fails(health_env: HealthEnv) -> None:
    proc = health_env.run(STUB_KEYBOARDS_STATUS="200")
    assert proc.returncode != 0
    assert "keyboards.sammohr.dev: answered 200, expected 301" in _combined(proc)


def test_required_probes_are_only_owned_names(health_env: HealthEnv) -> None:
    assertions = health_env.assertions.read_text(encoding="utf-8")
    lines = assertions.splitlines()
    for name in ("photos", "opds", "recovery", "wallpapers"):
        assert not any(re.match(rf"^\s*probe_name {name}\.", line) for line in lines)
    for name, code in (
        ("bootstrap.sammohr.dev", "302"),
        ("sammohr.dev", "200"),
        ("resume.sammohr.dev", "302"),
        ("keyboards.sammohr.dev", "301"),
    ):
        assert any(re.match(rf"^\s*probe_name {re.escape(name)} {code}$", line) for line in lines)
    assert any(
        re.match(
            r"^\s*probe_name mta-sts\.sammohr\.dev 200 /\.well-known/mta-sts\.txt$",
            line,
        )
        for line in lines
    )


def test_advisory_probes_fit_unit_timeout(health_env: HealthEnv) -> None:
    assertions = health_env.assertions.read_text(encoding="utf-8")
    match = re.search(
        r"probe_advisory\(\) \{(.*?)^[ \t]*\}",
        assertions,
        re.MULTILINE | re.DOTALL,
    )
    assert match is not None
    body = match.group(1)
    assert "--max-time 3" in body
    assert "--max-time 10" not in body


def test_caddy_down_fails_deployment(health_env: HealthEnv) -> None:
    proc = health_env.run(STUB_INACTIVE="caddy")
    assert proc.returncode != 0
    assert "caddy: not active" in _combined(proc)


def test_unjoined_tailnet_fails_deployment(health_env: HealthEnv) -> None:
    proc = health_env.run(STUB_TAILSCALE_EXIT="1")
    assert proc.returncode != 0
    assert "not joined" in _combined(proc)


def test_check_ships_executable(health_env: HealthEnv) -> None:
    assert os.access(health_env.check, os.X_OK)


def test_budget_stays_inside_greenboot_timeout(health_env: HealthEnv) -> None:
    assertions = health_env.assertions.read_text(encoding="utf-8")
    budget_match = re.search(r"GREENBOOT_EDGE_BUDGET:-([0-9]+)", assertions)
    assert budget_match is not None
    budget = int(budget_match.group(1))
    dropin = (
        health_env.repo_root / "units/hosts/edge/state/rootfs/usr/lib/systemd/system/"
        "greenboot-healthcheck.service.d/10-materia.conf"
    ).read_text(encoding="utf-8")
    timeout_match = re.search(r"(?m)^TimeoutStartSec=([0-9]+)$", dropin)
    assert timeout_match is not None
    assert budget < int(timeout_match.group(1))


def test_greenboot_waits_for_first_sync_before_probing(health_env: HealthEnv) -> None:
    health_env.marker.unlink()
    proc = health_env.run()
    assert proc.returncode != 0
    assert "materia: first sync not complete" in _combined(proc)
    assert health_env.probe_lines() == []


def test_controller_writes_first_sync_marker_after_success(health_env: HealthEnv) -> None:
    controller = (
        health_env.repo_root / "units/hosts/edge/state/systemd/gateway-update.service"
    ).read_text(encoding="utf-8")
    assert "ExecStartPost=/usr/bin/touch /var/lib/materia/first-sync.complete" in controller
    assert "OnFailure=deploy-page@%n.service" in controller
    assertions = health_env.assertions.read_text(encoding="utf-8")
    assert "first-sync.complete" in assertions


def test_greenboot_ordered_after_controller(health_env: HealthEnv) -> None:
    dropin = (
        (
            health_env.repo_root / "units/hosts/edge/state/rootfs/usr/lib/systemd/system/"
            "greenboot-healthcheck.service.d/10-materia.conf"
        )
        .read_text(encoding="utf-8")
        .splitlines()
    )
    assert "Wants=gateway-update.service" in dropin
    assert "After=gateway-update.service" in dropin
    assert "TimeoutStartSec=600" in dropin
    containerfile = (health_env.repo_root / "units/hosts/edge/image/Containerfile").read_text(
        encoding="utf-8"
    )
    assert (
        "greenboot-healthcheck.service.d/10-materia.conf" in containerfile
        or "COPY units/hosts/edge/state/rootfs/ /" in containerfile
    )


def test_caddy_and_recovery_services_must_be_active(health_env: HealthEnv) -> None:
    recovery = health_env.run(STUB_INACTIVE="recovery")
    assert recovery.returncode != 0
    assert "recovery: not active" in _combined(recovery)
    assertions = health_env.assertions.read_text(encoding="utf-8")
    assert "is-active --quiet copyparty" not in assertions
    unaffected = health_env.run(STUB_INACTIVE="copyparty")
    assert unaffected.returncode == 0, _combined(unaffected)
