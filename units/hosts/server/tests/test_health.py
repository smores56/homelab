"""Greenboot health checks, raw-data probe, boot snippet and image triggers."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

SHARED_CHECK = "units/platform/state/greenboot/required.d/10-health.sh"
ASSERTIONS = "units/platform/state/greenboot/assertions.d/server/10-health.sh"
WANTED = "units/platform/state/greenboot/check/wanted.d/10-data.sh"
PROBE = "units/boot-helper/src/homelab/boot_helper/data_health.py"
DROP_IN = "units/hosts/server/state/systemd/greenboot-healthcheck.service.d/10-timeout.conf"
REQUIRED_LIST = "units/hosts/server/state/rootfs/usr/share/homelab/greenboot-units.txt"
DEPLOY_LIST = "units/hosts/server/state/rootfs/usr/share/homelab/deploy-units.txt"


def _text(repo_root: Path, relative: str) -> str:
    return (repo_root / relative).read_text(encoding="utf-8")


def _write_exe(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    path.chmod(0o755)
    return path


def _stub_env(
    repo_root: Path, tmp_path: Path, overrides: dict[str, str] | None = None
) -> dict[str, str]:
    bin_dir = tmp_path / "bin"
    root = tmp_path / "root"
    root.mkdir(parents=True, exist_ok=True)
    units = root / "units.txt"
    if not units.exists():
        units.write_text("# a comment\n\nfirewalld.service\ntailscaled.service\n", encoding="utf-8")
    _write_exe(
        bin_dir / "zpool",
        "#!/usr/bin/env bash\n"
        "[[ ${STUB_POOL_FAIL:-0} == 1 ]] && exit 1\n"
        'printf "%s\\n" "${STUB_POOL:-ONLINE}"\n',
    )
    _write_exe(
        bin_dir / "systemctl",
        "#!/usr/bin/env bash\n"
        "for argument; do last=$argument; done\n"
        '[[ " ${STUB_INACTIVE:-} " == *" $last "* ]] && exit 3\n'
        "exit 0\n",
    )
    _write_exe(
        bin_dir / "cryptsetup",
        "#!/usr/bin/env bash\n[[ ${STUB_LUKS_DOWN:-0} == 1 ]] && exit 1\nexit 0\n",
    )
    env = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}",
        "GREENBOOT_UNITS_FILE": str(units),
        "GREENBOOT_SERVER_BUDGET": "0",
        "GREENBOOT_ASSERTIONS_DIR": str(
            repo_root / "units/platform/state/greenboot/assertions.d/server"
        ),
    }
    if overrides:
        env.update(overrides)
    return env


def test_serving_host_passes_required_and_wanted_checks(repo_root: Path, tmp_path: Path) -> None:
    env = _stub_env(repo_root, tmp_path)
    required = subprocess.run(
        [str(repo_root / SHARED_CHECK)],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert required.returncode == 0, required.stderr
    wanted = subprocess.run(
        [str(repo_root / WANTED)],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert wanted.returncode == 0, wanted.stderr
    assert os.access(repo_root / SHARED_CHECK, os.X_OK)
    assert os.access(repo_root / WANTED, os.X_OK)


def test_degraded_pool_is_not_a_required_failure_but_fails_wanted(
    repo_root: Path, tmp_path: Path
) -> None:
    env = _stub_env(repo_root, tmp_path)
    required = subprocess.run(
        [str(repo_root / SHARED_CHECK)],
        env={**env, "STUB_POOL": "DEGRADED"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert required.returncode == 0, required.stderr
    wanted = subprocess.run(
        [str(repo_root / WANTED)],
        env={**env, "STUB_POOL": "DEGRADED"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert wanted.returncode != 0
    assert "zpool tank is DEGRADED" in wanted.stderr


def test_inactive_unit_and_luks_fail_their_checks(repo_root: Path, tmp_path: Path) -> None:
    env = _stub_env(repo_root, tmp_path)
    required = subprocess.run(
        [str(repo_root / SHARED_CHECK)],
        env={**env, "STUB_INACTIVE": "tailscaled.service"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert required.returncode != 0
    assert "tailscaled.service: not active" in required.stderr
    assert "firewalld.service: not active" not in required.stderr

    wanted = subprocess.run(
        [str(repo_root / WANTED)],
        env={**env, "STUB_INACTIVE": "sops-decrypt.service"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert wanted.returncode != 0
    assert "sops-decrypt.service is not active" in wanted.stderr

    wanted_luks = subprocess.run(
        [str(repo_root / WANTED)],
        env={**env, "STUB_LUKS_DOWN": "1"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert wanted_luks.returncode != 0
    assert "LUKS mapper data is not active" in wanted_luks.stderr


def test_missing_serving_list_and_assertions_fail_closed(repo_root: Path, tmp_path: Path) -> None:
    env = _stub_env(repo_root, tmp_path)
    (Path(env["GREENBOOT_UNITS_FILE"])).unlink()
    missing = subprocess.run(
        [str(repo_root / SHARED_CHECK)],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert missing.returncode != 0
    assert "missing or unreadable" in missing.stderr

    no_assertions = subprocess.run(
        [str(repo_root / SHARED_CHECK)],
        env={**env, "GREENBOOT_ASSERTIONS_DIR": str(tmp_path / "none")},
        capture_output=True,
        text=True,
        check=False,
    )
    assert no_assertions.returncode != 0
    assert "expected exactly one" in no_assertions.stderr


def test_boot_mount_and_storage_units_do_not_isolate_tmp_or_mounts(repo_root: Path) -> None:
    # PrivateTmp= includes a private mount namespace and an implicit
    # After=systemd-tmpfiles-setup.service. The storage chain runs before
    # local-fs.target (cycling zfs-mount.service), and boot-rw must remount the
    # host's /boot rather than a private copy.
    for relative in (
        "units/hosts/server/state/systemd/data-init.service",
        "units/hosts/server/state/systemd/zpool.service",
        "units/hosts/server/state/systemd/zfs-ready@.service",
        "units/platform/state/systemd/boot-rw.service",
        "units/hosts/edge/state/systemd/boot-counter-arm.service",
    ):
        directives = [
            line.strip()
            for line in _text(repo_root, relative).splitlines()
            if not line.lstrip().startswith("#")
        ]
        assert not any(line.startswith("PrivateTmp=") for line in directives), relative


def test_budget_stays_inside_timeout_and_lists_match(repo_root: Path) -> None:
    budget_match = re.search(r"GREENBOOT_SERVER_BUDGET:-([0-9]+)", _text(repo_root, ASSERTIONS))
    timeout_match = re.search(r"TimeoutStartSec=([0-9]+)", _text(repo_root, DROP_IN))
    assert budget_match and timeout_match
    assert int(budget_match.group(1)) < int(timeout_match.group(1))
    required = [
        line.strip()
        for line in _text(repo_root, REQUIRED_LIST).splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    deploy = {
        line.strip()
        for line in _text(repo_root, DEPLOY_LIST).splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    }
    assert set(required) <= deploy
    for unit in (
        "sops-decrypt.service",
        "data-init.service",
        "zpool.service",
        "zfs-ready@state.service",
        "quadlet-secrets.service",
        "user-password.service",
    ):
        assert unit not in required
    for relative in (REQUIRED_LIST, DEPLOY_LIST, WANTED, PROBE):
        assert "zfs-ready@state-apps" not in _text(repo_root, relative), relative


def test_image_wires_greenboot_data_check_and_rollback_trigger(repo_root: Path) -> None:
    containerfile = _text(repo_root, "units/hosts/server/image/Containerfile")
    assert "greenboot-set-rollback-trigger.service" in containerfile
    assert (
        "test -e /etc/systemd/system/ostree-finalize-staged.service.requires/greenboot-set-rollback-trigger.service"
        in containerfile
    )
    assert "chmod 0755 /etc/greenboot/check/required.d/10-health.sh" in containerfile
    assert "/etc/greenboot/check/wanted.d/10-data.sh" in containerfile
    assert "data-health.timer" in containerfile
    checks = _text(repo_root, "units/platform/state/notify/checks.tsv")
    assert any(line.startswith("smortress-data\t") for line in checks.splitlines())


def test_boot_counter_unit_names_the_packaged_snippet(repo_root: Path) -> None:
    unit = _text(repo_root, "units/platform/state/systemd/boot-counter.service")
    assert (
        "Environment=BOOT_COUNTER_SNIPPET=/usr/share/homelab/boot-counter.cfg" in unit.splitlines()
    )
    containerfile = _text(repo_root, "units/hosts/server/image/Containerfile")
    assert "BOOT_COUNTER_SNIPPET=/usr/share/homelab/boot-counter.cfg" in containerfile


def test_boot_grub_snippet_and_watchdog(repo_root: Path) -> None:
    containerfile = _text(repo_root, "units/hosts/server/image/Containerfile")
    assert (
        "install -m 0644 /usr/lib/bootupd/grub2-static/configs.d/08_greenboot.cfg /usr/share/homelab/boot-counter.cfg"
        in containerfile
    )
    assert "rm -f /usr/lib/bootupd/grub2-static/configs.d/08_greenboot.cfg" in containerfile
    assert not (
        repo_root / "units/hosts/server/state/rootfs/usr/lib/bootupd/grub2-static/configs.d"
    ).exists()
    assert not (repo_root / "units/hosts/server/state/rootfs/etc/sysctl.d").exists()
    assert not (
        repo_root / "units/hosts/server/state/rootfs/etc/systemd/system.conf.d/10-watchdog.conf"
    ).exists()


def test_data_health_probe_pages_failure_and_success(
    repo_root: Path, tmp_path: Path, tooling_env: dict[str, str]
) -> None:
    env = _stub_env(repo_root, tmp_path)
    ping = _write_exe(
        tmp_path / "ping",
        "#!/usr/bin/env bash\n"
        f'cat >"{tmp_path}/url.txt"\n'
        f'printf "ping %s\\n" "$*" >>"{tmp_path}/ping.log"\n'
        "exit 0\n",
    )
    notifications = tmp_path / "notifications.yaml"
    notifications.write_text("smortress-data: http://example.invalid/data\n", encoding="utf-8")
    base_env = {
        **tooling_env,
        **env,
        "DEPLOY_PING_SECRET": str(notifications),
        "DEPLOY_CURL_BIN": str(ping),
        "PYTHONPATH": tooling_env["PYTHONPATH"],
    }
    failed = subprocess.run(
        [
            sys.executable,
            "-m",
            "homelab.tooling.cli",
            "data-health",
        ],
        env={**base_env, "STUB_POOL": "DEGRADED"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert failed.returncode != 0
    assert "http://example.invalid/data/fail" in (tmp_path / "url.txt").read_text(encoding="utf-8")
    ok = subprocess.run(
        [sys.executable, "-m", "homelab.tooling.cli", "data-health"],
        env=base_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert ok.returncode == 0, ok.stderr
    assert "http://example.invalid/data" in (tmp_path / "url.txt").read_text(encoding="utf-8")
