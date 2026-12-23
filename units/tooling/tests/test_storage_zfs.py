"""Behavior tests for init-zpool, zfs-ready and apply-cache-quota."""

from __future__ import annotations

import os
import stat
import subprocess
import sys
import textwrap
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
TOOLING_SRC = REPO_ROOT / "units/tooling/src"
HELPER_SRC = REPO_ROOT / "units/boot-helper/src"


def write_script(path: Path, body: str) -> Path:
    path.write_text(textwrap.dedent(body).lstrip("\n"))
    path.chmod(0o755)
    return path


def run_cli(
    command: str,
    args: list[str] | None = None,
    *,
    env_extra: dict[str, str | None] | None = None,
    path_prefix: Path | None = None,
    cwd: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    for key in (
        "STORAGE_MOUNT_ROOT",
        "CACHE_ROOT",
        "CACHE_DATASET",
        "ZFS",
        "ZPOOL_DEVICE",
        "ZFS_READY_MOUNTINFO",
        "HOME_STATE_ROOT",
        "HOME_STATE_CAPTURE_ROOT",
    ):
        env.pop(key, None)
    env["PYTHONPATH"] = (
        str(TOOLING_SRC) + os.pathsep + str(HELPER_SRC) + os.pathsep + env.get("PYTHONPATH", "")
    )
    if path_prefix is not None:
        env["PATH"] = f"{path_prefix}{os.pathsep}{env['PATH']}"
    for key, value in (env_extra or {}).items():
        if value is None:
            env.pop(key, None)
        else:
            env[key] = value
    return subprocess.run(
        [sys.executable, "-m", "homelab.tooling.cli", command, *(args or [])],
        env=env,
        cwd=cwd or REPO_ROOT,
        capture_output=True,
        text=True,
    )


def init_zpool_bin(tmp_path: Path, log: Path) -> Path:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    write_script(
        bin_dir / "zfs",
        """
        #!/bin/sh
        printf 'zfs %s\\n' "$*" >>"$STUB_LOG"
        case "$1" in
          list) exit "${ZFS_LIST_RC:-1}" ;;
          *) exit 0 ;;
        esac
        """,
    )
    write_script(
        bin_dir / "zpool",
        """
        #!/bin/sh
        printf 'zpool %s\\n' "$*" >>"$STUB_LOG"
        if [ "$1" = list ]; then exit "${ZPOOL_LIST_RC:-1}"; fi
        if [ "$1" = import ] && [ -n "${ZPOOL_IMPORT_RC:-}" ]; then
          exit "$ZPOOL_IMPORT_RC"
        fi
        exit 0
        """,
    )
    write_script(
        bin_dir / "blkid",
        """
        #!/bin/sh
        printf 'blkid %s\\n' "$*" >>"$STUB_LOG"
        if [ "${BLKID_TYPE:-}" = zfs_member ]; then
          printf 'zfs_member\\n'
          exit 0
        fi
        exit 1
        """,
    )
    write_script(
        bin_dir / "install",
        """
        #!/bin/sh
        printf 'install %s\\n' "$*" >>"$STUB_LOG"
        exit 0
        """,
    )
    for name in ("chown", "chmod", "setfacl"):
        write_script(
            bin_dir / name,
            f"""
            #!/bin/sh
            printf '{name} %s\\n' "$*" >>"$STUB_LOG"
            exit 0
            """,
        )
    write_script(
        bin_dir / "mountpoint",
        """
        #!/bin/sh
        printf 'mountpoint %s\\n' "$*" >>"$STUB_LOG"
        for last do :; done
        if [ -n "${MOUNTPOINT_EXTRA:-}" ] && [ "$last" = "$MOUNTPOINT_EXTRA" ]; then
          exit 0
        fi
        if [ -n "${MOUNTPOINT_FAIL_PATH:-}" ] && [ "$last" = "$MOUNTPOINT_FAIL_PATH" ]; then
          exit 1
        fi
        case "$last" in
          /var/srv|/var/lib/state|/var/lib/cache) exit 0 ;;
        esac
        exit 1
        """,
    )
    return bin_dir


def test_init_zpool_print_plan_has_no_side_effects(tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "log"
    for name in ("zfs", "zpool", "blkid"):
        write_script(
            bin_dir / name,
            f"""
            #!/bin/sh
            printf '{name} %s\\n' "$*" >>"$STUB_LOG"
            exit 99
            """,
        )
    result = run_cli(
        "init-zpool",
        ["--print-plan"],
        env_extra={"STUB_LOG": str(log), "ZPOOL_DEVICE": str(tmp_path / "missing")},
        path_prefix=bin_dir,
    )
    assert result.returncode == 0
    assert result.stdout == (
        "tank/raw /var/srv\ntank/state /var/lib/state\ntank/cache /var/lib/cache\n"
    )
    assert result.stderr == ""
    assert not log.exists()
    rooted = run_cli(
        "init-zpool",
        ["--print-plan"],
        env_extra={"STORAGE_MOUNT_ROOT": "/root", "ZPOOL_DEVICE": str(tmp_path / "missing")},
        path_prefix=bin_dir,
    )
    assert rooted.returncode == 0
    assert rooted.stdout.splitlines() == [
        "tank/raw /root/var/srv",
        "tank/state /root/var/lib/state",
        "tank/cache /root/var/lib/cache",
    ]


def test_init_zpool_usage_and_missing_device(tmp_path: Path) -> None:
    result = run_cli("init-zpool", ["--bogus"])
    assert result.returncode == 2
    assert "usage: init-zpool [--print-plan]" in result.stderr
    result = run_cli("init-zpool", env_extra={"ZPOOL_DEVICE": str(tmp_path / "missing")})
    assert result.returncode == 1
    assert "is missing; data LUKS was not opened" in result.stderr


def test_init_zpool_fresh_pool_creates_roots_then_raw_groups(tmp_path: Path) -> None:
    log = tmp_path / "log"
    log.write_text("")
    bin_dir = init_zpool_bin(tmp_path, log)
    device = tmp_path / "device"
    device.touch()
    result = run_cli(
        "init-zpool",
        env_extra={"STUB_LOG": str(log), "ZPOOL_DEVICE": str(device)},
        path_prefix=bin_dir,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == ("init-zpool: tank is present with 3 datasets and 12 restore units\n")
    lines = log.read_text().splitlines()

    def index_of(fragment: str) -> int:
        matches = [index for index, line in enumerate(lines) if fragment in line]
        assert matches, (fragment, lines)
        return matches[0]

    assert (
        index_of(
            "zpool create -o cachefile=none -o ashift=12 -O mountpoint=none "
            "-O canmount=off -O compression=zstd -O atime=off -O xattr=sa "
            "-O acltype=posixacl -O aclmode=passthrough tank " + str(device)
        )
        >= 0
    )
    assert index_of("zpool set cachefile=none tank") >= 0
    assert index_of("zfs set aclmode=passthrough tank") >= 0
    assert index_of("install -d -m 0755 /var/srv") >= 0
    raw_root = index_of("zfs create -o canmount=on -o mountpoint=/var/srv tank/raw")
    state_root = index_of("zfs create -o canmount=on -o mountpoint=/var/lib/state tank/state")
    cache_root = index_of(
        "zfs create -o canmount=on -o mountpoint=/var/lib/cache -o atime=on tank/cache"
    )
    assert raw_root < state_root < cache_root
    assert index_of("zfs set atime=on tank/cache") >= 0
    assert index_of("chown smores:smores /var/srv") >= 0
    assert index_of("chmod 0751 /var/srv") >= 0
    assert index_of("install -d -m 0750 -- /var/srv/files") >= 0
    chmod_files = next(
        index for index, line in enumerate(lines) if line.startswith("chmod 0750 -- /var/srv/files")
    )
    acl_files = next(
        index
        for index, line in enumerate(lines)
        if line.startswith("setfacl -R -P -m ") and "-- /var/srv/files" in line
    )
    assert chmod_files < acl_files
    assert index_of("zfs project -p 7010 -r -s /var/srv/github") >= 0
    assert index_of("zfs set projectquota@7010=50G tank/raw") >= 0
    assert index_of("install -d -m 0750 -- /var/lib/state/syncthing/versions") >= 0
    assert index_of("chown 1000:1000 /var/lib/state/syncthing/versions") >= 0
    assert any(
        line == "setfacl -R -P -m u:assistant:rX,u:core:rwX,u:smores:rwX "
        "-d -m u:assistant:rX,u:core:rwX,u:smores:rwX -- /var/srv/files"
        for line in lines
    )
    assert not any(
        line.startswith("zfs create ") and line.endswith("tank/raw/files") for line in lines
    )
    assert not any("tank/state/apps" in line for line in lines)
    assert not any("reservation" in line for line in lines)


def test_init_zpool_skips_a_raw_project_quota_for_a_legacy_mounted_group(
    tmp_path: Path,
) -> None:
    log = tmp_path / "log"
    log.write_text("")
    bin_dir = init_zpool_bin(tmp_path, log)
    device = tmp_path / "device"
    device.touch()
    result = run_cli(
        "init-zpool",
        env_extra={
            "STUB_LOG": str(log),
            "ZPOOL_DEVICE": str(device),
            "MOUNTPOINT_EXTRA": "/var/srv/github",
        },
        path_prefix=bin_dir,
    )
    assert result.returncode == 0, result.stderr
    lines = log.read_text().splitlines()
    assert "zfs project -p 7010 -r -s /var/srv/github" not in lines
    assert "zfs set projectquota@7010=50G tank/raw" not in lines
    assert any("install -d -m 0750 -- /var/srv/github" == line for line in lines)


def test_init_zpool_existing_pool_reasserts_atime_without_creating(tmp_path: Path) -> None:
    log = tmp_path / "log"
    log.write_text("")
    bin_dir = init_zpool_bin(tmp_path, log)
    device = tmp_path / "device"
    device.touch()
    result = run_cli(
        "init-zpool",
        env_extra={
            "STUB_LOG": str(log),
            "ZPOOL_DEVICE": str(device),
            "ZPOOL_LIST_RC": "0",
            "ZFS_LIST_RC": "0",
        },
        path_prefix=bin_dir,
    )
    assert result.returncode == 0, result.stderr
    lines = log.read_text().splitlines()
    assert not any("zpool create" in line for line in lines)
    assert not any("zfs create" in line for line in lines)
    assert "zfs set atime=on tank/cache" in lines
    assert "zfs set canmount=on tank/cache" in lines
    assert "zfs set mountpoint=/var/lib/cache tank/cache" in lines
    assert "zfs set canmount=on tank/raw" in lines
    assert "zfs set mountpoint=/var/srv tank/raw" in lines


def test_init_zpool_imports_a_labelled_device_and_refuses_import_failure(tmp_path: Path) -> None:
    log = tmp_path / "log"
    log.write_text("")
    bin_dir = init_zpool_bin(tmp_path, log)
    device = tmp_path / "device"
    device.touch()
    result = run_cli(
        "init-zpool",
        env_extra={
            "STUB_LOG": str(log),
            "ZPOOL_DEVICE": str(device),
            "BLKID_TYPE": "zfs_member",
        },
        path_prefix=bin_dir,
    )
    assert result.returncode == 0, result.stderr
    lines = log.read_text().splitlines()
    assert "zpool import -d /dev/mapper tank" in lines
    assert not any("zpool create" in line for line in lines)

    log.write_text("")
    failed = run_cli(
        "init-zpool",
        env_extra={
            "STUB_LOG": str(log),
            "ZPOOL_DEVICE": str(device),
            "BLKID_TYPE": "zfs_member",
            "ZPOOL_IMPORT_RC": "1",
        },
        path_prefix=bin_dir,
    )
    assert failed.returncode == 1
    assert "holds a pool that will not import; refusing to create" in failed.stderr
    lines = log.read_text().splitlines()
    assert "zpool import -d /dev/mapper tank" in lines
    assert not any("zpool create" in line for line in lines)


def test_init_zpool_refuses_an_unmounted_root(tmp_path: Path) -> None:
    log = tmp_path / "log"
    log.write_text("")
    bin_dir = init_zpool_bin(tmp_path, log)
    device = tmp_path / "device"
    device.touch()
    result = run_cli(
        "init-zpool",
        env_extra={
            "STUB_LOG": str(log),
            "ZPOOL_DEVICE": str(device),
            "MOUNTPOINT_FAIL_PATH": "/var/lib/state",
        },
        path_prefix=bin_dir,
    )
    assert result.returncode == 1
    assert "init-zpool: tank/state is not mounted at /var/lib/state" in result.stderr


def zfs_ready_bin(tmp_path: Path, log: Path, body: str) -> Path:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    write_script(bin_dir / "zfs", body.replace("LOG", str(log)))
    return bin_dir


def mountinfo(path: Path, mountpoint: str) -> Path:
    path.write_text(f"1 1 0:1 / {mountpoint} rw - zfs tank/cache rw\n")
    return path


def test_zfs_ready_proves_cache_lifecycle_root(tmp_path: Path) -> None:
    log = tmp_path / "log"
    log.write_text("")
    root = tmp_path / "root"
    (root / "var/lib/cache").mkdir(parents=True)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    write_script(
        bin_dir / "zfs",
        """
        #!/usr/bin/env bash
        printf 'zfs %s\\n' "$*" >>"LOG"
        case $1 in
          list) [[ $* == *tank/cache* ]] ;;
          get)
            [[ ${*: -1} == tank/cache ]] || exit 1
            case $5 in
              mounted) printf 'yes\\n' ;;
              mountpoint) printf '%s\\n' "$ZFS_STUB_MOUNTPOINT" ;;
              canmount) printf 'on\\n' ;;
              *) exit 1 ;;
            esac ;;
          *) exit 1 ;;
        esac
        """.replace("LOG", str(log)),
    )
    mi = mountinfo(tmp_path / "mountinfo", str(root / "var/lib/cache"))
    result = run_cli(
        "zfs-ready",
        ["cache"],
        env_extra={
            "STORAGE_MOUNT_ROOT": str(root),
            "ZFS_STUB_MOUNTPOINT": str(root / "var/lib/cache"),
            "ZFS_READY_MOUNTINFO": str(mi),
        },
        path_prefix=bin_dir,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == f"zfs-ready: tank/cache is mounted at {root / 'var/lib/cache'}\n"
    assert "unknown dataset key" not in result.stderr


def test_zfs_ready_raw_group_falls_back_to_merged_root(tmp_path: Path) -> None:
    log = tmp_path / "log"
    log.write_text("")
    bin_dir = zfs_ready_bin(
        tmp_path,
        log,
        """
        #!/bin/sh
        printf 'zfs %s\\n' "$*" >>"LOG"
        case "$1" in
          list) exit 0 ;;
          get)
            prop=$5 target=$6
            case "$prop:$target" in
              canmount:tank/raw/photos) printf 'off\\n' ;;
              mounted:tank/raw) printf 'yes\\n' ;;
              mountpoint:tank/raw) printf '/var/srv\\n' ;;
              *) exit 1 ;;
            esac ;;
          *) exit 1 ;;
        esac
        """,
    )
    mi = mountinfo(tmp_path / "mountinfo", "/var/srv")
    result = run_cli(
        "zfs-ready",
        ["raw-photos"],
        env_extra={"ZFS_READY_MOUNTINFO": str(mi)},
        path_prefix=bin_dir,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == "zfs-ready: tank/raw is mounted at /var/srv\n"


def test_zfs_ready_legacy_mounted_group_is_proven_directly(tmp_path: Path) -> None:
    log = tmp_path / "log"
    log.write_text("")
    bin_dir = zfs_ready_bin(
        tmp_path,
        log,
        """
        #!/bin/sh
        printf 'zfs %s\\n' "$*" >>"LOG"
        case "$1" in
          list) exit 0 ;;
          get)
            prop=$5 target=$6
            case "$prop:$target" in
              canmount:tank/raw/photos) printf 'on\\n' ;;
              mounted:tank/raw/photos) printf 'yes\\n' ;;
              mountpoint:tank/raw/photos) printf '/var/srv/photos\\n' ;;
              *) exit 1 ;;
            esac ;;
          *) exit 1 ;;
        esac
        """,
    )
    mi = mountinfo(tmp_path / "mountinfo", "/var/srv/photos")
    result = run_cli(
        "zfs-ready",
        ["raw-photos"],
        env_extra={"ZFS_READY_MOUNTINFO": str(mi)},
        path_prefix=bin_dir,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == "zfs-ready: tank/raw/photos is mounted at /var/srv/photos\n"


def test_zfs_ready_fails_for_legacy_mounted_but_unmounted_group(tmp_path: Path) -> None:
    log = tmp_path / "log"
    log.write_text("")
    bin_dir = zfs_ready_bin(
        tmp_path,
        log,
        """
        #!/bin/sh
        printf 'zfs %s\\n' "$*" >>"LOG"
        case "$1" in
          list) exit 0 ;;
          get)
            prop=$5 target=$6
            case "$prop:$target" in
              canmount:tank/raw/photos) printf 'off\\n' ;;
              mounted:tank/raw) printf 'no\\n' ;;
              *) exit 1 ;;
            esac ;;
          *) exit 1 ;;
        esac
        """,
    )
    result = run_cli("zfs-ready", ["raw-photos"], path_prefix=bin_dir)
    assert result.returncode == 1
    assert "zfs-ready: dataset tank/raw is not mounted" in result.stderr


def test_zfs_ready_negative_cases(tmp_path: Path) -> None:
    log = tmp_path / "log"
    log.write_text("")
    usage = run_cli("zfs-ready", [])
    assert usage.returncode == 2
    assert "usage: zfs-ready <raw|state>-<name> | cache" in usage.stderr
    unknown = run_cli("zfs-ready", ["raw"])
    assert unknown.returncode == 2
    assert "zfs-ready: unknown dataset: raw" in unknown.stderr

    bin_dir = tmp_path / "bin-missing"
    bin_dir.mkdir()
    write_script(
        bin_dir / "zfs",
        """
        #!/bin/sh
        exit 1
        """,
    )
    missing = run_cli("zfs-ready", ["cache"], path_prefix=bin_dir)
    assert missing.returncode == 1
    assert "zfs-ready: dataset tank/cache does not exist" in missing.stderr

    bin_dir2 = tmp_path / "bin-not-mounted"
    bin_dir2.mkdir()
    write_script(
        bin_dir2 / "zfs",
        """
        #!/bin/sh
        case "$1" in
          list) exit 0 ;;
          get) printf 'no\\n' ;;
        esac
        """,
    )
    not_mounted = run_cli("zfs-ready", ["cache"], path_prefix=bin_dir2)
    assert not_mounted.returncode == 1
    assert "zfs-ready: dataset tank/cache is not mounted" in not_mounted.stderr

    bin_dir3 = tmp_path / "bin-wrong-mp"
    bin_dir3.mkdir()
    write_script(
        bin_dir3 / "zfs",
        """
        #!/bin/sh
        case "$1" in
          list) exit 0 ;;
          get)
            case "$5" in
              mounted) printf 'yes\\n' ;;
              mountpoint) printf '/var/lib/other\\n' ;;
            esac ;;
        esac
        """,
    )
    wrong = run_cli("zfs-ready", ["cache"], path_prefix=bin_dir3)
    assert wrong.returncode == 1
    assert "zfs-ready: tank/cache mountpoint is not /var/lib/cache" in wrong.stderr

    bin_dir4 = tmp_path / "bin-mountinfo"
    bin_dir4.mkdir()
    write_script(
        bin_dir4 / "zfs",
        """
        #!/bin/sh
        case "$1" in
          list) exit 0 ;;
          get)
            case "$5" in
              mounted) printf 'yes\\n' ;;
              mountpoint) printf '/var/lib/cache\\n' ;;
            esac ;;
        esac
        """,
    )
    wrong_mi = mountinfo(tmp_path / "wrong-mountinfo", "/var/lib/cache-extra")
    nothing = run_cli(
        "zfs-ready",
        ["cache"],
        env_extra={"ZFS_READY_MOUNTINFO": str(wrong_mi)},
        path_prefix=bin_dir4,
    )
    assert nothing.returncode == 1
    assert "zfs-ready: nothing is mounted at /var/lib/cache" in nothing.stderr
    missing_mi = run_cli(
        "zfs-ready",
        ["cache"],
        env_extra={"ZFS_READY_MOUNTINFO": str(tmp_path / "no-mountinfo")},
        path_prefix=bin_dir4,
    )
    assert missing_mi.returncode == 1
    assert "zfs-ready: nothing is mounted at /var/lib/cache" in missing_mi.stderr


def quota_fixture(tmp_path: Path) -> tuple[Path, Path, Path, dict[str, str]]:
    work = tmp_path / "work"
    cache = work / "cache"
    state = work / "state"
    (state / "project").mkdir(parents=True)
    (state / "quota").mkdir(parents=True)
    cache.mkdir(parents=True)
    log = work / "log"
    log.write_text("")
    zfs = write_script(
        work / "zfs",
        """
        #!/usr/bin/env bash
        set -euo pipefail
        printf '%s\\n' "$*" >>"$FAKE_LOG"
        state=$FAKE_STATE
        key() { printf '%s' "${1//\\//_}"; }
        exact=false
        for arg in "$@"; do [[ $arg == -p ]] && exact=true; done
        case $1 in
          list)
            [[ ${FAKE_LIST_FAIL:-0} == 1 ]] && exit 1
            printf '%s\\n' "$FAKE_DATASET" ;;
          project)
            shift
            id= dir= check=false list=false
            for arg in "$@"; do
              case $arg in
                -p) id=next ;;
                -r|-s) ;;
                -c) check=true ;;
                -d) list=true ;;
                *) if [[ ${id:-} == next ]]; then id=$arg; else dir=$arg; fi ;;
              esac
            done
            current=$(cat "$state/project/$(basename "$dir")" 2>/dev/null || echo "0 -")
            if $list; then
              printf '%s %s\\n' $current "$dir"
            elif $check; then
              [[ ${current%% *} == "$id" ]] || printf '%s\\n' "$dir"
            else
              printf '%s P\\n' "$id" >"$state/project/$(basename "$dir")"
            fi ;;
          set)
            prop=$2 target=$3
            case $prop in
              projectquota@*) pid=${prop#projectquota@}; pid=${pid%%=*}
                printf '%s\\n' "${prop#*=}" >"$state/quota/$(key "$target").projectquota@$pid" ;;
              *) echo "fake zfs: unsupported property $prop" >&2; exit 2 ;;
            esac ;;
          get)
            args=("$@")
            prop=${args[${#args[@]}-2]}
            target=${args[${#args[@]}-1]}
            f=$state/quota/$(key "$target").$prop
            if [[ ! -f $f ]]; then
              if $exact; then printf '0\\n'; else printf -- '-\\n'; fi
            elif $exact; then
              cat "$f"
            else
              printf '1G\\n'
            fi ;;
          *)
            echo "fake zfs: unsupported command: $*" >&2
            exit 2 ;;
        esac
        """,
    )
    env = {
        "FAKE_LOG": str(log),
        "FAKE_STATE": str(state),
        "FAKE_DATASET": "tank/cache",
        "CACHE_ROOT": str(cache),
        "CACHE_DATASET": "tank/cache",
        "ZFS": str(zfs),
    }
    return work, cache, log, env


def quota_run(
    tmp_path: Path,
    env: dict[str, str],
    args: list[str] | None = None,
    env_extra: dict[str, str | None] | None = None,
    path_prefix: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    merged: dict[str, str | None] = dict(env)
    merged.update(env_extra or {})
    return run_cli("apply-cache-quota", args or [], env_extra=merged, path_prefix=path_prefix)


def test_apply_cache_quota_creates_dirs_and_stamps_projects(tmp_path: Path) -> None:
    _work, cache, log, env = quota_fixture(tmp_path)
    result = quota_run(tmp_path, env)
    assert result.returncode == 0, result.stderr
    assert result.stdout == "apply-cache-quota: applied 2 cache paths under tank/cache\n"
    media = cache / "immich/media"
    mbx = cache / "mbx-cache"
    assert media.is_dir() and mbx.is_dir()
    assert not (cache / "apps").exists()
    assert stat.S_IMODE(media.stat().st_mode) == 0o750
    assert stat.S_IMODE(mbx.stat().st_mode) == 0o750
    state = tmp_path / "work/state"
    assert (state / "project/media").read_text() == "7001 P\n"
    assert (state / "project/mbx-cache").read_text() == "7003 P\n"
    assert (state / "quota/tank_cache.projectquota@7001").read_text().strip() == str(100 * 1024**3)
    assert (state / "quota/tank_cache.projectquota@7003").read_text().strip() == str(50 * 1024**3)
    lines = log.read_text().splitlines()
    assert any("-p 7001 -r -s" in line for line in lines)
    assert any("-p 7003 -r -s" in line for line in lines)
    assert not any("reservation" in line for line in lines)
    assert "project -p 7001 -r -s " in "\n".join(lines)

    log.write_text("")
    second = quota_run(tmp_path, env)
    assert second.returncode == 0, second.stderr
    lines = log.read_text().splitlines()
    assert not any(line.startswith("project -p ") for line in lines)
    assert not any(line.startswith("set ") for line in lines)


def test_apply_cache_quota_check_reports_drift_without_writing(tmp_path: Path) -> None:
    _work, cache, log, env = quota_fixture(tmp_path)
    first = quota_run(tmp_path, env)
    assert first.returncode == 0, first.stderr
    clean = quota_run(tmp_path, env, ["--check"])
    assert clean.returncode == 0, clean.stderr
    assert clean.stdout == "apply-cache-quota: all 2 cache paths match\n"

    state = tmp_path / "work/state"
    (state / "quota/tank_cache.projectquota@7001").write_text("1\n")
    wrong_quota = quota_run(tmp_path, env, ["--check"])
    assert wrong_quota.returncode == 1
    assert "project quota is 1" in wrong_quota.stderr
    (state / "quota/tank_cache.projectquota@7001").write_text(str(100 * 1024**3))
    (state / "quota/tank_cache.projectquota@7003").write_text("1\n")
    wrong_mbx = quota_run(tmp_path, env, ["--check"])
    assert wrong_mbx.returncode == 1
    assert "mbx-cache: project quota is 1" in wrong_mbx.stderr
    (state / "quota/tank_cache.projectquota@7003").write_text(str(50 * 1024**3))

    (state / "project/media").write_text("999 P\n")
    log.write_text("")
    wrong_project = quota_run(tmp_path, env, ["--check"])
    assert wrong_project.returncode == 1
    assert "immich/media: project id is 999/P, want 7001/P" in wrong_project.stderr
    assert "project drift under" in wrong_project.stderr
    lines = log.read_text().splitlines()
    assert not any(line.startswith("project -p ") for line in lines)
    assert not any(line.startswith("set ") for line in lines)


def test_apply_cache_quota_check_reports_missing_dirs_without_creating(tmp_path: Path) -> None:
    _work, cache, _log, env = quota_fixture(tmp_path)
    result = quota_run(tmp_path, env, ["--check"])
    assert result.returncode == 1
    assert "directory is missing" in result.stderr
    assert not (cache / "immich/media").exists()
    assert not (cache / "mbx-cache").exists()


def test_apply_cache_quota_negative_cases(tmp_path: Path) -> None:
    usage = quota_run(tmp_path, {}, ["--bogus"])
    assert usage.returncode == 2
    assert "usage: apply-cache-quota [--check]" in usage.stderr
    _work, _cache, _log, env = quota_fixture(tmp_path)
    missing_dataset = quota_run(tmp_path, env, env_extra={"FAKE_LIST_FAIL": "1"})
    assert missing_dataset.returncode == 1
    assert "apply-cache-quota: dataset tank/cache does not exist" in missing_dataset.stderr

    mount_bin = tmp_path / "mount-bin"
    mount_bin.mkdir()
    write_script(
        mount_bin / "mountpoint",
        """
        #!/bin/sh
        exit 1
        """,
    )
    not_mountpoint = quota_run(
        tmp_path,
        env,
        env_extra={"CACHE_ROOT": None},
        path_prefix=mount_bin,
    )
    assert not_mountpoint.returncode == 1
    assert "is not a mountpoint; refusing to stamp an empty tree" in not_mountpoint.stderr
