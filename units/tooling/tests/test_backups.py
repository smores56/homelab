"""Single grouped backup spec renders, checks, repairs drift and stays idempotent."""

from __future__ import annotations

import io
import shutil
from pathlib import Path

import pytest
from homelab.boot_helper import storage
from homelab.tooling import backups
from homelab.tooling.cli import main


def _tree_files(repo_root: Path) -> list[str]:
    return sorted(backups.plan(repo_root).files)


def _fixture_repo(tmp_path: Path, repo_root: Path) -> Path:
    repo = tmp_path / "repo"
    for relative in _tree_files(repo_root):
        destination = repo / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(repo_root / relative, destination)
    return repo


def _contents(repo: Path, relatives: list[str]) -> dict[str, bytes]:
    return {relative: (repo / relative).read_bytes() for relative in relatives}


def test_spec_declares_grouped_component_services_targets_hooks_and_timer() -> None:
    spec = backups.BACKUP_SPEC
    assert [target.name for target in spec.targets] == ["ssd", "hdd", "r2"]
    assert [component.name for component in spec.components] == ["backups"]
    library = backups.service_library()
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


def test_checked_in_tree_checks_clean_and_renders_idempotently(
    repo_root: Path, tmp_path: Path
) -> None:
    repo = _fixture_repo(tmp_path, repo_root)
    before = _contents(repo, sorted(backups.plan(repo).files))
    assert backups.render(repo) == ([], [])
    assert _contents(repo, sorted(before)) == before
    out = io.StringIO()
    errors = io.StringIO()
    assert backups.check(repo, out=out, errors=errors) == 0
    assert "36 generated backup file(s) match" in out.getvalue()
    assert errors.getvalue() == ""


def test_drift_and_stale_files_fail_check_and_render_repairs_them(
    repo_root: Path, tmp_path: Path
) -> None:
    repo = _fixture_repo(tmp_path, repo_root)
    service = repo / "units/materia/state/components/backups/files-backup-ssd.service"
    service.write_text(
        service.read_text(encoding="utf-8").replace("--cap-add=DAC_OVERRIDE", "--cap-add=ALL"),
        encoding="utf-8",
    )
    profiles = repo / "units/materia/state/components/backups/profiles.toml"
    profiles.write_text(profiles.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    manifest = repo / "units/materia/state/components/backups/MANIFEST.toml"
    manifest.write_text(
        manifest.read_text(encoding="utf-8").replace(
            'RestartedBy = ["files-backup-ssd.service", "profiles.toml"]',
            'RestartedBy = ["files-backup-ssd.service", "stale.toml"]',
        ),
        encoding="utf-8",
    )
    timer = repo / "units/materia/state/components/backups/backups-backup@.timer"
    timer.unlink()
    stale_service = repo / "units/materia/state/components/backups/stale-backup-ssd.service"
    stale_service.write_text("[Unit]\n", encoding="utf-8")
    stale_timer = repo / "units/materia/state/components/backups/stale-backup@.timer"
    stale_timer.write_text("[Unit]\n", encoding="utf-8")
    stale_profile_dir = repo / "units/materia/state/components/retired"
    stale_profile_dir.mkdir(parents=True)
    stale_profile = stale_profile_dir / "profiles.toml"
    stale_profile.write_text('version = "2"\n', encoding="utf-8")

    errors = io.StringIO()
    assert backups.check(repo, out=io.StringIO(), errors=errors) == 1
    report = errors.getvalue()
    for expected in (
        "files-backup-ssd.service: differs",
        "backups/profiles.toml: differs",
        "backups/MANIFEST.toml: differs",
        "backups/backups-backup@.timer: missing",
        "stale-backup-ssd.service: stale generated backup file",
        "stale-backup@.timer: stale generated backup file",
        "retired/profiles.toml: stale generated backup file",
    ):
        assert expected in report, (expected, report)

    written, removed = backups.render(repo)
    assert written == [
        "units/materia/state/components/backups/MANIFEST.toml",
        "units/materia/state/components/backups/backups-backup@.timer",
        "units/materia/state/components/backups/files-backup-ssd.service",
        "units/materia/state/components/backups/profiles.toml",
    ]
    assert removed == [
        "units/materia/state/components/backups/stale-backup-ssd.service",
        "units/materia/state/components/backups/stale-backup@.timer",
        "units/materia/state/components/retired/profiles.toml",
    ]
    assert not stale_service.exists()
    assert not stale_timer.exists()
    assert not stale_profile.exists()
    assert backups.render(repo) == ([], [])
    assert backups.check(repo, out=io.StringIO(), errors=io.StringIO()) == 0


def test_manifest_rendering_preserves_hand_written_rows_and_is_idempotent(
    repo_root: Path,
) -> None:
    manifest_rel = "units/materia/state/components/backups/MANIFEST.toml"
    committed = (repo_root / manifest_rel).read_text(encoding="utf-8")
    component = backups.BACKUP_SPEC.components[0]
    entries = backups.render_manifest_entries(component)
    assert backups.apply_manifest_entries(committed, entries) == committed
    assert 'Service = "files-backup-ssd.service"' in committed
    updated = backups.apply_manifest_entries(committed + "\n# hand note\n", entries)
    assert updated.count(backups.MANIFEST_BEGIN) == 1
    assert updated.endswith("# END GENERATED BACKUP SERVICES\n\n# hand note\n")
    assert "files-backup-ssd.service" in updated
    assert 'Service = "files-backup-hdd.service"' in updated
    assert 'RestartedBy = ["files-backup-ssd.service", "profiles.toml"]' in updated


def test_stale_generated_block_in_old_component_manifest_is_removed(
    repo_root: Path, tmp_path: Path
) -> None:
    repo = _fixture_repo(tmp_path, repo_root)
    old_manifest = repo / "units/materia/state/components/syncthing/MANIFEST.toml"
    old_manifest.parent.mkdir(parents=True, exist_ok=True)
    old_manifest.write_text(
        '# Hand-maintained\n[[Services]]\nService = "syncthing.service"\n\n'
        f'{backups.MANIFEST_BEGIN}\n[[Services]]\nService = "files-backup-ssd.service"\n'
        f"{backups.MANIFEST_END}\n",
        encoding="utf-8",
    )
    errors = io.StringIO()
    assert backups.check(repo, out=io.StringIO(), errors=errors) == 1
    assert "MANIFEST.toml: differs" in errors.getvalue()
    written, _ = backups.render(repo)
    assert "units/materia/state/components/syncthing/MANIFEST.toml" in written
    cleaned = old_manifest.read_text(encoding="utf-8")
    assert backups.MANIFEST_BEGIN not in cleaned
    assert 'Service = "syncthing.service"' in cleaned
    assert backups.check(repo, out=io.StringIO(), errors=io.StringIO()) == 0


def test_backups_cli_checks_and_renders_a_fixture_repo(
    repo_root: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = _fixture_repo(tmp_path, repo_root)
    assert main(["backups", "check", "--repo", str(repo)]) == 0
    assert "36 generated backup file(s) match" in capsys.readouterr().out

    profile = repo / "units/materia/state/components/backups/profiles.toml"
    profile.write_text(profile.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    assert main(["backups", "check", "--repo", str(repo)]) == 1
    captured = capsys.readouterr()
    assert "backups/profiles.toml: differs" in captured.err
    assert main(["backups", "render", "--repo", str(repo)]) == 0
    assert "wrote units/materia/state/components/backups/profiles.toml" in capsys.readouterr().out
    assert main(["backups", "check", "--repo", str(repo)]) == 0
    capsys.readouterr()
    assert main(["backups", "render", "--repo", str(repo)]) == 0
    assert "already match the spec" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        main(["backups"])
