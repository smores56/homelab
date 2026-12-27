"""Backup artifacts are the deterministic render of the declarative backup spec."""

from __future__ import annotations

from pathlib import Path

from homelab.control.inventory.materia_source import load_toml
from homelab.control.render import backups, state

BACKUP_SPEC_REL = "components/backups/specs/backups.toml"


def test_backup_resources_match_the_single_spec_byte_for_byte(
    repo_root: Path, state_root: Path
) -> None:
    spec = backups.load_spec(repo_root / BACKUP_SPEC_REL)
    assert [component.name for component in spec.components] == ["backups"]
    rendered = state.render(repo_root)
    node = rendered.files
    manifest_path = "components/backups/MANIFEST.toml"
    manifest_text = node[manifest_path].content.decode("utf-8")
    assert manifest_text.count(backups.MANIFEST_BEGIN) == 1
    assert manifest_text.count(backups.MANIFEST_END) == 1
    assert node[manifest_path].content == (state_root / manifest_path).read_bytes()
    manifest = load_toml(state_root / manifest_path)
    component = spec.components[0]
    backup_service_names = {
        row["Service"]
        for row in manifest["Services"]
        if row["Service"].endswith((".service", ".timer"))
        and ("-backup-" in row["Service"] or row["Service"].startswith("backups-backup@"))
    }
    for service in component.services:
        for target in spec.targets:
            service_name = f"{service.name}-backup-{target.name}.service"
            timer_name = f"backups-backup@{service.name}-backup-{target.name}.timer"
            assert service_name in backup_service_names
            assert timer_name in backup_service_names
    # Generated backup resources live in the rendered native state only.
    generated = backups.native_file_contents(spec)
    for relative, content in generated.items():
        assert node[f"components/{relative}"].content == content.encode("utf-8")
    for path in (state_root / "components").glob("*/MANIFEST.toml"):
        if path.parent.name != "backups":
            assert backups.MANIFEST_BEGIN not in path.read_text(encoding="utf-8"), path
    assert (state_root / "components/backups/profiles.toml").is_file()
    assert (state_root / "components/backups/backups-backup@.timer").is_file()
    assert not list((repo_root / "components").glob("*/profiles.toml"))
    assert not list((repo_root / "components").rglob("*-backup-*.service"))
