"""Declarative backup spec and pure native renderer contracts."""

from __future__ import annotations

from pathlib import Path

import pytest
from homelab.boot_helper import storage
from homelab.tooling import backups, state

SPEC_REL = "components/backups/specs/backups.toml"


def _spec(repo_root: Path) -> backups.BackupSpec:
    return backups.load_spec(repo_root / SPEC_REL)


def test_spec_declares_grouped_component_services_targets_hooks_and_timer(
    repo_root: Path,
) -> None:
    spec = _spec(repo_root)
    assert [target.name for target in spec.targets] == ["ssd", "hdd", "r2"]
    assert [component.name for component in spec.components] == ["backups"]
    library = backups.service_library(spec)
    assert list(library) == list(storage.SERVICE_PATHS)
    assert set(library) == set(storage.UNITS) == set(storage.SERVICES)
    assert len(library) == 11
    assert sum(len(component.services) for component in spec.components) * len(spec.targets) == 33
    assert library["photos"].hook == "/var/lib/materia/scripts/immich-dump.sh"
    assert library["photos"].extra_requires == ("immich-postgres.service",)
    assert library["feeds"].sources == (
        "/raw/email",
        "/raw/calendar",
        "/raw/finance",
        "/raw/history",
        "/raw/sdlc",
        "/state/collectors",
    )
    assert library["music"].sources == ("/raw/music", "/state/navidrome")
    assert library["agent-local"].sources == ("/state/agent/local",)
    assert library["agent-coding"].sources == ("/state/agent/coding",)
    assert library["zot"].sources == ("/state/zot",)
    assert storage.SERVICE_PATHS["photos"] == "/raw/photos /state/immich"
    assert storage.SERVICE_HOOK == {"photos": "/var/lib/materia/scripts/immich-dump.sh"}
    assert spec.policy.keep_daily == 14
    assert spec.policy.keep_weekly == 8
    assert spec.policy.keep_monthly == 12
    assert spec.policy.read_data_subset == "1/30"
    assert spec.policy.image == "docker.io/creativeprojects/resticprofile:0.35.0"
    assert spec.timer.on_calendar == "daily"
    assert spec.timer.persistent is True
    assert spec.timer.randomized_delay_sec == 900
    assert spec.restore_order == storage.UNITS
    assert "/var/lib/cache/**" in spec.policy.excludes
    assert "/var/home/smores/**" in spec.policy.excludes
    assert "/state/agent/*/.local/share/mise/**" in spec.policy.excludes
    assert "/state/zot/blobs/**" in spec.policy.excludes
    assert "home" not in library
    assert "warpgate" not in library


def test_backup_native_files_and_manifest_rows_are_deterministic(repo_root: Path) -> None:
    spec = _spec(repo_root)
    component = spec.components[0]
    files = backups.native_file_contents(spec)
    assert len(files) == 35
    assert files == backups.native_file_contents(spec)
    assert files["backups/profiles.toml"] == backups.render_profiles(component, spec)
    assert files["backups/backups-backup@.timer"] == backups.render_timer(spec)
    for service in component.services:
        for target in spec.targets:
            name = f"backups/{service.name}-backup-{target.name}.service"
            assert files[name] == backups.render_service(component, service, target, spec)
            assert "--cap-add=DAC_OVERRIDE" in files[name]
            assert "version" not in files[name]
    entries = backups.render_manifest_entries(component, spec)
    assert entries.count("[[Services]]") == 66
    assert 'Service = "files-backup-ssd.service"' in entries
    assert 'RestartedBy = ["files-backup-ssd.service", "profiles.toml"]' in entries
    assert "backups-backup@files-backup-ssd.timer" in entries


def test_backup_spec_rejects_unknown_image_row_and_bad_sources(
    repo_root: Path, tmp_path: Path
) -> None:
    text = (repo_root / SPEC_REL).read_text(encoding="utf-8")
    bad_row = tmp_path / "bad-row.toml"
    bad_row.write_text(text.replace('image_row = "resticprofile"', 'image_row = "missing"'))
    with pytest.raises(backups.BackupSpecError, match="catalog has no image row"):
        backups.load_spec(bad_row)
    spec = _spec(repo_root)
    service = backups.BackupService(name="bad", sources=("/elsewhere/data",))
    with pytest.raises(backups.BackupSpecError, match="outside the declared dataset roots"):
        backups.render_service(spec.components[0], service, spec.targets[0], spec)


def test_state_renderer_emits_native_backup_files_and_manifest_block(repo_root: Path) -> None:
    spec = _spec(repo_root)
    result = state.render(repo_root)
    manifest = result.files["components/backups/MANIFEST.toml"].content.decode("utf-8")
    assert manifest.count(backups.MANIFEST_BEGIN) == 1
    assert manifest.count(backups.MANIFEST_END) == 1
    assert 'Service = "files-backup-ssd.service"' in manifest
    for relative, content in backups.native_file_contents(spec).items():
        assert result.files[f"components/{relative}"].content == content.encode("utf-8")
    # Generated backup outputs never live in the component source tree.
    assert not (repo_root / "components/backups/profiles.toml").exists()
    assert not list((repo_root / "components").rglob("*-backup-*.service"))
