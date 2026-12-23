"""Backup artifacts are the byte-for-byte render of the single grouped tooling spec."""

from __future__ import annotations

import io
from pathlib import Path

from homelab.materia.source import load_toml
from homelab.tooling import backups


def test_backup_resources_match_the_single_spec_byte_for_byte(
    repo_root: Path, state_root: Path
) -> None:
    generated = backups.plan(repo_root)
    assert generated.stale == ()
    assert len(generated.files) == 39
    assert [component.name for component in backups.BACKUP_SPEC.components] == ["backups"]
    component = backups.BACKUP_SPEC.components[0]
    manifest_rel = "units/materia/state/components/backups/MANIFEST.toml"
    assert manifest_rel in generated.files
    committed = (repo_root / manifest_rel).read_text(encoding="utf-8")
    assert committed.count(backups.MANIFEST_BEGIN) == 1
    assert committed.count(backups.MANIFEST_END) == 1
    assert generated.files[manifest_rel] == committed
    manifest = load_toml(state_root / "components" / "backups" / "MANIFEST.toml")
    backup_service_names = {
        row["Service"]
        for row in manifest["Services"]
        if row["Service"].endswith((".service", ".timer"))
        and ("-backup-" in row["Service"] or row["Service"].startswith("backups-backup@"))
    }
    for service in component.services:
        for target in backups.BACKUP_SPEC.targets:
            service_name = f"{service.name}-backup-{target.name}.service"
            timer_name = f"backups-backup@{service.name}-backup-{target.name}.timer"
            assert service_name in backup_service_names
            assert timer_name in backup_service_names
    for path in (repo_root / "units/materia/state/components").glob("*/MANIFEST.toml"):
        if path.parent.name != "backups":
            assert backups.MANIFEST_BEGIN not in path.read_text(encoding="utf-8"), path
    for path in (repo_root / "units/materia/state/components").glob("*/profiles.toml"):
        assert path.parent.name == "backups", path
    for path in (repo_root / "units/materia/state/components").glob("*/*-backup-*.service"):
        assert path.parent.name == "backups", path
    for path in (repo_root / "units/materia/state/components").glob("*/*-backup@.timer"):
        assert path.relative_to(repo_root).as_posix() == (
            "units/materia/state/components/backups/backups-backup@.timer"
        ), path
    for relative, expected in sorted(generated.files.items()):
        path = repo_root / relative
        assert path.is_file(), f"{relative}: missing generated native file"
        assert path.read_bytes() == expected.encode("utf-8"), (
            f"{relative}: drifted from homelab-tooling backups render"
        )
    out = io.StringIO()
    errors = io.StringIO()
    assert backups.check(repo_root, out=out, errors=errors) == 0
    assert "39 generated backup file(s) match" in out.getvalue()
    assert errors.getvalue() == ""
