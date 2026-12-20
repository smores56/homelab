"""Backup profiles, storage layout, snapshots, Immich dumps and tmpfiles cleanup."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
import tomllib
from pathlib import Path
from typing import Any

import pytest


def _write_exe(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    path.chmod(0o755)
    return path


def _command_output_line(output: str, prefix: str, profile: str) -> str:
    for line in output.splitlines():
        if prefix in line:
            return line
    raise AssertionError(f"{profile}: missing {prefix} in {output}")


MATERIA = "units/materia/state/components"
TARGETS = ("ssd", "hdd", "r2")
REPOSITORIES = {
    "ssd": "/var/lib/restic/ssd/restic",
    "hdd": "/var/lib/restic/hdd/restic",
    "r2": "s3:https://385f7d47e2e8438fbda5d6f76d760434.r2.cloudflarestorage.com/homelab-restic/smortress",
}
EXPECTED_PROFILES = {
    "agent": {
        "feeds": ["/raw/email", "/raw/calendar", "/state/agent/feeds"],
        "agent-media": ["/state/agent/media"],
        "agent-local": ["/state/agent/local"],
    },
    "beszel": {"beszel": ["/state/beszel"]},
    "host-jobs": {
        "wallpapers": ["/raw/wallpapers"],
        "github": ["/raw/github"],
        "home": ["/state/home"],
    },
    "immich": {"photos": ["/raw/photos", "/state/immich"]},
    "navidrome": {"music": ["/raw/music", "/state/navidrome"]},
    "opdshelf": {"books": ["/raw/books", "/state/opdshelf"]},
    "syncthing": {"files": ["/raw/files", "/state/syncthing"]},
}
LEGACY_RESTIC = (
    "units/server/state/scripts/restic-backup.sh",
    "units/server/state/scripts/restic-plane-common.sh",
    "units/server/state/scripts/restic-verify.sh",
    "units/server/state/scripts/restic-init.sh",
    "units/server/state/scripts/restic-restore-drill.sh",
    "units/server/state/scripts/restic-feeds-drill.sh",
    "units/server/state/scripts/run-lifecycle.sh",
    "units/server/state/systemd/restic-backup@.service",
    "units/server/state/systemd/restic-verify.service",
    "units/server/state/systemd/restic-verify.timer",
    "units/server/state/systemd/restic-init.service",
)


def _array(layout, name: str) -> list[str]:
    return [line for line in layout("array", name).splitlines() if line]


def _keys(layout, name: str) -> list[str]:
    output = layout("keys", name)
    return [line for line in output.splitlines() if line]


def test_backup_plane_layout_queries(layout, tooling_cli) -> None:
    assert layout("lifecycle_plan") == (
        "tank/raw /var/srv raw\ntank/state /var/lib/state state\ntank/cache /var/lib/cache cache"
    )
    assert _keys(layout, "lifecycle_parent") == []
    for key in _array(layout, "dataset_order"):
        target = layout("dataset_target_for", key)
        cls = layout("path_class_for", target)
        if key.startswith("raw/"):
            assert cls == "raw" and target.startswith("/var/srv/")
        elif key == "state" or key.startswith("state/"):
            assert cls == "state" and (
                target == "/var/lib/state" or target.startswith("/var/lib/state/")
            )
        else:
            pytest.fail(f"unexpected dataset key {key}")
    assert layout("dataset_target_for", "state/navidrome") == "/var/lib/state/navidrome"
    assert layout("dataset_target_for", "raw/photos") == "/var/srv/photos"
    assert layout("dataset_target_for", "raw/github") == "/var/srv/github"
    assert layout("project_quota_for", "/var/lib/cache/immich/media") == "100G"
    assert sorted(_keys(layout, "dataset_target_path")) == sorted(_array(layout, "dataset_order"))
    assert layout("array", "backup_roots") == "/var/srv\n/var/lib/state"
    assert layout("array", "cache_roots") == "/var/lib/cache"
    assert (
        tooling_cli("storage-layout", "path_backed_up", "/var/lib/cache/immich/media").returncode
        != 0
    )
    assert tooling_cli("storage-layout", "path_backed_up", "/var/srv/photos").returncode == 0
    assert (
        tooling_cli("storage-layout", "path_backed_up", "/var/lib/state/opdshelf").returncode == 0
    )


def test_backup_plane_layout_services_and_paths(layout, tooling_cli) -> None:
    services = _array(layout, "services")
    units = _array(layout, "units")
    assert sorted(services) == sorted(units)
    assert len(services) == len(set(services))
    assert all("/" not in service and " " not in service for service in services)
    for service in services:
        paths = layout("service_paths_for", service)
        assert paths.strip()
        for path in paths.splitlines():
            assert (
                path == "/raw"
                or path.startswith("/raw/")
                or path == "/state"
                or path.startswith("/state/")
            )
            live = layout("snapshot_path_live", path)
            assert live.startswith(("/var/srv", "/var/lib/state"))
            assert layout("path_class_for", live) != "cache"
    assert layout("array", "lifecycle_snapshot_roots") == "/raw:/var/srv\n/state:/var/lib/state"
    assert (
        layout("snapshot_path_live", "/state/immich/postgres") == "/var/lib/state/immich/postgres"
    )
    assert layout("snapshot_path_live", "/raw/photos") == "/var/srv/photos"
    assert tooling_cli("storage-layout", "snapshot_path_live", "/cache").returncode != 0
    assert layout("service_cadence_for", "music") == "daily"
    assert layout("service_cadence_for", "github") == "daily"
    assert layout("service_cadence_for", "photos") == "hourly"
    assert layout("service_hook_for", "photos") == "/var/lib/materia/scripts/immich-dump.sh"
    assert layout("service_hook_for", "files") == ""
    legacy = (
        "/var/lib/apps",
        "/var/lib/immich/postgres",
        "/var/lib/immich/dumps",
        "/var/lib/syncthing/config",
        "/var/lib/opdshelf",
        "/var/lib/navidrome",
        "/var/lib/agent/local",
        "/var/lib/agent/general",
        "/var/lib/agent/feeds",
        "/var/lib/agent/media",
    )
    for service in services:
        for path in layout("service_paths_for", service).splitlines():
            live = layout("snapshot_path_live", path)
            for old in legacy:
                assert live != old and not live.startswith(old + "/")


def test_all_profiles_are_v2_mixins_for_exact_restore_units(repo_root: Path) -> None:
    root = repo_root / MATERIA
    files = sorted(root.glob("*/profiles.toml"))
    assert [path.parent.name for path in files] == sorted(EXPECTED_PROFILES)

    def has_copy(value: object) -> bool:
        if isinstance(value, dict):
            return "copy" in value or any(has_copy(item) for item in value.values())
        if isinstance(value, list):
            return any(has_copy(item) for item in value)
        return False

    mixins_by_component: dict[str, Any] = {}
    total = 0
    for path in files:
        component = path.parent.name
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        assert data.get("version") == "2"
        assert set(data) == {"version", "mixins", "profiles"}
        assert not has_copy(data)
        mixins = data["mixins"]
        assert set(mixins) == set(TARGETS)
        for target in TARGETS:
            assert mixins[target]["repository"] == REPOSITORIES[target]
            assert mixins[target]["password-file"] == "/run/homelab/secrets/restic-password.yaml"
            assert mixins[target]["initialize"] is True
            assert ("env-file" in mixins[target]) == (target == "r2")
        mixins_by_component[component] = mixins
        profiles = data["profiles"]
        want: set[str] = set()
        for service, sources in EXPECTED_PROFILES[component].items():
            for target in TARGETS:
                profile = f"{service}-{target}"
                want.add(profile)
                assert profiles[profile] == {
                    "use": [{"name": target, "UNIT": service}],
                    "backup": {"source": sources},
                }
                total += 1
        assert set(profiles) == want
    assert total == 33
    first = next(iter(mixins_by_component.values()))
    assert all(mixins == first for mixins in mixins_by_component.values())
    for path in files:
        text = path.read_text(encoding="utf-8")
        assert 'read-data-subset = "1/30"' in text
        assert "check-after = true" in text
        assert "prune = true" in text
        assert ".copy]" not in text


def test_backup_services_bracket_recovery_points(repo_root: Path, tooling_cli, layout) -> None:
    version = next(
        line.split("=", 1)[1]
        for line in (repo_root / "units/platform/state/pins.env")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.startswith("RESTICPROFILE_VERSION=")
    )
    assert re.fullmatch(r"\d+\.\d+\.\d+", version)
    image_ref = tooling_cli(
        "quadlet-images", "app-image-ref", "resticprofile", check=True
    ).stdout.strip()
    assert image_ref == f"docker.io/creativeprojects/resticprofile:{version}"
    services = sorted((repo_root / MATERIA).glob("*/*-backup-*.service"))
    assert len(services) == 33
    for path in services:
        text = path.read_text(encoding="utf-8")
        assert image_ref in text
        assert "CacheDirectory=restic" in text
        assert "--privileged" not in text
        assert "--security-opt no-new-privileges" in text
        assert "--cap-drop=all" in text
        assert "Requires=" in text and "sops-decrypt.service" in text
        assert "ExecStartPre=/usr/sbin/zfs snapshot" in text
        assert "ExecStopPost=-/usr/sbin/zfs destroy" in text
        assert "OnFailure=deploy-page@%n.service" in text
        assert "docker.io/creativeprojects/resticprofile:latest" not in text
    for relative in LEGACY_RESTIC:
        assert not (repo_root / relative).exists(), relative
    layout_services = _array(layout, "services")
    assert len(layout_services) == 11
    for path in (repo_root / MATERIA).glob("*/*-backup-*.service"):
        completed = tooling_cli(
            "storage-layout",
            "unit_write_findings",
            path.relative_to(repo_root).as_posix(),
        )
        assert completed.returncode == 0
        assert completed.stdout.strip() == ""


@pytest.mark.skipif(shutil.which("resticprofile") is None, reason="resticprofile is not installed")
def test_resticprofile_show_composes_each_profile(repo_root: Path, layout, tooling_cli) -> None:
    root = repo_root / MATERIA
    version = next(
        line.split("=", 1)[1]
        for line in (repo_root / "units/platform/state/pins.env")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.startswith("RESTICPROFILE_VERSION=")
    )
    image = f"docker.io/creativeprojects/resticprofile:{version}"
    assert (
        image
        == tooling_cli(
            "quadlet-images", "app-image-ref", "resticprofile", check=True
        ).stdout.strip()
    )
    files = sorted(root.glob("*/profiles.toml"))
    profile_owner: dict[str, Path] = {}
    for path in files:
        completed = subprocess.run(
            ["resticprofile", "--config", str(path), "profiles"],
            capture_output=True,
            text=True,
            check=False,
        )
        assert completed.returncode == 0, completed.stderr
        for match in re.finditer(r"^  ([a-z0-9-]+):", completed.stdout, re.MULTILINE):
            profile_owner[match.group(1)] = path
    expected = {
        f"{service}-{target}" for service in _array(layout, "services") for target in TARGETS
    }
    assert set(profile_owner) == expected
    for service in _array(layout, "services"):
        paths = layout("service_paths_for", service).splitlines()
        for target in TARGETS:
            profile = f"{service}-{target}"
            completed = subprocess.run(
                [
                    "resticprofile",
                    "--config",
                    str(profile_owner[profile]),
                    "--name",
                    profile,
                    "show",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            assert completed.returncode == 0, completed.stderr
            output = completed.stdout
            assert f"profile {profile}:" in output
            assert REPOSITORIES[target] in output
            assert "/run/homelab/secrets/restic-password.yaml" in output
            assert "cache-dir" in output and "/var/cache/restic" in output
            assert re.search(r"^\s+initialize:\s+true$", output, re.MULTILINE)
            assert "host:" in output and "smortress" in output
            assert re.search(r"^\s+one-file-system:\s+true$", output, re.MULTILINE)
            assert re.search(r"^\s+check-after:\s+true$", output, re.MULTILINE)
            assert re.search(r"^\s+after-backup:\s+true$", output, re.MULTILINE)
            assert re.search(r"^\s+prune:\s+true$", output, re.MULTILINE)
            for keep in ("keep-daily", "keep-weekly", "keep-monthly"):
                assert keep in output
            assert "unit:" in output and "verified" in output and "host:smortress" in output
            assert "read-data-subset" in output and "1/30" in output
            assert "check-after" in output and "true" in output
            assert re.search(r"^\s+read-data-subset:\s+1/30$", output, re.MULTILINE)
            for path in paths:
                assert path in output
            if target == "r2":
                assert "env-file:" in output
                assert "/run/homelab/secrets/r2-credentials.yaml" in output
            else:
                assert "env-file:" not in output


def _state_snapshot_bin(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    zfs = _write_exe(
        bin_dir / "zfs",
        """#!/usr/bin/env bash
set -u
out="zfs"; for arg in "$@"; do out="$out $arg"; done
printf '%s\\n' "$out" >>"$ZFS_LOG"
printf '%s\\n' "$out" >>"$CALL_LOG"
case $1 in
  list)
    [[ ${2:-} == -H && ${3:-} == -o ]] || exit 64
    if [[ ${4:-} == name && ${5:-} == -t ]]; then
      cat "$ZFS_STATE"; exit 0
    fi
    [[ ${4:-} == name && -n ${5:-} ]] || exit 64
    [[ ${STATE_EXISTS:-1} == 1 ]] || exit 1
    printf '%s\\n' "$5" ;;
  snapshot)
    [[ ${2:-} == -r ]] || exit 64
    [[ ${ZFS_FAIL_SNAPSHOT:-0} == 0 ]] || exit 1
    printf '%s\\n' "${3}" >>"$ZFS_STATE"
    for child in $ZFS_CHILDREN; do
      printf '%s\\n' "tank/state/$child@${3#*@}" >>"$ZFS_STATE"
    done ;;
  hold|release)
    [[ -n ${3:-} ]] || exit 64 ;;
  destroy)
    [[ -n ${2:-} ]] || exit 64
    grep -vxF -- "$2" "$ZFS_STATE" >"$ZFS_STATE.tmp" || true
    mv "$ZFS_STATE.tmp" "$ZFS_STATE" ;;
  *) exit 64 ;;
esac
""",
    )
    _write_exe(
        bin_dir / "podman",
        """#!/usr/bin/env bash
set -u
out="podman"; for arg in "$@"; do out="$out $arg"; done
printf '%s\\n' "$out" >>"$PODMAN_LOG"
printf '%s\\n' "$out" >>"$CALL_LOG"
case $1 in
  ps) cat "$PODMAN_PS" ;;
  image) printf 'sha256:%s\\n' "$(printf 'b%.0s' {1..64})" ;;
  auto-update) exit "${PODMAN_UPDATE_RC:-0}" ;;
  *) exit 64 ;;
esac
""",
    )
    del zfs
    return bin_dir, {}


def _run_state_snapshot(
    repo_root: Path,
    tmp_path: Path,
    bin_dir: Path,
    extra_env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    state_file = tmp_path / "snapshots"
    state_file.touch()
    record = tmp_path / "records"
    call_log = tmp_path / "calls.log"
    ps = tmp_path / "ps"
    ps.write_text("immich-server ghcr.io/smores56/homelab/immich-server:latest\n", encoding="utf-8")
    for file in (call_log, tmp_path / "zfs.log", tmp_path / "podman.log"):
        file.write_text("", encoding="utf-8")
    env = dict(os.environ)
    env.update(
        {
            "PATH": f"{bin_dir}{os.pathsep}{env.get('PATH', '')}",
            "ZFS_LOG": str(tmp_path / "zfs.log"),
            "PODMAN_LOG": str(tmp_path / "podman.log"),
            "CALL_LOG": str(call_log),
            "ZFS_STATE": str(state_file),
            "ZFS_CHILDREN": "immich-postgres navidrome",
            "PODMAN_PS": str(ps),
            "PODMAN_UPDATE_RC": "0",
            "APP_UPDATE_RECORD_DIR": str(record),
            "SNAPSHOT_DATE": "20261204",
        }
    )
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [
            "bash",
            str(repo_root / MATERIA / "host-jobs/state-snapshot.sh"),
        ],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_state_snapshot_covers_state_holds_and_records(repo_root: Path, tmp_path: Path) -> None:
    bin_dir, _ = _state_snapshot_bin(tmp_path)
    completed = _run_state_snapshot(repo_root, tmp_path, bin_dir)
    assert completed.returncode == 0, completed.stderr
    zfs_log = (tmp_path / "zfs.log").read_text(encoding="utf-8").splitlines()
    snapshot_lines = [line for line in zfs_log if line.startswith("zfs snapshot")]
    assert snapshot_lines == ["zfs snapshot -r tank/state@preupdate-20261204"]
    assert all("raw/" not in line for line in zfs_log)
    state = (tmp_path / "snapshots").read_text(encoding="utf-8").splitlines()
    assert "tank/state@preupdate-20261204" in state
    assert "tank/state/immich-postgres@preupdate-20261204" in state
    assert "tank/state/navidrome@preupdate-20261204" in state
    assert sum(1 for line in zfs_log if line.startswith("zfs hold autoupdate ")) == 3
    record = (tmp_path / "records/20261204.tsv").read_text(encoding="utf-8")
    assert record.startswith("# name\timage\tdigest\n")
    assert "immich-server\tghcr.io/smores56/homelab/immich-server:latest\tsha256:" in record
    call_log = (tmp_path / "calls.log").read_text(encoding="utf-8").splitlines()
    assert call_log.index("zfs snapshot -r tank/state@preupdate-20261204") < call_log.index(
        "podman auto-update"
    )


def test_state_snapshot_refuses_non_dataset_and_failure_keeps_snapshot(
    repo_root: Path, tmp_path: Path
) -> None:
    bin_dir, _ = _state_snapshot_bin(tmp_path / "bad")
    refused = _run_state_snapshot(repo_root, tmp_path / "bad", bin_dir, {"STATE_EXISTS": "0"})
    assert refused.returncode == 1
    assert "tank/state is not a dataset" in refused.stderr
    assert "zfs snapshot" not in (tmp_path / "bad/zfs.log").read_text(encoding="utf-8")

    failed_dir = tmp_path / "failed"
    failed_dir.mkdir()
    bin2, _ = _state_snapshot_bin(failed_dir)
    failed = _run_state_snapshot(repo_root, failed_dir, bin2, {"PODMAN_UPDATE_RC": "1"})
    assert failed.returncode != 0
    state = (failed_dir / "snapshots").read_text(encoding="utf-8")
    assert "tank/state@preupdate-20261204" in state


def test_state_snapshot_retention_and_same_night_reuse(repo_root: Path, tmp_path: Path) -> None:
    bin_dir, _ = _state_snapshot_bin(tmp_path)
    snapshots = tmp_path / "snapshots"
    lines = []
    for stamp in ("20261201", "20261202", "20261203"):
        lines.append(f"tank/state@preupdate-{stamp}")
        lines.append(f"tank/state/immich-postgres@preupdate-{stamp}")
    snapshots.write_text("\n".join(lines) + "\n", encoding="utf-8")
    completed = _run_state_snapshot(repo_root, tmp_path, bin_dir)
    assert completed.returncode == 0, completed.stderr
    remaining = snapshots.read_text(encoding="utf-8").splitlines()
    assert not any("20261201" in line for line in remaining)
    assert any("20261202" in line for line in remaining)
    assert any("20261204" in line for line in remaining)
    calls = (tmp_path / "calls.log").read_text(encoding="utf-8").splitlines()
    release_index = next(i for i, line in enumerate(calls) if line.startswith("zfs release"))
    destroy_index = next(i for i, line in enumerate(calls) if line.startswith("zfs destroy"))
    assert release_index < destroy_index

    reuse_dir = tmp_path / "reuse"
    reuse_dir.mkdir()
    bin2, _ = _state_snapshot_bin(reuse_dir)
    snapshots2 = reuse_dir / "snapshots"
    snapshots2.write_text("tank/state@preupdate-20261204\n", encoding="utf-8")
    reused = _run_state_snapshot(
        repo_root,
        reuse_dir,
        bin2,
        {"SNAPSHOT_DATE": "20261204"},
    )
    assert reused.returncode == 0, reused.stderr
    assert "already the restore point" in reused.stderr
    assert "zfs snapshot" not in (reuse_dir / "zfs.log").read_text(encoding="utf-8")


def test_state_snapshot_unit_timer_and_manifest(repo_root: Path) -> None:
    service = (repo_root / MATERIA / "host-jobs/state-snapshot.service").read_text(encoding="utf-8")
    assert "ExecStart=/var/lib/materia/scripts/state-snapshot.sh" in service
    assert "Requires=zpool.service" in service
    assert "OnFailure=deploy-page@%n.service" in service
    assert "UMask=0077" in service
    timer = (repo_root / MATERIA / "host-jobs/state-snapshot.timer").read_text(encoding="utf-8")
    assert "OnCalendar=*-*-* 02:30:00" in timer
    assert "Persistent=false" in timer
    assert "Unit=state-snapshot.service" in timer
    manifest = (repo_root / MATERIA / "host-jobs/MANIFEST.toml").read_text(encoding="utf-8")
    assert 'Service = "state-snapshot.service"' in manifest
    assert 'Service = "state-snapshot.timer"' in manifest


def _unshare_available() -> bool:
    probe = subprocess.run(
        ["unshare", "-rm", "sh", "-c", "mount -t tmpfs tmpfs /var/lib"],
        capture_output=True,
        check=False,
    )
    return probe.returncode == 0


needs_unshare = pytest.mark.skipif(
    shutil.which("unshare") is None or not _unshare_available(),
    reason="this host has no unprivileged user and mount namespaces",
)


@pytest.fixture
def immich_dump_fixture(repo_root: Path, tmp_path: Path) -> dict[str, Any]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    dumps = tmp_path / "dumps"
    dumps.mkdir()
    podman_log = tmp_path / "podman.log"
    timeout_log = tmp_path / "timeout.log"
    stream = tmp_path / "stream"
    podman_log.touch()
    timeout_log.touch()
    stream.write_text("PGDMP fake custom-format archive payload\n", encoding="utf-8")
    _write_exe(
        bin_dir / "podman",
        "#!/bin/sh\n"
        '{ printf "argv"; printf "\\t%s" "$@"; printf "\\n"; } >>"$PODMAN_LOG"\n'
        "case $1 in\n"
        '  container) [ "${2:-}" = exists ] || exit 64; exit "${PODMAN_EXISTS_RC:-0}" ;;\n'
        '  exec) sleep "${PG_DUMP_SLEEP:-0}"; cat "$PG_DUMP_STREAM" || exit 66; exit "${PODMAN_EXEC_RC:-0}" ;;\n'
        "esac\n"
        "exit 64\n",
    )
    _write_exe(
        bin_dir / "timeout",
        "#!/bin/sh\n"
        '{ printf "argv"; printf "\\t%s" "$@"; printf "\\n"; } >>"$TIMEOUT_LOG"\n'
        "shift\n"
        'exec "$@"\n',
    )
    return {
        "bin": bin_dir,
        "dumps": dumps,
        "podman_log": podman_log,
        "timeout_log": timeout_log,
        "stream": stream,
        "work": tmp_path,
    }


def _immich_dump_command(
    repo_root: Path,
    fixture: dict[str, Any],
    *,
    state_mounted: bool = True,
    pgdir: bool = True,
    dumpsdir: bool = True,
    bind: bool = True,
    extra_env: dict[str, str] | None = None,
    umask: str = "0077",
) -> list[str]:
    script = repo_root / MATERIA / "immich/immich-dump.sh"
    env_args = [
        f"PATH={fixture['bin']}{os.pathsep}{os.environ.get('PATH', '')}",
        f"PODMAN_LOG={fixture['podman_log']}",
        f"TIMEOUT_LOG={fixture['timeout_log']}",
        f"PG_DUMP_STREAM={fixture['stream']}",
        f"PODMAN_EXISTS_RC={os.environ.get('PODMAN_EXISTS_RC', '0')}",
        f"PODMAN_EXEC_RC={os.environ.get('PODMAN_EXEC_RC', '0')}",
        f"PG_DUMP_SLEEP={os.environ.get('PG_DUMP_SLEEP', '0')}",
        f"STATE_MOUNTED={1 if state_mounted else 0}",
        f"PGDIR={1 if pgdir else 0}",
        f"DUMPSDIR={1 if dumpsdir else 0}",
        f"BIND={1 if bind else 0}",
        f"DUMP_SRC={fixture['dumps']}",
        f"SCRIPT={script}",
    ]
    if extra_env:
        env_args.extend(f"{key}={value}" for key, value in extra_env.items())
    shell = (
        "mount -t tmpfs tmpfs /var/lib || exit 90; "
        "mkdir -p /var/lib/state || exit 91; "
        'if [ "$STATE_MOUNTED" = 1 ]; then mount -t tmpfs tmpfs /var/lib/state || exit 90; fi; '
        '[ "$DUMPSDIR" = 0 ] || mkdir -p /var/lib/state/immich/dumps || exit 91; '
        '[ "$PGDIR" = 0 ] || mkdir -p /var/lib/state/immich/postgres || exit 91; '
        'if [ "$BIND" = 1 ]; then mount --bind "$DUMP_SRC" /var/lib/state/immich/dumps || exit 92; fi; '
        f'umask {umask}; exec bash "$SCRIPT"'
    )
    return ["unshare", "-rm", "env", *env_args, "sh", "-c", shell]


def _run_immich_dump(
    repo_root: Path,
    fixture: dict[str, Any],
    **kwargs: Any,
) -> subprocess.CompletedProcess[str]:
    command = _immich_dump_command(repo_root, fixture, **kwargs)  # type: ignore[arg-type]
    return subprocess.run(
        command,
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )


@needs_unshare
def test_immich_dump_success_argv_deadline_and_file(
    repo_root: Path, immich_dump_fixture: dict[str, Any]
) -> None:
    completed = _run_immich_dump(repo_root, immich_dump_fixture, umask="0022")
    assert completed.returncode == 0, completed.stderr
    podman_log = immich_dump_fixture["podman_log"].read_text(encoding="utf-8").splitlines()
    assert podman_log == [
        "argv\tcontainer\texists\timmich-postgres",
        "argv\texec\timmich-postgres\tpg_dump\t-Fc\t--no-owner\t-U\timmich\timmich",
    ]
    timeout_log = immich_dump_fixture["timeout_log"].read_text(encoding="utf-8").splitlines()
    assert timeout_log == [
        "argv\t1740\tpodman\texec\timmich-postgres\tpg_dump\t-Fc\t--no-owner\t-U\timmich\timmich"
    ]
    final = immich_dump_fixture["dumps"] / "immich.dump"
    assert final.read_text(encoding="utf-8") == immich_dump_fixture["stream"].read_text(
        encoding="utf-8"
    )
    assert (final.stat().st_mode & 0o777) == 0o600
    assert (immich_dump_fixture["dumps"].stat().st_mode & 0o777) == 0o700
    assert "PGDMP" not in completed.stdout
    assert "immich-dump: wrote /var/lib/state/immich/dumps/immich.dump" in completed.stdout
    assert sorted(path.name for path in immich_dump_fixture["dumps"].iterdir()) == [
        "immich.dump",
        "immich.dump.lock",
    ]


@needs_unshare
def test_immich_dump_refusals_and_failed_dump_preserve_old_file(
    repo_root: Path, immich_dump_fixture: dict[str, Any]
) -> None:
    unmounted = _run_immich_dump(repo_root, immich_dump_fixture, state_mounted=False)
    assert unmounted.returncode == 1
    assert "is not a mounted dataset" in unmounted.stderr
    assert immich_dump_fixture["podman_log"].read_text(encoding="utf-8") == ""

    missing = _run_immich_dump(repo_root, immich_dump_fixture, pgdir=False)
    assert missing.returncode == 1
    assert "immich postgres or dumps directory is missing" in missing.stderr
    assert immich_dump_fixture["podman_log"].read_text(encoding="utf-8") == ""

    os.environ["PODMAN_EXISTS_RC"] = "1"
    try:
        no_container = _run_immich_dump(repo_root, immich_dump_fixture)
    finally:
        os.environ.pop("PODMAN_EXISTS_RC", None)
    assert no_container.returncode == 1
    assert "container immich-postgres does not exist" in no_container.stderr
    assert immich_dump_fixture["podman_log"].read_text(encoding="utf-8").strip() == (
        "argv\tcontainer\texists\timmich-postgres"
    )

    dumps = immich_dump_fixture["dumps"]
    old = dumps / "immich.dump"
    old.write_text("yesterday\n", encoding="utf-8")
    old_time = time.time() - 86400
    os.utime(old, (old_time, old_time))
    os.environ["PODMAN_EXEC_RC"] = "1"
    try:
        failed = _run_immich_dump(repo_root, immich_dump_fixture)
    finally:
        os.environ.pop("PODMAN_EXEC_RC", None)
    assert failed.returncode == 1
    assert "pg_dump failed; /var/lib/state/immich/dumps/immich.dump is unchanged" in failed.stderr
    assert old.read_text(encoding="utf-8") == "yesterday\n"
    assert sorted(path.name for path in dumps.iterdir()) == [
        "immich.dump",
        "immich.dump.lock",
    ]

    immich_dump_fixture["stream"].write_text(
        "--\npg_dump: error: connection to server failed\n", encoding="utf-8"
    )
    invalid = _run_immich_dump(repo_root, immich_dump_fixture)
    assert invalid.returncode == 1
    assert "pg_dump output is not a custom-format archive" in invalid.stderr
    assert old.read_text(encoding="utf-8") == "yesterday\n"


def test_immich_dump_unit_and_manifest_bounds(repo_root: Path) -> None:
    script = (repo_root / MATERIA / "immich/immich-dump.sh").read_text(encoding="utf-8")
    unit = (repo_root / MATERIA / "immich/immich-dump.service").read_text(encoding="utf-8")
    assert "UMask=0077" in unit
    assert "ExecStart=/var/lib/materia/scripts/immich-dump.sh" in unit
    assert "TimeoutStartSec=" in unit
    deadline_match = re.search(r"timeout ([0-9]+)", script)
    outer_match = re.search(r"^TimeoutStartSec=([0-9]+)$", unit, re.MULTILINE)
    assert deadline_match and outer_match
    deadline = int(deadline_match.group(1))
    outer = int(outer_match.group(1))
    assert outer > deadline
    assert 'Scripts = ["immich-dump.sh"]' in (
        repo_root / MATERIA / "immich/MANIFEST.toml"
    ).read_text(encoding="utf-8")


def test_mbx_cache_tmpfiles_rule_and_cleanup_fixture(
    repo_root: Path, layout, tmp_path: Path
) -> None:
    tmpfiles = (repo_root / "units/server/state/rootfs/etc/tmpfiles.d/homelab.conf").read_text(
        encoding="utf-8"
    )
    rules = [
        line
        for line in tmpfiles.splitlines()
        if re.match(r"^d\s+/var/lib/cache/mbx-cache(\s|/|$)", line)
    ]
    assert len(rules) == 2
    parts = rules[0].split()
    assert parts[:6] == ["d", "/var/lib/cache/mbx-cache", "0750", "65532", "65532", "-"]
    blobs = rules[1].split()
    assert blobs[:6] == [
        "d",
        "/var/lib/cache/mbx-cache/blobs",
        "0750",
        "65532",
        "65532",
        "aA:30d",
    ]
    assert layout("path_owner_for", "/var/lib/cache/mbx-cache") == "65532:65532"
    assert layout("path_mode_for", "/var/lib/cache/mbx-cache") == "0750"
    assert layout("project_quota_for", "/var/lib/cache/mbx-cache") == "50G"
    assert layout("project_id_for", "/var/lib/cache/mbx-cache") == "7003"
    for path in tmpfiles.splitlines():
        assert not path.startswith("d /var/lib/restic/ssd/")
        assert not path.startswith("d /var/lib/step")

    # Simulate the committed aA:30d age selector against a synthetic tree.
    tmp = tmp_path
    blobs_root = tmp / "var/lib/cache/mbx-cache/blobs/blake3"
    (blobs_root / "aa/oldhash").mkdir(parents=True)
    (blobs_root / "bb/emptyold").mkdir(parents=True)
    (blobs_root / "cc/hasnew").mkdir(parents=True)
    (blobs_root / "dd/oldsymlink").mkdir(parents=True)
    outside = tmp / "outside"
    outside.mkdir()
    (outside / "target").write_text("precious\n", encoding="utf-8")
    old_file = blobs_root / "aa/oldhash/123"
    old_file.write_text("old atime, fresh mtime\n", encoding="utf-8")
    os.utime(old_file, (time.time() - 40 * 86400, time.time() - 3600))
    new_file = blobs_root / "cc/hasnew/456"
    new_file.write_text("fresh atime, old mtime\n", encoding="utf-8")
    os.utime(new_file, (time.time() - 3600, time.time() - 40 * 86400))
    link = blobs_root / "dd/oldsymlink/link"
    link.symlink_to(outside / "target")
    old_atime = time.time() - 40 * 86400
    os.utime(link, (old_atime, old_atime), follow_symlinks=False)
    for directory in (
        tmp / "var/lib/cache/mbx-cache",
        tmp / "var/lib/cache/mbx-cache/blobs",
        blobs_root,
        blobs_root / "aa",
        blobs_root / "aa/oldhash",
        blobs_root / "bb",
        blobs_root / "bb/emptyold",
        blobs_root / "cc",
        blobs_root / "cc/hasnew",
        blobs_root / "dd",
        blobs_root / "dd/oldsymlink",
    ):
        os.utime(directory, (old_atime, old_atime))
    entries = [
        old_file,
        new_file,
        link,
        blobs_root / "aa/oldhash",
        blobs_root / "aa",
        blobs_root / "bb/emptyold",
        blobs_root / "bb",
        blobs_root / "cc/hasnew",
        blobs_root / "cc",
        blobs_root / "dd/oldsymlink",
        blobs_root / "dd",
        blobs_root,
        tmp / "var/lib/cache/mbx-cache/blobs",
        tmp / "var/lib/cache/mbx-cache",
    ]
    pinned = {entry: entry.lstat().st_atime for entry in entries}
    cutoff = time.time() - 30 * 86400
    for entry in entries:
        if entry.is_dir() and not entry.is_symlink():
            continue
        if pinned[entry] < cutoff:
            entry.unlink()
    for entry in entries:
        if entry.is_symlink() or not entry.is_dir():
            continue
        if pinned[entry] < cutoff:
            try:
                entry.rmdir()
            except OSError:
                pass
    assert not old_file.exists()
    assert not (blobs_root / "aa/oldhash").exists()
    assert not (blobs_root / "bb/emptyold").exists()
    assert new_file.exists()
    assert (blobs_root / "cc/hasnew").is_dir()
    assert not link.is_symlink()
    assert not (blobs_root / "dd/oldsymlink").exists()
    assert (outside / "target").read_text(encoding="utf-8") == "precious\n"


@needs_unshare
def test_immich_dump_custom_binary_directory_and_container(
    repo_root: Path, immich_dump_fixture: dict[str, Any]
) -> None:
    elsewhere = immich_dump_fixture["work"] / "elsewhere"  # type: ignore[operator]
    bin_dir = immich_dump_fixture["bin"]
    completed = _run_immich_dump(
        repo_root,
        immich_dump_fixture,
        extra_env={
            "PODMAN_BIN": str(bin_dir / "podman"),  # type: ignore[operator]
            "IMMICH_DUMP_DIR": str(elsewhere),
            "IMMICH_PG_CONTAINER": "immich-pg-other",
        },
    )
    assert completed.returncode == 0, completed.stderr
    timeout_log = (
        immich_dump_fixture["timeout_log"]
        .read_text(  # type: ignore[union-attr]
            encoding="utf-8"
        )
        .splitlines()
    )
    assert timeout_log == [
        f"argv\t1740\t{bin_dir}/podman\texec\timmich-pg-other\tpg_dump\t-Fc\t--no-owner\t-U\timmich\timmich"
    ]
    assert (elsewhere / "immich.dump").stat().st_mode & 0o777 == 0o600
    assert "immich-dump: wrote " in completed.stdout


@needs_unshare
def test_immich_dump_plain_dumps_directory_and_success_summary(
    repo_root: Path, immich_dump_fixture: dict[str, Any]
) -> None:
    completed = _run_immich_dump(repo_root, immich_dump_fixture, bind=False, umask="0022")
    assert completed.returncode == 0, completed.stderr
    assert "immich-dump: wrote /var/lib/state/immich/dumps/immich.dump" in completed.stdout
    stream = immich_dump_fixture["stream"]
    size = stream.stat().st_size  # type: ignore[union-attr]
    assert f"({size} bytes)" in completed.stdout
    assert "PGDMP" not in completed.stdout


@needs_unshare
def test_immich_dump_refuses_missing_dumps_directory(
    repo_root: Path, immich_dump_fixture: dict[str, Any]
) -> None:
    completed = _run_immich_dump(repo_root, immich_dump_fixture, dumpsdir=False, bind=False)
    assert completed.returncode == 1
    assert "immich postgres or dumps directory is missing" in completed.stderr
    assert immich_dump_fixture["podman_log"].read_text(encoding="utf-8") == ""  # type: ignore[union-attr]


@needs_unshare
def test_immich_dump_concurrent_runs_dump_once_and_timeout_fails(
    repo_root: Path, immich_dump_fixture: dict[str, Any], tmp_path: Path
) -> None:
    import fcntl

    command = _immich_dump_command(repo_root, immich_dump_fixture, extra_env={"PG_DUMP_SLEEP": "2"})
    first = subprocess.Popen(
        command, cwd=repo_root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
    )
    second = subprocess.Popen(
        command, cwd=repo_root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
    )
    out_a, _ = first.communicate(timeout=60)
    out_b, _ = second.communicate(timeout=60)
    assert first.returncode == 0, out_a
    assert second.returncode == 0, out_b
    podman_log = immich_dump_fixture["podman_log"].read_text(encoding="utf-8").splitlines()  # type: ignore[union-attr]
    assert (
        sum(
            1
            for line in podman_log
            if line == "argv\texec\timmich-postgres\tpg_dump\t-Fc\t--no-owner\t-U\timmich\timmich"
        )
        == 1
    )
    combined = out_a + out_b
    assert (
        "immich-dump: reusing /var/lib/state/immich/dumps/immich.dump written while this run waited"
        in combined
    )
    dumps = immich_dump_fixture["dumps"]
    assert (dumps / "immich.dump").read_bytes() == immich_dump_fixture["stream"].read_bytes()  # type: ignore[union-attr]

    timeout_fixture = immich_dump_fixture
    timeout_fixture["podman_log"].write_text("", encoding="utf-8")
    lock_path = timeout_fixture["dumps"] / "immich.dump.lock"
    lock_path.touch()
    with lock_path.open("r+") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            timed_out = _run_immich_dump(
                repo_root,
                timeout_fixture,
                extra_env={"IMMICH_DUMP_LOCK_WAIT": "1"},
            )
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)
    assert timed_out.returncode == 1
    assert (
        "immich-dump: timed out after 1s waiting for the lock on /var/lib/state/immich/dumps/immich.dump; not dumping"
        in timed_out.stderr
    )
    assert timeout_fixture["podman_log"].read_text(encoding="utf-8").splitlines() == [  # type: ignore[union-attr]
        "argv\tcontainer\texists\timmich-postgres",
    ]


def test_resticprofile_dry_run_plans_operations(
    tmp_path: Path, repo_root: Path, layout, tooling_cli
) -> None:
    if shutil.which("resticprofile") is None or shutil.which("restic") is None:
        pytest.skip("resticprofile or restic is not on PATH")
    root = repo_root / MATERIA
    files = sorted(root.glob("*/profiles.toml"))
    profile_config: dict[str, Path] = {}
    for path in files:
        completed = subprocess.run(
            ["resticprofile", "--config", str(path), "profiles"],
            capture_output=True,
            text=True,
            check=False,
        )
        assert completed.returncode == 0, completed.stderr
        for match in re.finditer(r"^  ([a-z0-9-]+):", completed.stdout, re.MULTILINE):
            profile_config[match.group(1)] = path
    services = _array(layout, "services")
    for service in services:
        paths = layout("service_paths_for", service).splitlines()
        for target in TARGETS:
            profile = f"{service}-{target}"
            config = profile_config[profile]
            repo = REPOSITORIES[target]
            completed = subprocess.run(
                [
                    "resticprofile",
                    "--dry-run",
                    "--config",
                    str(config),
                    "--name",
                    profile,
                    "backup",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            assert completed.returncode == 0, (profile, completed.stdout, completed.stderr)
            init_line = _command_output_line(completed.stdout, "restic init", profile)
            backup_line = _command_output_line(completed.stdout, "restic backup", profile)
            forget_line = _command_output_line(completed.stdout, "restic forget", profile)
            check_line = _command_output_line(completed.stdout, "restic check", profile)
            assert f"--repo={repo}" in init_line
            assert "--password-file=/run/homelab/secrets/restic-password.yaml" in init_line
            assert f"--repo={repo}" in backup_line
            assert "--host=smortress" in backup_line
            assert "--one-file-system" in backup_line
            assert f"--tag=unit:{service}" in backup_line
            assert "--tag=verified" in backup_line
            assert "--tag=host:smortress" in backup_line
            for path in paths:
                assert f" {path}" in backup_line, (profile, path)
            assert f"--repo={repo}" in forget_line
            assert "--host=smortress" in forget_line
            assert "--keep-daily=14" in forget_line
            assert "--keep-weekly=8" in forget_line
            assert "--keep-monthly=12" in forget_line
            assert "--prune" in forget_line
            assert f"--tag=unit:{service},verified" in forget_line
            assert "--path" not in forget_line
            assert "--keep-last" not in forget_line
            assert "--keep-within" not in forget_line
            assert f"--repo={repo}" in check_line
            assert "--read-data-subset=1/30" in check_line
            assert "restic copy" not in completed.stdout


def test_every_backup_service_brackets_snapshot_with_hardened_container(
    repo_root: Path, layout, tooling_cli
) -> None:
    version = next(
        line.split("=", 1)[1]
        for line in (repo_root / "units/platform/state/pins.env")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.startswith("RESTICPROFILE_VERSION=")
    )
    image = f"docker.io/creativeprojects/resticprofile:{version}"
    assert (
        image
        == tooling_cli(
            "quadlet-images", "app-image-ref", "resticprofile", check=True
        ).stdout.strip()
    )
    services = _array(layout, "services")
    service_to_component = {
        service: component
        for component, component_services in EXPECTED_PROFILES.items()
        for service in component_services
    }
    assert set(services) == set(service_to_component)
    restic_password = "/run/homelab/secrets/restic-password.yaml"
    r2_env = "/run/homelab/secrets/r2-credentials.yaml"
    for service in services:
        component = service_to_component[service]
        component_root = repo_root / MATERIA / component
        paths = layout("service_paths_for", service).splitlines()
        hook = layout("service_hook_for", service)
        roots = sorted(
            {"tank/raw" for path in paths if path.startswith("/raw/")}
            | {"tank/state" for path in paths if path.startswith("/state/")}
        )
        manifest = tomllib.loads((component_root / "MANIFEST.toml").read_text(encoding="utf-8"))
        rows = {row["Service"]: row for row in manifest["Services"]}
        for target in TARGETS:
            profile = f"{service}-{target}"
            snap = f"resticprofile-{profile}"
            service_name = f"{service}-backup-{target}.service"
            timer_instance = f"{component}-backup@{service}-backup-{target}.timer"
            service_path = component_root / service_name
            timer_path = component_root / f"{component}-backup@.timer"
            assert service_path.is_file(), service_path
            assert timer_path.is_file(), timer_path
            assert not (component_root / f"{service}-backup-{target}.timer").exists()
            text = service_path.read_text(encoding="utf-8")
            lines = text.splitlines()
            if hook:
                hook_lines = [
                    index
                    for index, line in enumerate(lines)
                    if line == f"ExecStartPre=/usr/bin/env {hook}"
                ]
                assert hook_lines, (profile, hook)
                snapshot_lines = [
                    index
                    for index, line in enumerate(lines)
                    if line.startswith("ExecStartPre=/usr/sbin/zfs snapshot")
                ]
                assert min(hook_lines) < min(snapshot_lines)
            for root in roots:
                assert f"ExecStartPre=-/usr/sbin/zfs destroy {root}@{snap}" in lines
                assert f"ExecStartPre=/usr/sbin/zfs snapshot {root}@{snap}" in lines
                assert f"ExecStopPost=-/usr/sbin/zfs destroy {root}@{snap}" in lines
            for expected in (
                "Type=oneshot",
                "User=root",
                "CacheDirectory=restic",
                "UMask=0077",
                "TimeoutStartSec=50400",
                "KillSignal=SIGTERM",
                "TimeoutStopSec=120",
                f"ConditionPathExists=/var/lib/materia/components/{component}/profiles.toml",
                "OnFailure=deploy-page@%n.service",
            ):
                assert expected in lines, (profile, expected)
            requires = " ".join(
                line.removeprefix("Requires=") for line in lines if line.startswith("Requires=")
            )
            assert "sops-decrypt.service" in requires
            for path in paths:
                if path.startswith("/raw/"):
                    group = path.removeprefix("/raw/").split("/", 1)[0]
                    instance = f"zfs-ready@raw-{group}.service"
                else:
                    instance = "zfs-ready@state.service"
                assert instance in requires, (profile, instance)
            if target == "r2":
                assert "var-lib-restic" not in requires
                assert "Wants=network-online.target" in lines
            else:
                assert f"var-lib-restic-{target}.mount" in requires
            if service == "photos":
                assert "immich-postgres.service" in requires
            assert any(line.startswith("After=network-online.target") for line in lines)
            joined = re.sub(r"\\\n\s*", " ", text)
            podman_line = next(
                line
                for line in joined.splitlines()
                if line.startswith("ExecStart=/usr/bin/env podman run")
            )
            for expected in (
                "--rm --pull=always",
                f"--name resticprofile-{profile}",
                "--read-only",
                "--cap-drop=all",
                "--cap-add=DAC_OVERRIDE",
                "--security-opt label=disable",
                "--security-opt no-new-privileges",
                "--tmpfs /tmp:rw,size=1g",
                f"--volume {restic_password}:{restic_password}:ro",
                f"--volume /var/lib/materia/components/{component}/profiles.toml:/etc/resticprofile/profiles.toml:ro",
                "--volume /var/cache/restic:/var/cache/restic:rw",
                image,
                f"--lock-wait 4h --config /etc/resticprofile/profiles.toml --name {profile} backup",
            ):
                assert expected in podman_line, (profile, expected)
            for forbidden in ("--privileged", "SYS_ADMIN", "/dev/zfs"):
                assert forbidden not in podman_line
            for path in paths:
                if path.startswith("/raw/"):
                    subdir = path.removeprefix("/raw/")
                    expected_mount = f"--volume /var/srv/.zfs/snapshot/{snap}/{subdir}:{path}:ro"
                else:
                    subdir = path.removeprefix("/state/")
                    expected_mount = (
                        f"--volume /var/lib/state/.zfs/snapshot/{snap}/{subdir}:{path}:ro"
                    )
                assert expected_mount in podman_line, (profile, expected_mount)
            if target == "r2":
                assert "--network host" in podman_line
                assert f"--volume {r2_env}:{r2_env}:ro" in podman_line
                assert (
                    "--volume /run/systemd/resolve/resolv.conf:/etc/resolv.conf:ro" in podman_line
                )
                assert "/var/lib/restic" not in podman_line
            else:
                assert "--network none" in podman_line
                assert (
                    f"--volume /var/lib/restic/{target}:/var/lib/restic/{target}:rw" in podman_line
                )
                assert r2_env not in podman_line
            timer_text = timer_path.read_text(encoding="utf-8")
            for expected in (
                "OnCalendar=daily",
                "Persistent=true",
                "RandomizedDelaySec=900",
                "Unit=%i.service",
                "WantedBy=timers.target",
            ):
                assert expected in timer_text
            service_row = rows[service_name]
            assert service_row["Type"] == "unit"
            assert service_row["State"] == "lazy"
            assert service_row["Disabled"] is True
            assert service_row["Oneshot"] is True
            assert service_row["RestartedBy"] == [service_name, "profiles.toml"]
            timer_row = rows[timer_instance]
            assert timer_row["Type"] == "unit"
            assert timer_row["RestartedBy"] == [f"{component}-backup@.timer"]
            for forbidden_key in ("Disabled", "State", "Oneshot", "Timeout"):
                assert forbidden_key not in timer_row
            assert not any(name == f"{service}-backup-{target}.timer" for name in rows)
            assert not any(name == f"{component}-backup@.timer" for name in rows)


def test_personal_datasets_each_belong_to_one_restore_unit(layout) -> None:
    personal_datasets = (
        "state/agent-local",
        "state/agent-media",
        "raw/files",
        "raw/photos",
        "raw/music",
        "raw/wallpapers",
        "raw/github",
        "state/syncthing-config",
        "state/immich-postgres",
        "state/immich-dumps",
        "state/opdshelf",
    )
    units = [line for line in layout("array", "units").splitlines() if line]
    contract_units = ["agent-local", "agent-media"]
    for key in personal_datasets:
        owners = []
        mountpoint = layout("mountpoint_for", key)
        for unit in units:
            for path in layout("service_paths_for", unit).splitlines():
                if not path:
                    continue
                live = layout("snapshot_path_live", path)
                if live == mountpoint or mountpoint.startswith(live + "/"):
                    owners.append(unit)
                    break
        assert len(owners) == 1, (key, owners)
    assert layout("service_paths_for", "agent-local") == "/state/agent/local"
    assert layout("service_paths_for", "agent-media") == "/state/agent/media"
    assert contract_units == ["agent-local", "agent-media"]
