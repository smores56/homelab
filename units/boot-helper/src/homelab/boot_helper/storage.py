"""The one storage table for smortress and the ``storage-layout`` query CLI.

The module is the Python replacement for the sourced shell table: the layout,
path classes, project quotas, service/restore table and write-path checks live
here once, and the host scripts, checks and tests query the ``storage-layout``
command instead of sourcing a shell library.

Each query subcommand prints the value a shell helper printed (lines for list
queries), exiting non-zero when the helper failed.
"""

from __future__ import annotations

import fnmatch
import os
import re
import stat
import subprocess
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any

from ._common import HOME_ROOT

Command = Callable[[list[str]], int]

POOL = "tank"

#: Dataset key -> mountpoint. The key is `raw/<group>` or `state/<app>`, and
#: it is what a readiness unit and a snapshot path are named from. /srv is the
#: ostree symlink to /var/srv, so the mountpoint property is /var/srv/<group>
#: and either path works for a consumer.
DATASET_MOUNT: dict[str, str] = {
    "raw/files": "/var/srv/files",
    "raw/photos": "/var/srv/photos",
    "raw/books": "/var/srv/books",
    "raw/music": "/var/srv/music",
    "raw/wallpapers": "/var/srv/wallpapers",
    "raw/email": "/var/srv/email",
    "raw/calendar": "/var/srv/calendar",
    "raw/finance": "/var/srv/finance",
    "raw/history": "/var/srv/history",
    "raw/sdlc": "/var/srv/sdlc",
    "raw/github": "/var/srv/github",
    "state": "/var/lib/state",
    "state/immich-postgres": "/var/lib/state/immich/postgres",
    "state/immich-dumps": "/var/lib/state/immich/dumps",
    "state/syncthing-config": "/var/lib/state/syncthing/config",
    "state/opdshelf": "/var/lib/state/opdshelf",
    "state/beszel": "/var/lib/state/beszel",
    "state/navidrome": "/var/lib/state/navidrome",
    "state/agent-local": "/var/lib/state/agent/local",
    "state/agent-coding": "/var/lib/state/agent/coding",
    "state/agent-feeds": "/var/lib/state/agent/feeds",
    "state/beets": "/var/lib/state/beets",
    "state/zot": "/var/lib/state/zot",
    "state/warpgate": "/var/lib/state/warpgate",
}

#: Every table key in a deterministic order: data paths then state services.
DATASET_ORDER: tuple[str, ...] = (
    "raw/files",
    "raw/photos",
    "raw/books",
    "raw/music",
    "raw/wallpapers",
    "raw/email",
    "raw/calendar",
    "raw/finance",
    "raw/history",
    "raw/sdlc",
    "raw/github",
    "state",
    "state/immich-postgres",
    "state/immich-dumps",
    "state/syncthing-config",
    "state/opdshelf",
    "state/beszel",
    "state/navidrome",
    "state/agent-local",
    "state/agent-coding",
    "state/agent-feeds",
    "state/beets",
    "state/zot",
    "state/warpgate",
)

#: Parent datasets. A ZFS child cannot exist without its parent. `raw` and
#: `state` are both real datasets in DATASET_ROOTS, so neither is a namespace
#: parent; the list stays for the datasets that still need one.
DATASET_PARENTS: tuple[str, ...] = ("state",)

#: Keys that are actual ZFS datasets, in creation order. `raw` is the one
#: dataset for `/var/srv`; its `raw/<group>` rows above are directories inside
#: it. The state services folded into `tank/state`, so a state key missing here
#: is a directory inside the state root dataset. `cache` is a lifecycle root
#: created here with no DATASET_MOUNT row, so it is never staged or restored.
DATASET_ROOTS: tuple[str, ...] = ("raw", "state", "cache")

#: The dataset that holds a key's contents. A raw group is a directory inside
#: `tank/raw` and a state service is a directory inside `tank/state`; a key
#: absent here is its own dataset.
DATASET_ROOT: dict[str, str] = {
    "raw/files": "raw",
    "raw/photos": "raw",
    "raw/books": "raw",
    "raw/music": "raw",
    "raw/wallpapers": "raw",
    "raw/email": "raw",
    "raw/calendar": "raw",
    "raw/finance": "raw",
    "raw/history": "raw",
    "raw/sdlc": "raw",
    "raw/github": "raw",
    "state/immich-postgres": "state",
    "state/immich-dumps": "state",
    "state/syncthing-config": "state",
    "state/opdshelf": "state",
    "state/beszel": "state",
    "state/navidrome": "state",
    "state/agent-local": "state",
    "state/agent-coding": "state",
    "state/agent-feeds": "state",
    "state/beets": "state",
    "state/zot": "state",
    "state/warpgate": "state",
}

#: The documented T4 merge order: smallest first, largest last. Photos (the
#: photo library) and music are the two biggest trees; photos, the largest, is
#: the final move.
RAW_MERGE_ORDER: tuple[str, ...] = (
    "raw/calendar",
    "raw/email",
    "raw/finance",
    "raw/history",
    "raw/sdlc",
    "raw/wallpapers",
    "raw/github",
    "raw/books",
    "raw/files",
    "raw/music",
    "raw/photos",
)

#: Dataset quotas. A row bounds a whole dataset; empty while per-directory
#: project quotas carry the writer bounds.
DATASET_QUOTA: dict[str, str] = {}

#: Dataset root ownership and mode. The personal data plane belongs to the
#: operator; the assistant's state dataset belongs to the assistant, and the
#: root-running Beszel hub owns its state directory.
DATASET_ROOT_OWNER: dict[str, str] = {
    # The operator owns /srv now that the agents are sealed on their own UIDs.
    "raw/files": "smores:smores",
    "raw/photos": "smores:smores",
    "raw/books": "smores:smores",
    "raw/music": "smores:smores",
    "raw/email": "smores:smores",
    "raw/calendar": "smores:smores",
    "raw/finance": "smores:smores",
    "raw/history": "smores:smores",
    "raw/sdlc": "smores:smores",
    "raw/github": "smores:smores",
    "raw/wallpapers": "smores:smores",
    # The assistant is its own principal, not the shared application uid 1000.
    "state/agent-local": "assistant:assistant",
    # The hub runs as root with every capability dropped, so its state
    # directory must be root-owned: a uid-1000 directory at 0750 would make
    # SQLite's open fail with EACCES.
    "state/beszel": "root:root",
}
DATASET_ROOT_MODE: dict[str, str] = {}
DATASET_ROOT_OWNER_DEFAULT = "1000:1000"
DATASET_ROOT_MODE_DEFAULT = "0750"

#: What a consumer may do with a dataset. A `user-mutable` dataset carries
#: user-facing content that an application writes; everything else is
#: immutable and every mount must be read-only. It applies to raw datasets
#: only; every state dataset is application state and mounted read-write.
DATASET_MUTABILITY: dict[str, str] = {
    "raw/files": "user-mutable",
    "raw/photos": "user-mutable",
    "raw/books": "user-mutable",
    "raw/email": "user-mutable",
    "raw/calendar": "user-mutable",
    "raw/finance": "user-mutable",
    "raw/history": "user-mutable",
    "raw/sdlc": "user-mutable",
    "raw/github": "user-mutable",
}
DATASET_MUTABILITY_DEFAULT = "immutable"

#: POSIX ACLs must survive the chmod init-zpool re-runs on every dataset root;
#: ZFS deletes non-trivial ACEs on chmod by default (aclmode=discard).
DATASET_ACL_MODE = "passthrough"

#: Datasets whose tree a container writes while the operator still owns it.
DATASET_ROOT_ACL: dict[str, str] = {
    "raw/files": "u:assistant:rX,u:core:rwX,u:smores:rwX",
    "raw/books": "u:assistant:rX,u:core:rwX,u:smores:rX",
    "raw/photos": "u:assistant:rX,u:core:rwX,u:smores:rX",
    "raw/music": "u:assistant:rX,u:core:rX,u:smores:rX",
    "raw/email": "u:assistant:rX,u:core:rwX,u:smores:rwX",
    "raw/calendar": "u:assistant:rX,u:core:rwX,u:smores:rwX",
}
DATASET_ROOT_ACL_DEFAULT: dict[str, str] = dict(DATASET_ROOT_ACL)

#: Per-path overrides applied after the dataset ACL: the assistant's two
#: write targets, the owner's read of the assistant state, and the collector
#: feed the assistant reads.
PATH_ACL: dict[str, str] = {
    "/var/srv/files/todos": "u:assistant:rwX,u:core:rwX,u:smores:rwX",
    "/var/srv/files/notes": "u:assistant:rwX,u:core:rwX,u:smores:rwX",
    "/var/lib/state/agent/feeds": "u:assistant:rX",
}
PATH_ACL_DEFAULT: dict[str, str] = dict(PATH_ACL)

#: The operator's session state (features/home-state). Row value is
#: `<bound> <capture>`; the home root has no dataset or quota to bound it.
HOME_STATE_ROOT_DEFAULT = f"{HOME_ROOT}/smores"
HOME_STATE_CAPTURE_ROOT_DEFAULT = "/var/lib/state/home"
HOME_STATE: dict[str, str] = {
    f"{HOME_STATE_ROOT_DEFAULT}/.cache/zellij": "2G /var/lib/state/home/zellij-cache",
    f"{HOME_STATE_ROOT_DEFAULT}/.local/share/zellij": "256M /var/lib/state/home/zellij-tokens",
}

#: Host write roots: places a unit or a script may write that are neither a
#: dataset nor a restore unit. This is an inventory, not a sandbox.
HOST_WRITE_ROOTS: dict[str, str] = {
    "/var/lib/homelab": "control",
    "/var/lib/restic": "repository",
    "/var/cache/restic": "cache",
    "/var/lib/materia": "control",
    "/var/lib/extensions": "control",
    "/etc/materia": "control",
    "/etc/containers/systemd": "control",
    "/etc/systemd/system": "control",
    "/run/dbus": "control",
    "/run/podman": "control",
}

#: Real writes outside every root above that are not storage.
HOST_WRITE_ALLOWANCE: dict[str, str] = {
    "/boot": "image-update",
    "/sysroot": "image-update",
    "/tmp": "scratch",
    "/var/tmp": "scratch",
}

#: Restore units, in backup order. The backup spec in units/materia and the
#: Materia backup generator own the preferred order; this runtime copy keeps the
#: boot-helper package independent of the development-only tooling package.
UNITS: tuple[str, ...] = (
    "files",
    "photos",
    "books",
    "beszel",
    "music",
    "wallpapers",
    "github",
    "feeds",
    "sdlc",
    "agent-local",
    "agent-coding",
    "zot",
)

#: Datasets deliberately in no unit. The state root itself is a container:
#: each service's directory is restored by its unit. Cache is a lifecycle root
#: and never a backup root.
DATASET_UNRESTORED: tuple[str, ...] = ("state", "state/warpgate")

#: Plain directories inside the state root, re-created by init-zpool after the
#: dataset is mounted because tmpfiles runs before the pool in boot.
STATE_PLAIN_DIRS: tuple[str, ...] = ("/var/lib/state/syncthing/versions",)

#: The two real dataset roots and where each appears inside a Restic snapshot.
SNAPSHOT_ROOTS: tuple[tuple[str, str], ...] = (("/var/srv", "/"), ("/var/lib", "/lib"))

#: Lifecycle datasets in creation order: direct children of the pool.
LIFECYCLE_ORDER: tuple[str, ...] = ("raw", "state", "cache")
LIFECYCLE_MOUNT: dict[str, str] = {
    "raw": "/var/srv",
    "state": "/var/lib/state",
    "cache": "/var/lib/cache",
}
LIFECYCLE_CLASS: dict[str, str] = {"raw": "raw", "state": "state", "cache": "cache"}
LIFECYCLE_PARENT: dict[str, str] = {}
LIFECYCLE_READY: tuple[str, ...] = ("cache",)

#: What a path is for. The longest matching root wins.
PATH_CLASS: dict[str, str] = {
    "/var/srv": "raw",
    "/var/lib/state": "state",
    "/var/lib/cache": "cache",
}

#: Raw paths an application may write user-facing content into; every other
#: raw path is immutable. State is mutable; cache is rebuildable.
PATH_MUTABILITY: dict[str, str] = {
    "/var/srv/files": "user-mutable",
    "/var/srv/photos": "user-mutable",
    "/var/srv/books": "user-mutable",
    "/var/srv/email": "user-mutable",
    "/var/srv/calendar": "user-mutable",
    "/var/srv/finance": "user-mutable",
    "/var/srv/history": "user-mutable",
    "/var/srv/sdlc": "user-mutable",
    "/var/srv/github": "user-mutable",
}

PATH_OWNER: dict[str, str] = {
    "/var/srv": "smores:smores",
    "/var/srv/github": "smores:smores",
    "/var/srv/wallpapers": "smores:smores",
    # The cache root is shared; paths stay root-owned and traversable.
    "/var/lib/cache": "root:root",
    "/var/lib/cache/agent": "root:root",
    "/var/lib/cache/immich": "root:root",
    # The local mise build cache belongs to the nonroot uid/gid 65532.
    "/var/lib/cache/mbx-cache": "65532:65532",
}
PATH_MODE: dict[str, str] = {
    "/var/srv": "0751",
    "/var/lib/cache": "0755",
    "/var/lib/cache/agent": "0755",
    "/var/lib/cache/immich": "0755",
    "/var/lib/cache/mbx-cache": "0750",
}
PATH_OWNER_DEFAULT = "1000:1000"
PATH_MODE_DEFAULT = "0750"

#: Project quotas on directories, not datasets. The values bound what ZFS
#: accounts to the path's project.
PROJECT_QUOTA: dict[str, str] = {
    "/var/srv/github": "50G",
    "/var/lib/cache/immich/media": "100G",
    "/var/lib/cache/mbx-cache": "50G",
}

#: Stable ZFS project ids for the directories that carry a project quota. 7002
#: stays retired with the removed apps tenant.
PROJECT_ID: dict[str, str] = {
    "/var/lib/cache/immich/media": "7001",
    "/var/lib/cache/mbx-cache": "7003",
    "/var/srv/github": "7010",
}

#: The rebuildable cache trees the units mount, keyed by tree name.
CACHE_TARGET_PATH: dict[str, str] = {
    "model": "/var/lib/cache/agent/model",
    "immich-media": "/var/lib/cache/immich/media",
    "valkey": "/var/lib/cache/immich/valkey",
    "ml-cache": "/var/lib/cache/immich/ml-cache",
}

#: Where each operative dataset's contents land (migration map).
DATASET_TARGET_PATH: dict[str, str] = {
    **DATASET_MOUNT,
}

#: The only roots a backup may walk. Cache is a lifecycle root on purpose, not
#: a backup root.
BACKUP_ROOTS: tuple[str, ...] = ("/var/srv", "/var/lib/state")
CACHE_ROOTS: tuple[str, ...] = ("/var/lib/cache",)

#: The stable paths a run snapshot exposes to a service. Cache has no entry
#: because it is never staged.
LIFECYCLE_SNAPSHOT_ROOTS: tuple[tuple[str, str], ...] = (
    ("/raw", "/var/srv"),
    ("/state", "/var/lib/state"),
)

#: Services in backup order, each backed up independently per repository.
SERVICES: tuple[str, ...] = UNITS
SERVICE_PATHS: dict[str, str] = {
    "files": "/raw/files /state/syncthing",
    "photos": "/raw/photos /state/immich",
    "books": "/raw/books /state/opdshelf",
    "beszel": "/state/beszel",
    "music": "/raw/music /state/navidrome /state/beets",
    "wallpapers": "/raw/wallpapers",
    "github": "/raw/github",
    "feeds": "/raw/email /raw/calendar /raw/finance /raw/history /state/agent/feeds",
    "sdlc": "/raw/sdlc",
    "agent-local": "/state/agent/local",
    "agent-coding": "/state/agent/coding",
    "zot": "/state/zot",
}
SERVICE_HOOK: dict[str, str] = {
    "photos": "/var/lib/materia/scripts/immich-dump.sh",
}
SERVICE_CADENCE: dict[str, str] = {
    "music": "daily",
    "github": "daily",
}
SERVICE_CADENCE_DEFAULT = "hourly"


def contains_path(path: str, root: str) -> bool:
    """True when ``path`` is ``root`` or sits beneath it."""
    return path == root or path.startswith(root + "/")


def path_canonical(path: str) -> str:
    """`/srv` is the same tree as `/var/srv`; canonicalise the alias."""
    if path == "/srv" or path.startswith("/srv/"):
        return "/var/srv" + path[len("/srv") :]
    return path


def _find_files(
    paths: Sequence[str],
    *,
    recursive: bool,
    pattern: str | None = None,
    maxdepth: int | None = None,
) -> list[str]:
    """The regular files `find` would print for the arguments, sorted."""
    found: list[str] = []

    def wanted(path: str) -> bool:
        return pattern is None or fnmatch.fnmatchcase(os.path.basename(path), pattern)

    def regular(path: str) -> bool:
        try:
            return stat.S_ISREG(os.lstat(path).st_mode)
        except OSError:
            return False

    for argument in paths:
        if os.path.isdir(argument):
            if maxdepth == 1 and not recursive:
                try:
                    entries = list(os.scandir(argument))
                except OSError:
                    continue
                for entry in entries:
                    if entry.is_file(follow_symlinks=False) and wanted(entry.path):
                        found.append(entry.path)
            else:
                for root, _dirs, names in os.walk(argument):
                    for name in names:
                        full = os.path.join(root, name)
                        if regular(full) and wanted(full):
                            found.append(full)
        elif regular(argument) and wanted(argument):
            found.append(argument)
    found.sort()
    return found


def unit_logical_lines(path: str) -> list[str]:
    """One logical systemd line per output line: continuations joined."""
    lines: list[str] = []
    buffer = ""
    with open(path, encoding="utf-8", errors="replace") as stream:
        for raw_line in stream:
            line = raw_line.removesuffix("\n").lstrip()
            if line.startswith("#") or line.startswith(";"):
                continue
            if line.endswith("\\"):
                buffer += line[:-1] + " "
                continue
            lines.append(buffer + line)
            buffer = ""
    if buffer:
        lines.append(buffer)
    return lines


def podman_volume_specs(command_line: str) -> list[tuple[str, str]]:
    """The volume flags a podman command line carries, as `(flag, spec)`."""
    line = command_line.replace("--volume=", "--volume ")
    line = line.replace("--mount=", "--mount ")
    line = line.replace("-v=", "-v ")
    args = line.split()
    specs: list[tuple[str, str]] = []
    index = 0
    while index < len(args):
        flag = args[index]
        if flag in {"--volume", "-v", "--mount"} and index + 1 < len(args):
            specs.append((flag, args[index + 1]))
            index += 2
            continue
        index += 1
    return specs


_VOLUME_GREP = re.compile(r"""--volume[= ]+"?[^"' )\n]+"?""")


class StorageTable:
    """The storage table with the test/host root overrides applied."""

    def __init__(
        self,
        *,
        mount_root: str = "",
        home_root: str = HOME_STATE_ROOT_DEFAULT,
        capture_root: str = HOME_STATE_CAPTURE_ROOT_DEFAULT,
        dataset_order: Sequence[str] | None = None,
        dataset_mount: Mapping[str, str] | None = None,
    ) -> None:
        self.mount_root = mount_root
        self.home_root = home_root
        self.capture_root = capture_root
        self.dataset_order: tuple[str, ...] = (
            tuple(dataset_order) if dataset_order is not None else DATASET_ORDER
        )
        self.dataset_mount: dict[str, str] = (
            dict(dataset_mount) if dataset_mount is not None else dict(DATASET_MOUNT)
        )

    @classmethod
    def from_env(cls) -> StorageTable:
        return cls(
            mount_root=os.environ.get("STORAGE_MOUNT_ROOT", ""),
            home_root=os.environ.get("HOME_STATE_ROOT") or HOME_STATE_ROOT_DEFAULT,
            capture_root=os.environ.get("HOME_STATE_CAPTURE_ROOT")
            or HOME_STATE_CAPTURE_ROOT_DEFAULT,
        )

    # -- dataset identity and mounts -------------------------------------
    def dataset_root_for(self, key: str) -> str:
        return DATASET_ROOT.get(key, key)

    def dataset_name(self, key: str) -> str:
        return f"{POOL}/{self.dataset_root_for(key)}"

    def dataset_root_name(self, key: str) -> str:
        return self.dataset_name(self.dataset_root_for(key))

    def mountpoint_for(self, key: str) -> str:
        if key not in self.dataset_mount:
            raise KeyError(f"unknown dataset key: {key}")
        return self.mount_root + self.dataset_mount[key]

    def mountpoint_real(self, key: str) -> str:
        if key not in self.dataset_mount:
            raise KeyError(f"unknown dataset key: {key}")
        return self.dataset_mount[key]

    def lifecycle_mountpoint(self, key: str) -> str:
        if key not in LIFECYCLE_MOUNT:
            raise KeyError(f"unknown lifecycle dataset: {key}")
        return self.mount_root + LIFECYCLE_MOUNT[key]

    def dataset_root_mountpoint(self, key: str) -> str:
        if key in LIFECYCLE_MOUNT:
            return self.lifecycle_mountpoint(key)
        return self.mountpoint_for(key)

    def dataset_mount_for(self, key: str) -> str:
        return self.dataset_root_mountpoint(self.dataset_root_for(key))

    def dataset_relative_for(self, key: str) -> str:
        path = self.mountpoint_real(key)
        root = self.dataset_mount_for(key)
        if self.mount_root:
            root = root.removeprefix(self.mount_root)
        if path == root:
            return ""
        if path.startswith(root + "/"):
            return path[len(root) + 1 :]
        return path

    def mountpoint_aliases(self, key: str) -> tuple[str, ...]:
        mountpoint = self.mountpoint_for(key)
        aliases = [mountpoint]
        if "/var/srv/" in mountpoint:
            aliases.append(mountpoint.replace("/var/srv", "/srv", 1))
        return tuple(aliases)

    def dataset_for_path(self, path: str) -> str | None:
        best = ""
        found: str | None = None
        for key in self.dataset_order:
            try:
                aliases = self.mountpoint_aliases(key)
            except KeyError:
                continue
            for alias in aliases:
                if not contains_path(path, alias):
                    continue
                if not best or len(alias) > len(best):
                    best = alias
                    found = key
        return found

    def dataset_owner_for(self, key: str) -> str:
        if key in LIFECYCLE_MOUNT:
            return self.path_owner_for(LIFECYCLE_MOUNT[key])
        return DATASET_ROOT_OWNER.get(key, DATASET_ROOT_OWNER_DEFAULT)

    def dataset_mode_for(self, key: str) -> str:
        if key in LIFECYCLE_MOUNT:
            return self.path_mode_for(LIFECYCLE_MOUNT[key])
        return DATASET_ROOT_MODE.get(key, DATASET_ROOT_MODE_DEFAULT)

    def dataset_acl_for(self, key: str) -> str:
        return DATASET_ROOT_ACL.get(key, "")

    def dataset_acl_default_for(self, key: str) -> str:
        return DATASET_ROOT_ACL_DEFAULT.get(key, "")

    def dataset_mutability_for(self, key: str) -> str:
        return DATASET_MUTABILITY.get(key, DATASET_MUTABILITY_DEFAULT)

    def dataset_target_for(self, key: str) -> str | None:
        return DATASET_TARGET_PATH.get(key)

    def cache_target_for(self, target: str) -> str | None:
        return CACHE_TARGET_PATH.get(target)

    # -- ACLs, path classes, ownership and quotas ------------------------
    def path_acl_for(self, path: str) -> str:
        canonical = path_canonical(path)
        if canonical in PATH_ACL:
            return PATH_ACL[canonical]
        key = self.dataset_for_path(canonical)
        if key is None:
            return ""
        return self.dataset_acl_for(key)

    def path_acl_default_for(self, path: str) -> str:
        canonical = path_canonical(path)
        if canonical in PATH_ACL_DEFAULT:
            return PATH_ACL_DEFAULT[canonical]
        key = self.dataset_for_path(canonical)
        if key is None:
            return ""
        return self.dataset_acl_default_for(key)

    def path_class_for(self, path: str) -> str | None:
        canonical = path_canonical(path)
        best = ""
        found: str | None = None
        for root, class_name in PATH_CLASS.items():
            if not contains_path(canonical, root):
                continue
            if not best or len(root) > len(best):
                best = root
                found = class_name
        return found

    def path_mutability_for(self, path: str) -> str | None:
        canonical = path_canonical(path)
        class_name = self.path_class_for(canonical)
        if class_name == "raw":
            best = ""
            found = "immutable"
            for root, mutability in PATH_MUTABILITY.items():
                if not contains_path(canonical, root):
                    continue
                if not best or len(root) > len(best):
                    best = root
                    found = mutability
            return found
        if class_name == "state":
            return "mutable"
        if class_name == "cache":
            return "rebuildable"
        return None

    def path_owner_for(self, path: str) -> str:
        return PATH_OWNER.get(path_canonical(path), PATH_OWNER_DEFAULT)

    def path_mode_for(self, path: str) -> str:
        return PATH_MODE.get(path_canonical(path), PATH_MODE_DEFAULT)

    def project_quota_for(self, path: str) -> str:
        return PROJECT_QUOTA.get(path_canonical(path), "")

    def project_id_for(self, path: str) -> str:
        return PROJECT_ID.get(path_canonical(path), "")

    def path_backed_up(self, path: str) -> bool:
        class_name = self.path_class_for(path)
        return class_name is not None and class_name != "cache"

    # -- readiness, staging and snapshots --------------------------------
    def dataset_stage_path(self, key: str) -> str | None:
        try:
            mountpoint = self.mountpoint_real(key)
        except KeyError:
            return None
        for real, snapshot in SNAPSHOT_ROOTS:
            if mountpoint.startswith(real + "/"):
                rest = mountpoint[len(real) + 1 :]
                return f"{snapshot.rstrip('/')}/{rest}"
        return None

    def dataset_for_stage_path(self, path: str) -> str | None:
        for key in self.dataset_order:
            if self.dataset_stage_path(key) == path:
                return key
        return None

    def readiness_instance(self, key: str) -> str:
        root = self.dataset_root_for(key)
        if root == "raw":
            return key.replace("/", "-")
        if root == "state":
            return "state"
        return root.replace("/", "-")

    def is_lifecycle_ready(self, key: str) -> bool:
        return key in LIFECYCLE_READY

    def readiness_mountpoint(self, key: str) -> str | None:
        if key in self.dataset_mount:
            return self.mountpoint_for(key)
        if self.is_lifecycle_ready(key):
            return self.lifecycle_mountpoint(key)
        return None

    def readiness_key(self, instance: str) -> str | None:
        if self.is_lifecycle_ready(instance):
            return instance
        for key in (*self.dataset_order, *DATASET_ROOTS):
            if self.readiness_instance(key) == instance:
                return key
        return None

    def snapshot_path_live(self, path: str) -> str | None:
        for prefix, live in LIFECYCLE_SNAPSHOT_ROOTS:
            if contains_path(path, prefix):
                return live + path[len(prefix) :]
        return None

    def lifecycle_plan(self) -> list[str]:
        return [
            f"{self.dataset_name(key)} {self.lifecycle_mountpoint(key)} {LIFECYCLE_CLASS[key]}"
            for key in LIFECYCLE_ORDER
        ]

    # -- services --------------------------------------------------------
    def service_paths_for(self, service: str) -> tuple[str, ...]:
        if service not in SERVICE_PATHS:
            raise KeyError(f"unknown service: {service}")
        return tuple(SERVICE_PATHS[service].split())

    def service_hook_for(self, service: str) -> str:
        return SERVICE_HOOK.get(service, "")

    def service_cadence_for(self, service: str) -> str:
        return SERVICE_CADENCE.get(service, SERVICE_CADENCE_DEFAULT)

    def service_plan(self) -> list[str]:
        lines: list[str] = []
        for service in SERVICES:
            parts = [service, self.service_cadence_for(service), *self.service_paths_for(service)]
            hook = self.service_hook_for(service)
            if hook:
                parts.append(hook)
            lines.append(" ".join(parts))
        return lines

    # -- home state ------------------------------------------------------
    def home_state_rows(self) -> dict[str, tuple[str, str]]:
        rows: dict[str, tuple[str, str]] = {}
        for row, value in HOME_STATE.items():
            bound, capture = value.split(" ", 1)
            if self.home_root != HOME_STATE_ROOT_DEFAULT:
                row = self.home_root + row[len(HOME_STATE_ROOT_DEFAULT) :]
            if self.capture_root != HOME_STATE_CAPTURE_ROOT_DEFAULT:
                capture = self.capture_root + capture[len(HOME_STATE_CAPTURE_ROOT_DEFAULT) :]
            rows[row] = (bound, capture)
        return rows

    def home_state_sources(self) -> tuple[str, ...]:
        return tuple(self.home_state_rows())

    def home_state_row_for(self, path: str) -> tuple[str, str, str] | None:
        canonical = path_canonical(path)
        best = ""
        found: tuple[str, str, str] | None = None
        for row, (bound, capture) in self.home_state_rows().items():
            if not contains_path(canonical, row):
                continue
            if not best or len(row) > len(best):
                best = row
                found = (row, bound, capture)
        return found

    def home_state_bound_for(self, path: str) -> str | None:
        row = self.home_state_row_for(path)
        return row[1] if row else None

    def home_state_capture_for(self, path: str) -> str | None:
        row = self.home_state_row_for(path)
        return row[2] if row else None

    def home_state_covered_by(self, directory: str) -> bool:
        canonical = path_canonical(directory)
        for row in self.home_state_rows():
            if contains_path(row, canonical):
                return True
        return False

    def home_state_refusal(self, path: str) -> str:
        canonical = path_canonical(path)
        refusals = (
            (f"{self.home_root}/.local/bin", "derived from the toolchain, not operator state"),
            (
                f"{self.home_root}/.local/share/mise",
                "derived from the toolchain, not operator state",
            ),
            (
                f"{self.home_root}/.ssh",
                "out of scope: an ssh decision, neither captured nor restored",
            ),
            (
                f"{self.home_root}/Repos",
                "out of scope: the clone root is remote-backed, not session state",
            ),
            (
                f"{self.home_root}/Sync",
                "out of scope: the file plane is not in the account on this host",
            ),
        )
        for root, reason in refusals:
            if contains_path(canonical, root):
                return reason
        try:
            proc = subprocess.run(
                ["readlink", "-f", "--", path],
                check=False,
                capture_output=True,
                text=True,
            )
            target = proc.stdout.rstrip("\n") if proc.returncode == 0 else ""
        except OSError:
            target = ""
        if contains_path(target, "/var/srv/files"):
            return "a symlink into raw/files, which is already backed up"
        return ""

    @staticmethod
    def home_state_bytes(size: str) -> int:
        if size == "":
            raise ValueError("empty size")
        if size.isdigit():
            return int(size)
        unit = size[-1]
        number = size[:-1]
        if not number.isdigit():
            raise ValueError(f"invalid size: {size}")
        factors = {"K": 1024, "M": 1024**2, "G": 1024**3, "T": 1024**4}
        if unit not in factors:
            raise ValueError(f"invalid size: {size}")
        return int(number) * factors[unit]

    def home_state_finding(self, path: str, size: str | None = None) -> str:
        canonical = path_canonical(path)
        if not contains_path(canonical, self.home_root):
            return ""
        row = self.home_state_row_for(canonical)
        if row is None:
            refusal = self.home_state_refusal(path)
            return f"{canonical} is {refusal or 'not a declared home_state path'}"
        if size is None or size == "":
            return ""
        _row, bound, _capture = row
        if self.home_state_bytes(size) > self.home_state_bytes(bound):
            return f"{canonical} is {size}, over its {bound} bound"
        return ""

    # -- write paths -----------------------------------------------------
    def host_write_root_for(self, path: str) -> str | None:
        canonical = path_canonical(path)
        best = ""
        found: str | None = None
        for root, class_name in HOST_WRITE_ROOTS.items():
            if not contains_path(canonical, root):
                continue
            if not best or len(root) > len(best):
                best = root
                found = class_name
        return found

    def host_write_allowance_for(self, path: str) -> str | None:
        canonical = path_canonical(path)
        best = ""
        found: str | None = None
        for root, class_name in HOST_WRITE_ALLOWANCE.items():
            if not contains_path(canonical, root):
                continue
            if not best or len(root) > len(best):
                best = root
                found = class_name
        return found

    def host_write_allowed(self, path: str) -> bool:
        canonical = path_canonical(path)
        if contains_path(canonical, HOME_ROOT):
            return True
        if self.host_write_root_for(canonical) is not None:
            return True
        if self.host_write_allowance_for(canonical) is not None:
            return True
        if self.dataset_for_path(canonical) is not None:
            return True
        for root in LIFECYCLE_ORDER:
            mount = self.dataset_root_mountpoint(root)
            if canonical == mount:
                return True
            if LIFECYCLE_CLASS.get(root) == "cache" and contains_path(canonical, mount):
                return True
        return False

    def write_path_finding(self, path: str) -> str:
        canonical = path_canonical(path)
        if self.host_write_allowed(canonical):
            return ""
        return f"{canonical} is not a declared write root"

    def dataset_volume_finding(self, line: str) -> str:
        line = line.rstrip()
        source = line.removeprefix("Volume=")
        source = source.split(":", 1)[0]
        options = line.rsplit(":", 1)[1] if line.count(":") >= 2 else ""
        if (
            "//" in source
            or "/./" in source
            or "/../" in source
            or source.endswith("/.")
            or source.endswith("/..")
        ):
            return "the source path is not clean"
        key = self.dataset_for_path(source)
        if key is None:
            if (
                source == "/srv"
                or source.startswith("/srv/")
                or source == "/var/srv"
                or source.startswith("/var/srv/")
            ):
                return "no dataset row covers it"
            return ""
        if key == "state" or key.startswith("state/"):
            return ""
        if self.dataset_mutability_for(key) == "user-mutable":
            return ""
        if ",ro," in f",{options},":
            return ""
        return f"{key} is immutable"

    def dataset_volume_allowed(self, line: str) -> bool:
        return self.dataset_volume_finding(line) == ""

    def volume_host_source(self, spec: str, kind: str = "--volume") -> str | None:
        spec = spec.replace('"', "").replace("'", "")
        if kind == "--mount":
            mount_type = ""
            source = ""
            read_only = False
            for field in spec.split(","):
                if field.startswith("type="):
                    mount_type = field[len("type=") :]
                elif field.startswith("source=") or field.startswith("src="):
                    source = field.split("=", 1)[1]
                elif (
                    field in {"ro", "readonly"}
                    or field.startswith("ro=")
                    or field.startswith("readonly=")
                ):
                    read_only = True
            if mount_type == "bind" and not read_only and source.startswith("/"):
                return source
            return None
        if ":" not in spec:
            return None
        source = spec.split(":", 1)[0]
        options = spec.rsplit(":", 1)[1]
        if not source.startswith("/"):
            return None
        if ",ro," in f",{options}," or ",readonly," in f",{options},":
            return None
        return source

    def unit_write_findings(self, directories: Sequence[str]) -> list[str]:
        findings: list[str] = []
        for file in _find_files(directories, recursive=True):
            for line in unit_logical_lines(file):
                if line.startswith("Volume="):
                    path = self.volume_host_source(line[len("Volume=") :])
                    if path:
                        finding = self.write_path_finding(path)
                        if finding:
                            findings.append(f"{file}: {line}: {finding}")
                elif line.startswith("ReadWritePaths="):
                    for value in line[len("ReadWritePaths=") :].split():
                        value = value.removeprefix("-")
                        if not value.startswith("/"):
                            continue
                        finding = self.write_path_finding(value)
                        if finding:
                            findings.append(f"{file}: {line}: {finding}")
                elif line.startswith(("StateDirectory=", "CacheDirectory=")):
                    directive, _, values = line.partition("=")
                    for value in values.split():
                        value = value.removeprefix("-")
                        value = value.split(":", 1)[0]
                        if directive == "StateDirectory":
                            path = f"/var/lib/{value}"
                        else:
                            path = f"/var/cache/{value}"
                        if value.startswith("/"):
                            path = value
                        finding = self.write_path_finding(path)
                        if finding:
                            findings.append(f"{file}: {line}: {finding}")
                elif line.startswith("WorkingDirectory="):
                    path = line[len("WorkingDirectory=") :].removeprefix("-")
                    if not path.startswith("/"):
                        continue
                    finding = self.write_path_finding(path)
                    if finding:
                        findings.append(f"{file}: {line}: {finding}")
                elif line.startswith("PodmanArgs="):
                    for flag, spec in podman_volume_specs(line[len("PodmanArgs=") :]):
                        path = self.volume_host_source(spec, flag)
                        if not path:
                            continue
                        finding = self.write_path_finding(path)
                        if finding:
                            findings.append(f"{file}: {line}: {finding}")
                elif line.startswith(("ExecStart=", "ExecStartPre=", "ExecStartPost=")):
                    if "podman" not in line:
                        continue
                    for flag, spec in podman_volume_specs(line):
                        path = self.volume_host_source(spec, flag)
                        if not path:
                            continue
                        finding = self.write_path_finding(path)
                        if finding:
                            findings.append(f"{file}: {line}: {finding}")
        return findings

    def script_write_findings(self, directories: Sequence[str]) -> list[str]:
        findings: list[str] = []
        for directory in directories:
            for file in _find_files([directory], recursive=False, pattern="*.sh", maxdepth=1):
                try:
                    with open(file, encoding="utf-8", errors="replace") as stream:
                        text = stream.read()
                except OSError:
                    continue
                for match in _VOLUME_GREP.finditer(text):
                    spec = match.group(0).removeprefix("--volume")
                    if spec.startswith("="):
                        spec = spec[1:]
                    if spec.startswith(" "):
                        spec = spec[1:]
                    path = self.volume_host_source(spec)
                    if not path:
                        continue
                    if not self.host_write_allowed(path):
                        findings.append(
                            f"{file}: --volume {spec}: {path_canonical(path)} "
                            "is not a declared write root"
                        )
                        continue
                    key = self.dataset_for_path(path)
                    if key is None:
                        continue
                    if key == "state" or key.startswith("state/"):
                        continue
                    if self.dataset_mutability_for(key) == "user-mutable":
                        continue
                    findings.append(f"{file}: --volume {spec}: {key} is immutable")
        return findings

    def dataset_mount_findings(self, directory: str) -> list[str]:
        findings: list[str] = []
        for quadlet in _find_files([directory], recursive=False, pattern="*.container", maxdepth=1):
            try:
                with open(quadlet, encoding="utf-8", errors="replace") as stream:
                    lines = [raw.removesuffix("\n") for raw in stream]
            except OSError:
                continue
            for line in lines:
                if line.startswith("PodmanArgs="):
                    args = line[len("PodmanArgs=") :]
                    if re.search(
                        r"(?:^|\s)--(?:mount|volume)(?:=|\s)|(?:^|\s)-v(?:\s|=)",
                        args,
                    ):
                        findings.append(f"{quadlet}: {line}: volumes must use Volume=")
                    continue
                if not line.startswith("Volume="):
                    continue
                finding = self.dataset_volume_finding(line)
                if finding:
                    findings.append(f"{quadlet}: {line}: {finding}")
        return findings

    # -- table accessors for the CLI ------------------------------------
    def array_table(self, name: str) -> tuple[str, ...] | None:
        arrays: dict[str, tuple[str, ...]] = {
            "dataset_parents": DATASET_PARENTS,
            "dataset_order": self.dataset_order,
            "dataset_roots": DATASET_ROOTS,
            "raw_merge_order": RAW_MERGE_ORDER,
            "lifecycle_order": LIFECYCLE_ORDER,
            "lifecycle_ready": LIFECYCLE_READY,
            "units": UNITS,
            "dataset_unrestored": DATASET_UNRESTORED,
            "state_plain_dirs": STATE_PLAIN_DIRS,
            "snapshot_roots": tuple(f"{real}:{snapshot}" for real, snapshot in SNAPSHOT_ROOTS),
            "backup_roots": BACKUP_ROOTS,
            "cache_roots": CACHE_ROOTS,
            "lifecycle_snapshot_roots": tuple(
                f"{prefix}:{live}" for prefix, live in LIFECYCLE_SNAPSHOT_ROOTS
            ),
            "services": SERVICES,
        }
        return arrays.get(name)

    def mapping_table(self, name: str) -> Mapping[str, Any] | None:
        mappings: dict[str, Mapping[str, Any]] = {
            "dataset_mount": {key: self.mountpoint_for(key) for key in self.dataset_mount},
            "dataset_root": DATASET_ROOT,
            "dataset_quota": DATASET_QUOTA,
            "dataset_root_owner": DATASET_ROOT_OWNER,
            "dataset_root_mode": DATASET_ROOT_MODE,
            "dataset_mutability": DATASET_MUTABILITY,
            "dataset_root_acl": DATASET_ROOT_ACL,
            "dataset_root_acl_default": DATASET_ROOT_ACL_DEFAULT,
            "path_acl": PATH_ACL,
            "path_acl_default": PATH_ACL_DEFAULT,
            "home_state": {
                row: f"{bound} {capture}"
                for row, (bound, capture) in self.home_state_rows().items()
            },
            "host_write_roots": HOST_WRITE_ROOTS,
            "host_write_allowance": HOST_WRITE_ALLOWANCE,
            "lifecycle_mount": {key: self.lifecycle_mountpoint(key) for key in LIFECYCLE_ORDER},
            "lifecycle_class": LIFECYCLE_CLASS,
            "lifecycle_parent": LIFECYCLE_PARENT,
            "path_class": PATH_CLASS,
            "path_mutability": PATH_MUTABILITY,
            "path_owner": PATH_OWNER,
            "path_mode": PATH_MODE,
            "project_quota": PROJECT_QUOTA,
            "project_id": PROJECT_ID,
            "cache_target_path": CACHE_TARGET_PATH,
            "dataset_target_path": DATASET_TARGET_PATH,
            "service_paths": SERVICE_PATHS,
            "service_hook": SERVICE_HOOK,
            "service_cadence": SERVICE_CADENCE,
        }
        return mappings.get(name)


class _UsageError(Exception):
    pass


class _QueryFailure(Exception):
    pass


def _scalar_queries() -> dict[str, Callable[[StorageTable, str], str | None]]:
    return {
        "dataset_root_for": lambda t, a: t.dataset_root_for(a),
        "dataset_name": lambda t, a: t.dataset_name(a),
        "dataset_root_name": lambda t, a: t.dataset_root_name(a),
        "mountpoint_for": lambda t, a: t.mountpoint_for(a),
        "mountpoint_real": lambda t, a: t.mountpoint_real(a),
        "lifecycle_mountpoint": lambda t, a: t.lifecycle_mountpoint(a),
        "dataset_root_mountpoint": lambda t, a: t.dataset_root_mountpoint(a),
        "dataset_mount_for": lambda t, a: t.dataset_mount_for(a),
        "dataset_relative_for": lambda t, a: t.dataset_relative_for(a),
        "dataset_owner_for": lambda t, a: t.dataset_owner_for(a),
        "dataset_mode_for": lambda t, a: t.dataset_mode_for(a),
        "dataset_acl_for": lambda t, a: t.dataset_acl_for(a),
        "dataset_acl_default_for": lambda t, a: t.dataset_acl_default_for(a),
        "dataset_mutability_for": lambda t, a: t.dataset_mutability_for(a),
        "dataset_target_for": lambda t, a: t.dataset_target_for(a),
        "cache_target_for": lambda t, a: t.cache_target_for(a),
        "dataset_for_path": lambda t, a: t.dataset_for_path(a),
        "path_canonical": lambda t, a: path_canonical(a),
        "path_class_for": lambda t, a: t.path_class_for(a),
        "path_mutability_for": lambda t, a: t.path_mutability_for(a),
        "path_owner_for": lambda t, a: t.path_owner_for(a),
        "path_mode_for": lambda t, a: t.path_mode_for(a),
        "path_acl_for": lambda t, a: t.path_acl_for(a),
        "path_acl_default_for": lambda t, a: t.path_acl_default_for(a),
        "project_quota_for": lambda t, a: t.project_quota_for(a),
        "project_id_for": lambda t, a: t.project_id_for(a),
        "dataset_stage_path": lambda t, a: t.dataset_stage_path(a),
        "dataset_for_stage_path": lambda t, a: t.dataset_for_stage_path(a),
        "readiness_instance": lambda t, a: t.readiness_instance(a),
        "readiness_key": lambda t, a: t.readiness_key(a),
        "readiness_mountpoint": lambda t, a: t.readiness_mountpoint(a),
        "snapshot_path_live": lambda t, a: t.snapshot_path_live(a),
        "service_hook_for": lambda t, a: t.service_hook_for(a),
        "service_cadence_for": lambda t, a: t.service_cadence_for(a),
        "host_write_root_for": lambda t, a: t.host_write_root_for(a),
        "host_write_allowance_for": lambda t, a: t.host_write_allowance_for(a),
        "write_path_finding": lambda t, a: t.write_path_finding(a),
        "dataset_volume_finding": lambda t, a: t.dataset_volume_finding(a),
        "volume_host_source": lambda t, a: t.volume_host_source(a),
        "home_state_bound_for": lambda t, a: t.home_state_bound_for(a),
        "home_state_capture_for": lambda t, a: t.home_state_capture_for(a),
        "home_state_refusal": lambda t, a: t.home_state_refusal(a),
    }


def _lines_queries() -> dict[str, Callable[[StorageTable, str], tuple[str, ...] | None]]:
    return {
        "mountpoint_aliases": lambda t, a: t.mountpoint_aliases(a),
        "service_paths_for": lambda t, a: t.service_paths_for(a),
    }


def _emit(value: str | None) -> int:
    if value is None:
        return 1
    if value != "":
        print(value)
    return 0


def _emit_lines(lines: Iterable[str] | None) -> int:
    if lines is None:
        return 1
    for line in lines:
        print(line)
    return 0


def _require_args(args: Sequence[str], count: int) -> list[str]:
    if len(args) != count:
        raise _UsageError
    return list(args)


def _run_query(table: StorageTable, query: str, args: list[str]) -> int:
    zero_values: dict[str, Callable[[], str]] = {
        "pool": lambda: POOL,
        "dataset_acl_mode": lambda: DATASET_ACL_MODE,
        "home_state_root": lambda: table.home_root,
        "home_state_capture_root": lambda: table.capture_root,
    }
    if query in zero_values:
        _require_args(args, 0)
        return _emit(zero_values[query]())

    zero_lines: dict[str, Callable[[], Iterable[str]]] = {
        "lifecycle_plan": table.lifecycle_plan,
        "service_plan": table.service_plan,
        "home_state_sources": table.home_state_sources,
    }
    if query in zero_lines:
        _require_args(args, 0)
        return _emit_lines(zero_lines[query]())

    scalar = _scalar_queries()
    if query in scalar:
        (argument,) = _require_args(args, 1)
        try:
            return _emit(scalar[query](table, argument))
        except (KeyError, ValueError):
            return 1

    lines_query = _lines_queries()
    if query in lines_query:
        (argument,) = _require_args(args, 1)
        try:
            return _emit_lines(lines_query[query](table, argument))
        except (KeyError, ValueError):
            return 1

    if query == "lifecycle_is_ready" or query == "is_lifecycle_ready":
        (argument,) = _require_args(args, 1)
        return 0 if table.is_lifecycle_ready(argument) else 1
    if query == "path_backed_up":
        (argument,) = _require_args(args, 1)
        return 0 if table.path_backed_up(argument) else 1
    if query == "host_write_allowed":
        (argument,) = _require_args(args, 1)
        return 0 if table.host_write_allowed(argument) else 1
    if query == "dataset_volume_allowed":
        (argument,) = _require_args(args, 1)
        return 0 if table.dataset_volume_allowed(argument) else 1
    if query == "home_state_covered_by":
        (argument,) = _require_args(args, 1)
        return 0 if table.home_state_covered_by(argument) else 1
    if query == "home_state_bytes":
        (argument,) = _require_args(args, 1)
        try:
            print(table.home_state_bytes(argument))
        except ValueError:
            return 1
        return 0
    if query == "home_state_row_for":
        (argument,) = _require_args(args, 1)
        row = table.home_state_row_for(argument)
        if row is None:
            return 1
        print(f"{row[0]}\t{row[1]} {row[2]}")
        return 0
    if query == "home_state_finding":
        if len(args) not in (1, 2):
            raise _UsageError
        path = args[0]
        size = args[1] if len(args) == 2 else None
        try:
            return _emit(table.home_state_finding(path, size))
        except ValueError:
            return 1
    if query == "dataset_mount_findings":
        (directory,) = _require_args(args, 1)
        return _emit_lines(table.dataset_mount_findings(directory))
    if query == "unit_write_findings":
        if not args:
            raise _UsageError
        return _emit_lines(table.unit_write_findings(args))
    if query == "script_write_findings":
        if not args:
            raise _UsageError
        return _emit_lines(table.script_write_findings(args))
    if query == "array":
        (name,) = _require_args(args, 1)
        return _emit_lines(table.array_table(name))
    if query == "keys":
        (name,) = _require_args(args, 1)
        mapping = table.mapping_table(name)
        if mapping is None:
            raise _QueryFailure
        return _emit_lines(mapping.keys())
    if query == "get":
        if len(args) != 2:
            raise _UsageError
        name, key = args
        mapping = table.mapping_table(name)
        if mapping is None:
            raise _QueryFailure
        value = mapping.get(key, "")
        return _emit(str(value))
    if query == "unit_logical_lines":
        (path,) = _require_args(args, 1)
        try:
            return _emit_lines(unit_logical_lines(path))
        except OSError:
            return 1
    if query == "podman_volume_specs":
        (line,) = _require_args(args, 1)
        return _emit_lines(f"{flag}\t{spec}" for flag, spec in podman_volume_specs(line))
    raise _QueryFailure


def storage_layout_command(args: list[str]) -> int:
    if not args:
        print("usage: homelab-tooling storage-layout <query> [args...]", file=sys.stderr)
        return 2
    if args[0] in {"-h", "--help"}:
        print("usage: homelab-tooling storage-layout <query> [args...]")
        return 0
    table = StorageTable.from_env()
    try:
        return _run_query(table, args[0], args[1:])
    except _UsageError:
        print(f"usage: homelab-tooling storage-layout {args[0]} [args...]", file=sys.stderr)
        return 2
    except (_QueryFailure, KeyError, ValueError):
        return 1


COMMANDS: dict[str, Command] = {"storage-layout": storage_layout_command}
