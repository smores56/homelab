"""Authoritative storage-layout table invariants and the storage-layout CLI."""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest
from homelab.boot_helper import storage
from homelab.boot_helper.storage import (
    DATASET_MOUNT,
    DATASET_ORDER,
    DATASET_ROOTS,
    LIFECYCLE_ORDER,
    StorageTable,
    path_canonical,
)
from homelab.tooling.cli import main

REPO_ROOT = Path(__file__).resolve().parents[3]


def test_pool_and_dataset_order() -> None:
    table = StorageTable()
    assert storage.POOL == "tank"
    assert table.dataset_order == tuple(table.dataset_mount)
    assert len(table.dataset_order) == len(DATASET_MOUNT) == len(DATASET_ORDER)
    assert all(key == "state" or key.startswith(("raw/", "state/")) for key in DATASET_ORDER)
    for key in DATASET_ORDER:
        mountpoint = table.mountpoint_for(key)
        assert mountpoint.startswith(("/var/srv/", "/var/lib/")), (key, mountpoint)


def test_state_root_owns_every_state_service() -> None:
    table = StorageTable()
    assert table.mountpoint_for("state") == "/var/lib/state"
    assert table.dataset_name("state") == "tank/state"
    assert table.dataset_root_for("state/immich-postgres") == "state"
    assert table.dataset_name("state/immich-postgres") == "tank/state"
    assert table.dataset_mount_for("state/immich-postgres") == "/var/lib/state"
    assert table.dataset_relative_for("state/immich-postgres") == "immich/postgres"
    assert table.readiness_instance("state/immich-postgres") == "state"
    for key in DATASET_ORDER:
        if key == "state" or not key.startswith("state/"):
            continue
        assert table.dataset_root_for(key) == "state", key
        assert table.mountpoint_for(key).startswith("/var/lib/state/")


def test_raw_root_is_one_dataset_holding_every_group() -> None:
    table = StorageTable()
    assert DATASET_ROOTS == ("raw", "state", "cache")
    assert DATASET_ROOTS[0] == "raw"
    for key in DATASET_ORDER:
        if not key.startswith("raw/"):
            continue
        assert key not in DATASET_ROOTS
        assert table.dataset_root_for(key) == "raw"
        assert table.dataset_root_name(key) == "tank/raw"
        assert table.dataset_mount_for(key) == "/var/srv"
        assert table.dataset_relative_for(key) == key.removeprefix("raw/")
    assert len(storage.RAW_MERGE_ORDER) == 11
    assert storage.RAW_MERGE_ORDER[-2:] == ("raw/music", "raw/photos")
    assert set(storage.RAW_MERGE_ORDER) == {key for key in DATASET_ORDER if key.startswith("raw/")}


def test_every_actual_dataset_names_its_parent_when_nested() -> None:
    for key in DATASET_ROOTS:
        if "/" not in key:
            continue
        assert key.split("/", 1)[0] in storage.DATASET_PARENTS
    assert "state" in storage.DATASET_PARENTS


def test_table_overrides_name_only_known_datasets() -> None:
    table = StorageTable()
    known = set(DATASET_MOUNT) | set(DATASET_ROOTS)
    for key in (*storage.DATASET_ROOT_OWNER, *storage.DATASET_ROOT_MODE):
        assert key in known, key
    for key, quota in storage.DATASET_QUOTA.items():
        assert key in DATASET_MOUNT, key
        assert re.fullmatch(r"[0-9]+[KMGT]", quota), (key, quota)
    assert set(storage.DATASET_TARGET_PATH) <= set(DATASET_MOUNT)
    for path in (*storage.PATH_OWNER, *storage.PATH_MODE):
        assert table.path_class_for(path) is not None, path
    assert "/var/lib/state/apps" not in storage.PATH_OWNER
    assert "/var/lib/cache/apps" not in storage.PATH_OWNER
    assert "/var/lib/cache/apps/containers" not in storage.PATH_OWNER


def test_plain_state_dirs_and_pool_unit_contract() -> None:
    assert storage.STATE_PLAIN_DIRS
    for path in storage.STATE_PLAIN_DIRS:
        assert path.startswith("/var/lib/state/"), path
    zpool_unit = (REPO_ROOT / "units/hosts/server/state/systemd/zpool.service").read_text()
    assert re.search(r"^After=.*systemd-sysusers\.service", zpool_unit, re.MULTILINE)
    assert re.search(r"^Wants=.*systemd-sysusers\.service", zpool_unit, re.MULTILINE)


def test_declared_photos_hook_is_shipped_at_the_table_path() -> None:
    table = StorageTable()
    assert table.service_hook_for("photos") == "/var/lib/materia/scripts/immich-dump.sh"
    manifest = (REPO_ROOT / "units/materia/state/components/immich/MANIFEST.toml").read_text()
    service = (REPO_ROOT / "units/materia/state/components/immich/immich-dump.service").read_text()
    assert 'Scripts = ["immich-dump.sh"]' in manifest
    assert "ExecStart=/var/lib/materia/scripts/immich-dump.sh" in service
    assert not (REPO_ROOT / "units/hosts/server/state/scripts/immich-dump.sh").exists()


def test_lifecycle_plan_is_deterministic() -> None:
    table = StorageTable()
    assert LIFECYCLE_ORDER == ("raw", "state", "cache")
    assert storage.LIFECYCLE_MOUNT == {
        "raw": "/var/srv",
        "state": "/var/lib/state",
        "cache": "/var/lib/cache",
    }
    assert storage.LIFECYCLE_CLASS == {"raw": "raw", "state": "state", "cache": "cache"}
    assert storage.LIFECYCLE_PARENT == {}
    assert table.lifecycle_plan() == [
        "tank/raw /var/srv raw",
        "tank/state /var/lib/state state",
        "tank/cache /var/lib/cache cache",
    ]
    assert table.lifecycle_plan() == StorageTable().lifecycle_plan()


def test_cache_is_a_lifecycle_root_never_a_dataset_or_backup_mount() -> None:
    table = StorageTable()
    assert "cache" in DATASET_ROOTS
    assert "cache" not in table.dataset_order
    assert "cache" not in table.dataset_mount
    assert table.dataset_root_mountpoint("cache") == "/var/lib/cache"
    assert table.dataset_owner_for("cache") == "root:root"
    assert table.dataset_mode_for("cache") == "0755"
    assert table.dataset_target_for("cache") is None
    assert table.dataset_stage_path("cache") is None
    assert table.dataset_for_stage_path("/lib/cache") is None
    for key in DS_ORDER_WITHOUT_CACHE(table):
        assert table.dataset_stage_path(key) != "/lib/cache"
    assert storage.BACKUP_ROOTS == ("/var/srv", "/var/lib/state")
    assert storage.CACHE_ROOTS == ("/var/lib/cache",)
    assert not table.path_backed_up("/var/lib/cache/immich/media")
    assert table.path_backed_up("/srv/photos")
    assert table.path_backed_up("/var/lib/state/opdshelf")
    assert not table.path_backed_up("/var/lib/other")
    for root in storage.CACHE_ROOTS:
        assert not table.path_backed_up(root)


def DS_ORDER_WITHOUT_CACHE(table: StorageTable) -> tuple[str, ...]:
    return tuple(key for key in table.dataset_order if key != "cache")


def test_ownership_mode_and_acls() -> None:
    table = StorageTable()
    assert table.dataset_owner_for("raw/files") == "smores:smores"
    assert table.dataset_owner_for("state/agent-local") == "967:967"
    assert table.dataset_owner_for("state/immich-postgres") == "1000:1000"
    assert table.dataset_owner_for("raw") == "smores:smores"
    assert table.dataset_mode_for("raw") == "0751"
    assert table.dataset_mode_for("raw/photos") == "0750"
    assert table.dataset_owner_for("state/collectors") == "1000:1000"
    assert table.dataset_owner_for("state/beszel") == "root:root"
    assert table.dataset_mode_for("state/beszel") == "0750"
    assert table.dataset_owner_for("state/opdshelf") == "1000:1000"
    assert table.dataset_owner_for("state/warpgate") == "1000:1000"
    assert table.dataset_mode_for("state/warpgate") == "0750"
    assert table.mountpoint_for("state/warpgate") == "/var/lib/state/warpgate"
    assert storage.DATASET_ACL_MODE == "passthrough"
    assert table.dataset_acl_for("raw/files") == "u:967:rX,u:1000:rwX"
    assert table.dataset_acl_for("raw/books") == "u:967:rX,u:1000:rwX"
    assert table.path_acl_for("/var/srv/files/todos") == "u:967:rwX,u:1000:rwX"
    assert table.path_acl_for("/srv/files/notes") == "u:967:rwX,u:1000:rwX"
    assert table.path_acl_for("/var/lib/state/collectors") == ""
    assert table.path_acl_for("/var/srv/unlisted") == ""
    assert table.dataset_acl_for("raw/github") == ""
    for key in storage.DATASET_ROOT_ACL:
        assert table.dataset_acl_default_for(key)
    for path in storage.PATH_ACL:
        assert table.path_acl_default_for(path)


def test_mutability_agrees_on_shared_paths() -> None:
    table = StorageTable()
    for key in (
        "raw/files",
        "raw/photos",
        "raw/books",
        "raw/music",
        "raw/email",
        "raw/calendar",
        "raw/finance",
        "raw/history",
        "raw/sdlc",
        "raw/github",
    ):
        assert table.dataset_mutability_for(key) == "user-mutable"
    for key in ("raw/wallpapers", "state/opdshelf"):
        assert table.dataset_mutability_for(key) == "immutable"
    assert table.path_mutability_for("/var/srv/files") == "user-mutable"
    assert table.path_mutability_for("/srv/photos") == "user-mutable"
    assert table.path_mutability_for("/var/srv/books/title/x.epub") == "user-mutable"
    assert table.path_mutability_for("/var/srv/music") == "user-mutable"
    assert table.path_mutability_for("/var/srv/finance") == "user-mutable"
    assert table.path_mutability_for("/var/srv/history") == "user-mutable"
    assert table.path_mutability_for("/var/srv/sdlc") == "user-mutable"
    assert table.path_mutability_for("/var/srv/wallpapers") == "immutable"
    assert table.path_mutability_for("/var/lib/state/collectors") == "mutable"
    assert table.path_mutability_for("/var/lib/cache/immich/media") == "rebuildable"
    for key, mutability in storage.DATASET_MUTABILITY.items():
        assert table.path_mutability_for(table.mountpoint_for(key)) == mutability


def test_path_classes_owners_modes_and_quotas() -> None:
    table = StorageTable()
    assert path_canonical("/srv") == "/var/srv"
    assert path_canonical("/srv/files/todos") == "/var/srv/files/todos"
    assert path_canonical("/srv-extra") == "/srv-extra"
    assert table.path_class_for("/var/srv") == "raw"
    assert table.path_class_for("/srv/files/todos") == "raw"
    assert table.path_class_for("/srv") == "raw"
    assert table.path_class_for("/var/lib/state/immich/site") == "state"
    assert table.path_class_for("/var/lib/cache/immich/media") == "cache"
    assert table.path_class_for("/var/lib/other") is None
    assert table.path_class_for("/srv-extra") is None
    assert table.path_owner_for("/var/srv") == "smores:smores"
    assert table.path_mode_for("/var/srv") == "0751"
    assert table.path_owner_for("/srv/github") == "smores:smores"
    assert table.path_owner_for("/var/srv/wallpapers") == "smores:smores"
    assert table.path_owner_for("/var/lib/cache") == "root:root"
    assert table.path_mode_for("/var/lib/cache") == "0755"
    assert table.path_owner_for("/var/lib/cache/mbx-cache") == "65532:65532"
    assert table.path_mode_for("/var/lib/cache/mbx-cache") == "0750"
    assert table.project_quota_for("/var/srv/github") == "50G"
    assert table.project_quota_for("/var/lib/cache/immich/media") == ""
    assert table.project_quota_for("/var/lib/cache/mbx-cache") == ""
    assert table.project_quota_for("/var/lib/state/apps") == ""
    assert table.project_id_for("/var/srv/github") == "7010"
    assert table.project_id_for("/var/lib/cache/immich/media") == ""
    assert table.project_id_for("/var/lib/cache/mbx-cache") == ""
    assert table.project_id_for("/var/lib/cache/apps/containers") == ""
    for path, quota in storage.PROJECT_QUOTA.items():
        assert table.path_class_for(path) is not None
        assert quota[0].isdigit() and quota[-1] in "KMGT"
    ids = [table.project_id_for(path) for path in storage.PROJECT_QUOTA]
    assert len(ids) == len(set(ids))
    assert all(value.isdigit() for value in ids)
    assert set(storage.PROJECT_ID) == set(storage.PROJECT_QUOTA)


def test_state_and_cache_trees_have_published_targets() -> None:
    table = StorageTable()
    assert table.dataset_target_for("state") == "/var/lib/state"
    assert table.dataset_target_for("state/navidrome") == "/var/lib/state/navidrome"
    assert table.dataset_target_for("raw/photos") == "/var/srv/photos"
    assert table.dataset_target_for("raw/github") == "/var/srv/github"
    assert table.dataset_target_for("unknown") is None
    assert set(storage.DATASET_TARGET_PATH) == set(DATASET_ORDER)
    for key in DATASET_ORDER:
        target = table.dataset_target_for(key)
        assert target is not None
        class_name = table.path_class_for(target)
        expected = "raw" if key.startswith("raw/") else "state"
        assert class_name == expected
        assert target == table.mountpoint_for(key)
    assert table.cache_target_for("model") == "/var/lib/cache/agent/model"
    assert table.cache_target_for("immich-media") == "/var/lib/cache/immich/media"
    assert table.cache_target_for("nope") is None
    for target in storage.CACHE_TARGET_PATH.values():
        assert table.path_class_for(target) == "cache"


def test_mountpoint_resolution_aliases_and_longest_match() -> None:
    table = StorageTable()
    assert table.dataset_for_path("/srv/photos") == "raw/photos"
    assert table.dataset_for_path("/var/srv/photos/2024") == "raw/photos"
    assert table.dataset_for_path("/srv/files/todos") == "raw/files"
    assert table.dataset_for_path("/srv/email/INBOX") == "raw/email"
    assert table.dataset_for_path("/var/srv/calendar/primary") == "raw/calendar"
    assert table.dataset_for_path("/var/lib/state/immich/postgres") == "state/immich-postgres"
    assert table.dataset_for_path("/var/lib/state/agent/local") == "state/agent-local"
    assert table.dataset_for_path("/srv/not-a-dataset") is None
    assert table.dataset_for_path("/srv/files-extra") is None
    assert table.mountpoint_aliases("raw/photos") == ("/var/srv/photos", "/srv/photos")
    custom = StorageTable(
        dataset_order=("raw/files", "state/nested"),
        dataset_mount={
            "raw/files": "/var/srv/files",
            "state/nested": "/var/srv/files/nested",
        },
    )
    assert custom.dataset_for_path("/srv/files/nested/x") == "state/nested"
    assert custom.dataset_for_path("/srv/files/other") == "raw/files"
    assert table.dataset_relative_for("state") == ""
    assert table.dataset_relative_for("raw/files") == "files"


def test_mount_root_env_roots_mountpoints_but_not_stage_paths(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("STORAGE_MOUNT_ROOT", "/tmp/root")
    table = StorageTable.from_env()
    assert table.mountpoint_for("raw/photos") == "/tmp/root/var/srv/photos"
    assert table.dataset_root_mountpoint("raw") == "/tmp/root/var/srv"
    assert table.dataset_mount_for("raw/photos") == "/tmp/root/var/srv"
    assert table.dataset_root_mountpoint("cache") == "/tmp/root/var/lib/cache"
    assert table.mountpoint_real("raw/photos") == "/var/srv/photos"
    assert table.dataset_stage_path("raw/photos") == "/photos"
    assert table.lifecycle_plan()[0] == "tank/raw /tmp/root/var/srv raw"
    assert table.dataset_owner_for("raw") == "smores:smores"
    custom = StorageTable(mount_root="/tmp/root")
    assert custom.readiness_instance("state/collectors") == "state"
    assert custom.mountpoint_aliases("raw/photos") == (
        "/tmp/root/var/srv/photos",
        "/tmp/root/srv/photos",
    )


def test_stage_paths_and_readiness_instances() -> None:
    table = StorageTable()
    assert table.dataset_stage_path("raw/photos") == "/photos"
    assert table.dataset_stage_path("raw/github") == "/github"
    assert table.dataset_stage_path("state/immich-postgres") == "/lib/state/immich/postgres"
    assert table.dataset_stage_path("state") == "/lib/state"
    assert table.dataset_stage_path("state/navidrome") == "/lib/state/navidrome"
    assert table.dataset_stage_path("state/opdshelf") == "/lib/state/opdshelf"
    assert table.dataset_for_stage_path("/photos") == "raw/photos"
    assert table.dataset_for_stage_path("/lib/state/immich/postgres") == "state/immich-postgres"
    assert table.dataset_for_stage_path("/lib/cache") is None
    stage_paths = [table.dataset_stage_path(key) for key in table.dataset_order]
    assert len(stage_paths) == len(set(stage_paths))
    assert all(path is not None for path in stage_paths)
    assert table.readiness_instance("raw/files") == "raw-files"
    assert table.readiness_instance("raw") == "raw"
    assert table.readiness_instance("state") == "state"
    assert table.readiness_instance("state/collectors") == "state"
    assert table.readiness_instance("cache") == "cache"
    for key in DATASET_ROOTS:
        instance = table.readiness_instance(key)
        assert table.readiness_key(instance) == key
    for key in table.dataset_order:
        if not key.startswith("raw/"):
            continue
        assert table.readiness_key(table.readiness_instance(key)) == key
    assert table.readiness_key("photos") is None
    assert table.readiness_key("data-files") is None
    assert table.readiness_key("state-apps") is None
    assert table.readiness_key("state-collectors") is None
    assert table.readiness_key("cache") == "cache"
    assert table.readiness_key("state") == "state"
    assert table.readiness_mountpoint("cache") == "/var/lib/cache"
    assert table.readiness_mountpoint("raw/files") == "/var/srv/files"
    assert table.readiness_mountpoint("state/collectors") == "/var/lib/state/collectors"
    assert table.readiness_mountpoint("photos") is None
    assert table.is_lifecycle_ready("cache")
    assert not table.is_lifecycle_ready("raw")


def test_service_table_and_snapshot_paths() -> None:
    table = StorageTable()
    assert storage.UNITS == storage.SERVICES
    assert table.service_paths_for("files") == ("/raw/files", "/state/syncthing")
    assert table.service_paths_for("photos") == ("/raw/photos", "/state/immich")
    assert table.service_paths_for("beszel") == ("/state/beszel",)
    assert table.service_paths_for("github") == ("/raw/github",)
    assert table.service_paths_for("music") == ("/raw/music", "/state/navidrome")
    assert table.service_paths_for("feeds") == (
        "/raw/email",
        "/raw/calendar",
        "/raw/finance",
        "/raw/history",
        "/raw/sdlc",
        "/state/collectors",
    )
    assert table.service_paths_for("agent-local") == ("/state/agent/local",)
    assert table.service_paths_for("agent-coding") == ("/state/agent/coding",)
    assert table.service_paths_for("zot") == ("/state/zot",)
    for missing in ("git", "agent-general", "sdlc"):
        with pytest.raises(KeyError):
            table.service_paths_for(missing)
    assert table.service_cadence_for("music") == "daily"
    assert table.service_cadence_for("github") == "daily"
    assert table.service_cadence_for("photos") == "hourly"
    assert table.service_hook_for("photos") == "/var/lib/materia/scripts/immich-dump.sh"
    assert table.service_hook_for("files") == ""
    assert table.snapshot_path_live("/raw") == "/var/srv"
    assert table.snapshot_path_live("/raw/photos") == "/var/srv/photos"
    assert table.snapshot_path_live("/state") == "/var/lib/state"
    assert table.snapshot_path_live("/state/immich/postgres") == "/var/lib/state/immich/postgres"
    assert table.snapshot_path_live("/cache/immich/media") is None
    assert table.path_class_for("/var/lib/cache") == "cache"
    seen_stage: set[str] = set()
    seen_live: set[str] = set()
    for service in storage.SERVICES:
        assert "/" not in service and " " not in service
        paths = table.service_paths_for(service)
        assert paths
        for path in paths:
            assert path.startswith(("/raw/", "/state/"))
            assert path not in seen_stage
            seen_stage.add(path)
            live = table.snapshot_path_live(path)
            assert live is not None
            assert live.startswith(("/var/srv", "/var/lib/state"))
            assert table.path_class_for(live) is not None
            assert table.path_backed_up(live)
            assert live not in seen_live
            seen_live.add(live)
            assert live not in {
                "/var/lib/apps",
                "/var/lib/immich/postgres",
                "/var/lib/immich/dumps",
                "/var/lib/syncthing/config",
                "/var/lib/opdshelf",
                "/var/lib/navidrome",
                "/var/lib/agent/local",
                "/var/lib/agent/general",
                "/var/lib/agent/feeds",
                "/var/lib/agent/coding",
            }
    assert set(storage.SERVICES) == set(storage.UNITS)
    assert len(storage.SERVICES) == len(set(storage.SERVICES))
    assert len(storage.SERVICES) == 11
    assert table.lifecycle_plan()[0] == "tank/raw /var/srv raw"
    assert table.service_plan() == StorageTable().service_plan()
    plan = table.service_plan()
    assert len(plan) == len(storage.SERVICES)
    assert plan[0] == "files hourly /raw/files /state/syncthing"
    assert "photos hourly /raw/photos /state/immich /var/lib/materia/scripts/immich-dump.sh" in plan


def test_restore_units_cover_every_dataset_or_declare_it_unrestored() -> None:
    table = StorageTable()
    assert storage.DATASET_UNRESTORED == ("state", "state/warpgate")
    for key in DATASET_ORDER:
        if key in storage.DATASET_UNRESTORED:
            if key == "state":
                assert table.mountpoint_for(key) == "/var/lib/state"
            else:
                assert table.mountpoint_for(key).startswith("/var/lib/state/")
            continue
        if key in {"raw/finance", "raw/history", "raw/sdlc"}:
            # Declared here; their backup profiles land with the collectors/backups tasks.
            assert key not in storage.DATASET_UNRESTORED
            continue
        mountpoint = table.mountpoint_for(key)
        covered = False
        for unit in storage.UNITS:
            for path in table.service_paths_for(unit):
                live = table.snapshot_path_live(path)
                if live and (mountpoint == live or mountpoint.startswith(live + "/")):
                    covered = True
                    break
            if covered:
                break
        assert covered, key
    for key in storage.DATASET_UNRESTORED:
        assert key in table.dataset_mount
        mountpoint = table.mountpoint_for(key)
        for unit in storage.UNITS:
            for path in table.service_paths_for(unit):
                live = table.snapshot_path_live(path)
                assert live is None or not (mountpoint == live or mountpoint.startswith(live + "/"))


def test_personal_datasets_belong_to_one_restore_unit() -> None:
    table = StorageTable()
    personal = (
        "state/agent-local",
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
    for key in personal:
        owners: list[str] = []
        mountpoint = table.mountpoint_for(key)
        for unit in storage.UNITS:
            for path in table.service_paths_for(unit):
                live = table.snapshot_path_live(path)
                if live and (live == mountpoint or mountpoint.startswith(live + "/")):
                    owners.append(unit)
        assert len(owners) == 1, (key, owners)
    assert table.dataset_for_path("/var/srv/git") is None
    assert table.dataset_for_path("/var/lib/state/agent/general") == "state"


def test_retired_tenant_rows_are_gone_from_every_table() -> None:
    table = StorageTable()
    assert "state/apps" not in table.dataset_mount
    assert "state/apps" not in table.dataset_order
    assert "state/apps" not in storage.DATASET_ROOT_OWNER
    assert "state/apps" not in storage.PROJECT_QUOTA
    assert "state/apps" not in storage.PROJECT_ID
    assert "state/apps" not in storage.DATASET_TARGET_PATH
    assert all("apps:apps" not in str(value) for value in storage.DATASET_ROOT_OWNER.values())
    assert all(value != "apps:apps" for value in storage.PATH_OWNER.values())
    for key in ("state/immich-media", "state/agent-model"):
        assert key not in table.dataset_mount
        assert key not in table.dataset_order
        assert key not in storage.DATASET_QUOTA
    assert table.project_quota_for("/var/lib/cache/apps/containers") == ""
    assert table.project_id_for("/var/lib/cache/apps/containers") == ""
    assert table.path_owner_for("/var/lib/cache/apps") == "1000:1000"
    source = (REPO_ROOT / "units/boot-helper/src/homelab/boot_helper/storage.py").read_text()
    assert "state/apps" not in source
    assert "apps:apps" not in source


def test_home_state_class_and_findings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    table = StorageTable()
    assert table.home_state_bound_for("/var/home/smores/.cache/zellij") == "2G"
    assert (
        table.home_state_capture_for("/var/home/smores/.cache/zellij")
        == "/var/lib/state/home/zellij-cache"
    )
    assert table.home_state_bound_for("/var/home/smores/.local/share/zellij") == "256M"
    assert (
        table.home_state_capture_for("/var/home/smores/.local/share/zellij")
        == "/var/lib/state/home/zellij-tokens"
    )
    for path in table.home_state_sources():
        capture = table.home_state_capture_for(path)
        assert capture is not None
        assert capture.startswith("/var/lib/state/home/")
        assert table.home_state_covered_by(os.path.dirname(path))
    assert table.home_state_covered_by("/var/home/smores/.local/share")
    assert not table.home_state_covered_by("/var/home/smores/Repos")
    assert table.home_state_finding("/var/home/smores/.cache/zellij", "1G") == ""
    assert table.home_state_finding("/var/lib/state/home/zellij-cache", "1T") == ""
    assert table.home_state_finding("/var/home/smores/.cache/zellij", "3G") == (
        "/var/home/smores/.cache/zellij is 3G, over its 2G bound"
    )
    assert table.home_state_finding("/var/home/smores/.cache/zellij") == ""
    assert table.home_state_finding("/var/home/smores/.cache/rogue") == (
        "/var/home/smores/.cache/rogue is not a declared home_state path"
    )
    assert table.home_state_finding("/var/home/smores/.cache/rogue", "1K") == (
        "/var/home/smores/.cache/rogue is not a declared home_state path"
    )
    assert "derived from the toolchain" in table.home_state_finding(
        "/var/home/smores/.local/bin", "1K"
    )
    assert "derived from the toolchain" in table.home_state_finding(
        "/var/home/smores/.local/share/mise/shims", "1K"
    )
    assert "out of scope: an ssh decision" in table.home_state_finding(
        "/var/home/smores/.ssh", "1K"
    )
    assert table.home_state_row_for("/var/home/smores/.ssh") is None
    assert "clone root is remote-backed" in table.home_state_finding("/var/home/smores/Repos", "1K")
    assert "file plane" in table.home_state_finding("/var/home/smores/Sync", "1K")

    # A symlink that resolves into raw/files is refused by the class.
    class Result:
        returncode = 0
        stdout = "/var/srv/files/notes\n"

    with monkeypatch.context() as context:
        context.setattr(storage.subprocess, "run", lambda *a, **k: Result())
        assert table.home_state_refusal("/var/home/smores/some-link") == (
            "a symlink into raw/files, which is already backed up"
        )
    assert table.home_state_bytes("2G") == 2 * 1024**3
    assert table.home_state_bytes("256M") == 256 * 1024**2
    assert table.home_state_bytes("1024") == 1024
    for bad in ("", "2X", "1.5G", "G", "12KB"):
        with pytest.raises(ValueError):
            table.home_state_bytes(bad)

    monkeypatch.setenv("HOME_STATE_ROOT", str(tmp_path / "home"))
    monkeypatch.setenv("HOME_STATE_CAPTURE_ROOT", str(tmp_path / "capture"))
    rooted = StorageTable.from_env()
    row = str(tmp_path / "home" / ".cache" / "zellij")
    assert rooted.home_state_sources() == (row, str(tmp_path / "home/.local/share/zellij"))
    assert rooted.home_state_bound_for(row) == "2G"
    assert rooted.home_state_capture_for(row) == str(tmp_path / "capture" / "zellij-cache")
    assert rooted.home_state_finding(str(tmp_path / "home" / ".cache" / "rogue")) == (
        f"{tmp_path / 'home' / '.cache' / 'rogue'} is not a declared home_state path"
    )


def test_write_roots_allowances_and_allowed_paths(tmp_path: Path) -> None:
    table = StorageTable()
    assert table.host_write_root_for("/var/lib/homelab/update") == "control"
    assert table.host_write_root_for("/var/lib/restic/ssd") == "repository"
    assert table.host_write_root_for("/var/cache/restic") == "cache"
    assert table.host_write_root_for("/var/lib/materia/scripts") == "control"
    assert table.host_write_root_for("/var/lib/restic/ssd/restic/data") == "repository"
    assert not table.path_backed_up("/var/lib/restic/ssd/restic")
    assert not table.path_backed_up("/var/lib/restic/ssd/restic/data")
    assert table.host_write_allowance_for("/boot/grub2") == "image-update"
    assert table.host_write_allowance_for("/tmp/x") == "scratch"
    assert table.host_write_allowance_for("/var/lib/other") is None
    assert table.host_write_allowed("/var/home/smores/notes")
    assert table.host_write_allowed("/srv/music")
    assert table.host_write_allowed("/var/lib/state/agent/local")
    assert table.host_write_allowed("/var/lib/cache/agent/model")
    assert table.host_write_allowed("/var/lib/homelab/update")
    assert table.host_write_allowed("/boot/grub2/custom.cfg")
    assert not table.host_write_allowed("/srv/unlisted")
    assert not table.host_write_allowed("/var/lib/other")
    assert table.write_path_finding("/srv/music") == ""
    assert table.write_path_finding("/srv/unlisted") == (
        "/var/srv/unlisted is not a declared write root"
    )
    assert table.write_path_finding("/srv/./unlisted") == (
        "/var/srv/./unlisted is not a declared write root"
    )


def test_cli_lists_all_storage_commands() -> None:
    assert "storage-layout" in storage.COMMANDS
    commands = _all_tooling_commands()
    for name in ("storage-layout", "init-zpool", "zfs-ready", "init-data-luks"):
        assert name in commands
    for removed in ("apply-cache-quota", "open-hdd", "fix-crypttab", "ssh-agent-sock"):
        assert removed not in commands


def _all_tooling_commands() -> set[str]:
    from homelab.tooling.cli import load_commands

    return set(load_commands())


def test_storage_layout_cli_queries(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for key in ("STORAGE_MOUNT_ROOT", "HOME_STATE_ROOT", "HOME_STATE_CAPTURE_ROOT"):
        monkeypatch.delenv(key, raising=False)

    def run(*args: str) -> tuple[int, str, str]:
        code = main(["storage-layout", *args])
        captured = capsys.readouterr()
        return code, captured.out, captured.err

    code, out, err = run("lifecycle_plan")
    assert (code, out, err) == (
        0,
        "tank/raw /var/srv raw\ntank/state /var/lib/state state\ntank/cache /var/lib/cache cache\n",
        "",
    )
    code, out, _ = run("dataset_order")
    assert code == 1 and out == ""
    code, out, _ = run("array", "dataset_order")
    assert code == 0 and out.splitlines() == list(DATASET_ORDER)
    code, out, _ = run("keys", "lifecycle_parent")
    assert code == 0 and out == ""
    code, out, _ = run("keys", "dataset_target_path")
    assert code == 0 and set(out.splitlines()) == set(DATASET_ORDER)
    code, out, _ = run("get", "dataset_mount", "raw/files")
    assert code == 0 and out == "/var/srv/files\n"
    code, out, _ = run("get", "dataset_mount", "missing")
    assert code == 0 and out == ""
    code, out, _ = run("name-does-not-exist")
    assert code == 1 and out == ""
    code, out, _ = run("mountpoint_for", "raw/photos")
    assert code == 0 and out == "/var/srv/photos\n"
    code, out, _ = run("mountpoint_for", "unknown")
    assert code == 1 and out == ""
    code, out, _ = run("dataset_for_path", "/srv/photos")
    assert code == 0 and out == "raw/photos\n"
    code, out, _ = run("dataset_for_path", "/srv/not-a-dataset")
    assert code == 1 and out == ""
    code, out, _ = run("path_class_for", "/var/lib/other")
    assert code == 1 and out == ""
    code, out, _ = run("readiness_key", "photos")
    assert code == 1 and out == ""
    code, out, _ = run("readiness_mountpoint", "cache")
    assert code == 0 and out == "/var/lib/cache\n"
    code, out, _ = run("service_paths_for", "feeds")
    assert code == 0 and out == (
        "/raw/email\n/raw/calendar\n/raw/finance\n/raw/history\n/raw/sdlc\n/state/collectors\n"
    )
    code, out, _ = run("service_paths_for", "git")
    assert code == 1 and out == ""
    code, out, _ = run("path_backed_up", "/var/lib/cache/immich/media")
    assert code == 1 and out == ""
    code, out, _ = run("path_backed_up", "/srv/photos")
    assert code == 0 and out == ""
    code, out, _ = run("host_write_allowed", "/srv/music")
    assert code == 0 and out == ""
    code, out, _ = run("host_write_allowed", "/srv/unlisted")
    assert code == 1 and out == ""
    code, out, _ = run("dataset_volume_finding", "Volume=/srv/music:/music:z")
    assert code == 0 and out == ""
    code, out, _ = run("dataset_volume_finding", "Volume=/srv/wallpapers:/walls:z")
    assert code == 0 and out == "raw/wallpapers is immutable\n"
    code, out, _ = run("dataset_volume_finding", "Volume=/srv/wallpapers:/walls:ro,z")
    assert code == 0 and out == ""
    code, out, _ = run("dataset_volume_allowed", "Volume=/srv/wallpapers:/walls:ro,z")
    assert code == 0 and out == ""
    code, out, _ = run("dataset_volume_allowed", "Volume=/srv/wallpapers:/walls:z")
    assert code == 1 and out == ""
    code, out, _ = run("dataset_volume_allowed", "Volume=/srv/music:/music:z")
    assert code == 0 and out == ""
    code, out, _ = run("home_state_sources")
    assert code == 0 and out.splitlines() == [
        "/var/home/smores/.cache/zellij",
        "/var/home/smores/.local/share/zellij",
    ]
    code, out, _ = run("home_state_finding", "/var/home/smores/.cache/zellij", "3G")
    assert code == 0 and "over its 2G bound" in out
    code, out, _ = run("home_state_bytes", "nope")
    assert code == 1 and out == ""
    code, out, _ = run("home_state_row_for", "/var/home/smores/.cache/zellij")
    assert code == 0 and out == (
        "/var/home/smores/.cache/zellij\t2G /var/lib/state/home/zellij-cache\n"
    )
    code, _out, err = run()
    assert code == 2 and "usage:" in err
    code, _out, err = run("--help")
    assert code == 0 and "usage:" in _out


def test_storage_layout_cli_uses_env_roots(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("STORAGE_MOUNT_ROOT", "/scratch")
    code = main(["storage-layout", "mountpoint_for", "raw/files"])
    assert code == 0
    assert capsys.readouterr().out == "/scratch/var/srv/files\n"
    code = main(["storage-layout", "lifecycle_plan"])
    assert code == 0
    assert capsys.readouterr().out.splitlines()[0] == "tank/raw /scratch/var/srv raw"


def test_containerfile_installs_tooling_source_and_command_shims() -> None:
    containerfile = (REPO_ROOT / "units/hosts/server/image/Containerfile").read_text(
        encoding="utf-8"
    )
    assert (
        "COPY --from=python-runtime /usr/libexec/homelab/venv /usr/libexec/homelab/venv"
        in containerfile
    )
    assert "for command in storage-layout init-zpool zfs-ready init-data-luks; do" in containerfile
    for removed in ("apply-cache-quota", "open-hdd", "fix-crypttab"):
        assert removed not in containerfile
    assert (
        'exec /usr/libexec/homelab/venv/bin/python -m homelab.boot_helper.cli %s "$@"'
    ) in containerfile
