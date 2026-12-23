"""ZFS pool/dataset and readiness commands (the storage boot plane)."""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable, Sequence

from .storage import (
    DATASET_ACL_MODE,
    DATASET_PARENTS,
    DATASET_QUOTA,
    DATASET_ROOT_OWNER_DEFAULT,
    DATASET_ROOTS,
    PATH_ACL,
    POOL,
    RAW_MERGE_ORDER,
    STATE_PLAIN_DIRS,
    UNITS,
    StorageTable,
)

Command = Callable[[list[str]], int]


class CommandFailed(Exception):
    """An external command failed and the old shell script would exit."""

    def __init__(self, returncode: int) -> None:
        super().__init__(returncode)
        self.returncode = returncode


def _call(
    argv: Sequence[str],
    *,
    quiet_stdout: bool = False,
    quiet_stderr: bool = False,
) -> int:
    stdout = subprocess.DEVNULL if quiet_stdout else None
    stderr = subprocess.DEVNULL if quiet_stderr else None
    try:
        return subprocess.run(list(argv), check=False, stdout=stdout, stderr=stderr).returncode
    except OSError:
        return 127


def _call_checked(
    argv: Sequence[str],
    *,
    quiet_stdout: bool = False,
    quiet_stderr: bool = False,
) -> None:
    returncode = _call(argv, quiet_stdout=quiet_stdout, quiet_stderr=quiet_stderr)
    if returncode != 0:
        raise CommandFailed(returncode)


def _capture(argv: Sequence[str], *, quiet_stderr: bool = False) -> tuple[int, str]:
    stderr = subprocess.DEVNULL if quiet_stderr else None
    try:
        proc = subprocess.run(
            list(argv),
            check=False,
            stdout=subprocess.PIPE,
            stderr=stderr,
            text=True,
        )
    except OSError:
        return 127, ""
    return proc.returncode, proc.stdout or ""


def _init_zpool(table: StorageTable, device: str) -> None:
    if (
        _call(["zpool", "list", "-H", "-o", "name", POOL], quiet_stdout=True, quiet_stderr=True)
        != 0
    ):
        blkid_rc, blkid_out = _capture(
            ["blkid", "-o", "value", "-s", "TYPE", device], quiet_stderr=True
        )
        if blkid_rc == 0 and "zfs_member" in blkid_out:
            # A device with a ZFS label already holds a pool: import it rather
            # than creating over it.
            if _call(["zpool", "import", "-d", "/dev/mapper", POOL]) != 0:
                print(
                    f"init-zpool: {device} holds a pool that will not import; refusing to create",
                    file=sys.stderr,
                )
                raise CommandFailed(1)
        else:
            _call_checked(
                [
                    "zpool",
                    "create",
                    "-o",
                    "cachefile=none",
                    "-o",
                    "ashift=12",
                    "-O",
                    "mountpoint=none",
                    "-O",
                    "canmount=off",
                    "-O",
                    "compression=zstd",
                    "-O",
                    "atime=off",
                    "-O",
                    "xattr=sa",
                    "-O",
                    "acltype=posixacl",
                    "-O",
                    f"aclmode={DATASET_ACL_MODE}",
                    POOL,
                    device,
                ]
            )

    _call_checked(["zpool", "set", "cachefile=none", POOL])
    # Both paths converge here: a fresh pool inherits it from the create above,
    # a pool imported from disk does not. Children inherit either way.
    _call_checked(["zfs", "set", f"aclmode={DATASET_ACL_MODE}", POOL])

    # The raw root mountpoint and the state plain directories are host directories.
    _call_checked(["install", "-d", "-m", "0755", "/var/srv"])

    # A namespace parent has no mountpoint of its own. A parent that is also a
    # dataset root is skipped here and created by the loop below.
    for parent in DATASET_PARENTS:
        if parent in DATASET_ROOTS:
            continue
        name = f"{POOL}/{parent}"
        if (
            _call(["zfs", "list", "-H", "-o", "name", name], quiet_stdout=True, quiet_stderr=True)
            != 0
        ):
            _call_checked(["zfs", "create", "-o", "mountpoint=none", "-o", "canmount=off", name])

    # The roots only: a raw group is a directory inside `tank/raw`, and a state
    # service is a directory inside `tank/state`. A legacy dataset that already
    # exists keeps its own canmount until the migration turns it off.
    for key in DATASET_ROOTS:
        dataset = table.dataset_name(key)
        mountpoint = table.dataset_root_mountpoint(key)
        if (
            _call(
                ["zfs", "list", "-H", "-o", "name", dataset], quiet_stdout=True, quiet_stderr=True
            )
            != 0
        ):
            if key == "cache":
                # Cache holds content-addressed blobs whose last access drives
                # systemd-tmpfiles cleanup; the pool root is created with
                # atime=off, so turn access-time tracking back on for this dataset.
                _call_checked(
                    [
                        "zfs",
                        "create",
                        "-o",
                        "canmount=on",
                        "-o",
                        f"mountpoint={mountpoint}",
                        "-o",
                        "atime=on",
                        dataset,
                    ]
                )
            else:
                _call_checked(
                    [
                        "zfs",
                        "create",
                        "-o",
                        "canmount=on",
                        "-o",
                        f"mountpoint={mountpoint}",
                        dataset,
                    ]
                )
        else:
            _call_checked(["zfs", "set", "canmount=on", dataset])
            _call_checked(["zfs", "set", f"mountpoint={mountpoint}", dataset])
        if key == "cache":
            # Re-assert on an imported pool too, before the mount serves blob reads.
            _call_checked(["zfs", "set", "atime=on", dataset])
        _call(["zfs", "mount", dataset], quiet_stderr=True)
        # An unmounted dataset leaves an empty directory on the root filesystem;
        # give it the application's ownership only when the dataset really is
        # mounted under it.
        if _call(["mountpoint", "-q", mountpoint]) == 0:
            _call_checked(["chown", table.dataset_owner_for(key), mountpoint])
            _call_checked(["chmod", table.dataset_mode_for(key), mountpoint])
            # Only now, and never before: chmod re-derives the ACL mask, so a
            # grant applied above it would survive as an entry with no effect.
            acl = table.dataset_acl_for(key)
            if acl:
                default = table.dataset_acl_default_for(key)
                if not default:
                    print(f"init-zpool: no default ACL for {key}", file=sys.stderr)
                    raise CommandFailed(1)
                _call_checked(
                    ["setfacl", "-R", "-P", "-m", acl, "-d", "-m", default, "--", mountpoint]
                )
            quota = DATASET_QUOTA.get(key, "")
            if quota:
                _call_checked(["zfs", "set", f"quota={quota}", dataset])
        else:
            print(
                f"init-zpool: {dataset} is not mounted at {mountpoint}",
                file=sys.stderr,
            )
            raise CommandFailed(1)

    # The raw groups are directories inside the one raw dataset now. A project
    # quota is stamped on the directory only when the raw root is what is
    # mounted; a legacy dataset keeps the dataset quota it already carries.
    for key in RAW_MERGE_ORDER:
        path = table.mountpoint_for(key)
        mode = table.dataset_mode_for(key)
        _call_checked(["install", "-d", "-m", mode, "--", path])
        _call_checked(["chown", table.dataset_owner_for(key), "--", path])
        _call_checked(["chmod", mode, "--", path])
        acl = table.dataset_acl_for(key)
        if acl:
            default = table.dataset_acl_default_for(key)
            if not default:
                print(f"init-zpool: no default ACL for {key}", file=sys.stderr)
                raise CommandFailed(1)
            _call_checked(["setfacl", "-R", "-P", "-m", acl, "-d", "-m", default, "--", path])
        quota = table.project_quota_for(path)
        if quota and _call(["mountpoint", "-q", path]) != 0:
            project = table.project_id_for(path)
            if not project:
                print(f"init-zpool: no project id for {path}", file=sys.stderr)
                raise CommandFailed(1)
            _call_checked(["zfs", "project", "-p", project, "-r", "-s", path])
            _call_checked(
                ["zfs", "set", f"projectquota@{project}={quota}", table.dataset_root_name(key)]
            )

    # The state services are directories inside the state dataset, not datasets
    # of their own. Create only the ones that are not a dataset root; the state
    # root is mounted by the loop above, so these land on it.
    for key in table.dataset_order:
        if table.dataset_root_for(key) == key:
            continue
        mountpoint = table.mountpoint_for(key)
        _call_checked(["install", "-d", "-m", table.dataset_mode_for(key), "--", mountpoint])
        _call_checked(["chown", table.dataset_owner_for(key), mountpoint])

    # Per-path ACL overrides run after the dataset and raw-group loops.
    for path in PATH_ACL:
        if not os.path.exists(path):
            continue
        acl = table.path_acl_for(path)
        if acl:
            default = table.path_acl_default_for(path)
            if not default:
                print(f"init-zpool: no default ACL for {path}", file=sys.stderr)
                raise CommandFailed(1)
            _call_checked(["setfacl", "-R", "-P", "-m", acl, "-d", "-m", default, "--", path])

    # tmpfiles runs before the pool in the boot transaction, so re-create the
    # plain directories after the state dataset's mount instead.
    if STATE_PLAIN_DIRS:
        _call_checked(["install", "-d", "-m", "0750", "--", *STATE_PLAIN_DIRS])
        _call_checked(["chown", DATASET_ROOT_OWNER_DEFAULT, *STATE_PLAIN_DIRS])

    print(
        f"init-zpool: {POOL} is present with {len(DATASET_ROOTS)} datasets "
        f"and {len(UNITS)} restore units"
    )


def init_zpool_command(args: list[str]) -> int:
    if args and args[0] == "--print-plan":
        table = StorageTable.from_env()
        for key in DATASET_ROOTS:
            print(f"{table.dataset_name(key)} {table.dataset_root_mountpoint(key)}")
        return 0
    if args:
        print("usage: init-zpool [--print-plan]", file=sys.stderr)
        return 2

    device = os.environ.get("ZPOOL_DEVICE") or "/dev/mapper/data"
    if not os.path.exists(device):
        print(f"init-zpool: {device} is missing; data LUKS was not opened", file=sys.stderr)
        return 1

    table = StorageTable.from_env()
    try:
        _init_zpool(table, device)
    except CommandFailed as exc:
        return exc.returncode or 1
    return 0


def zfs_ready_command(args: list[str]) -> int:
    instance = args[0] if args else ""
    table = StorageTable.from_env()
    key = table.readiness_key(instance)
    if key is None:
        print("usage: zfs-ready <raw|state>-<name> | cache", file=sys.stderr)
        return 2
    mountpoint = table.readiness_mountpoint(key)
    if mountpoint is None:
        print(f"zfs-ready: unknown dataset: {key}", file=sys.stderr)
        return 2

    # The legacy per-group name is spelled here, not by dataset_name: the check
    # needs the dataset that actually exists to decide whether the merge happened.
    dataset = f"{POOL}/{key}"

    # Before the raw merge the per-group dataset is mounted and is the thing to
    # prove; after it the dataset is canmount=off and the group is a directory
    # inside the raw root, so the root mount is the proof.
    if key.startswith("raw/"):
        legacy_canmount = ""
        if (
            _call(
                ["zfs", "list", "-H", "-o", "name", dataset],
                quiet_stdout=True,
                quiet_stderr=True,
            )
            == 0
        ):
            _rc, canmount_out = _capture(
                ["zfs", "get", "-H", "-o", "value", "canmount", dataset],
                quiet_stderr=True,
            )
            legacy_canmount = canmount_out.rstrip("\n")
        if legacy_canmount in {"", "off"}:
            dataset = table.dataset_root_name(key)
            mountpoint = table.dataset_mount_for(key)

    if (
        _call(
            ["zfs", "list", "-H", "-o", "name", dataset],
            quiet_stdout=True,
            quiet_stderr=True,
        )
        != 0
    ):
        print(f"zfs-ready: dataset {dataset} does not exist", file=sys.stderr)
        return 1
    _rc, mounted = _capture(["zfs", "get", "-H", "-o", "value", "mounted", dataset])
    if mounted.rstrip("\n") != "yes":
        print(f"zfs-ready: dataset {dataset} is not mounted", file=sys.stderr)
        return 1
    _rc, actual_mountpoint = _capture(["zfs", "get", "-H", "-o", "value", "mountpoint", dataset])
    if actual_mountpoint.rstrip("\n") != mountpoint:
        print(
            f"zfs-ready: {dataset} mountpoint is not {mountpoint}",
            file=sys.stderr,
        )
        return 1

    # /proc/self/mountinfo field 5 is the mount point. Compare it exactly so a
    # bind mount or a same-named directory on the root filesystem cannot pass.
    mountinfo_path = os.environ.get("ZFS_READY_MOUNTINFO") or "/proc/self/mountinfo"
    found = False
    try:
        with open(mountinfo_path, encoding="utf-8", errors="replace") as stream:
            for line in stream:
                fields = line.split()
                if len(fields) >= 5 and fields[4] == mountpoint:
                    found = True
                    break
    except OSError:
        found = False
    if not found:
        print(f"zfs-ready: nothing is mounted at {mountpoint}", file=sys.stderr)
        return 1
    print(f"zfs-ready: {dataset} is mounted at {mountpoint}")
    return 0


COMMANDS: dict[str, Command] = {
    "init-zpool": init_zpool_command,
    "zfs-ready": zfs_ready_command,
}
