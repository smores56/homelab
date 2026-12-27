"""Pure state renderer, digest resolution and CLI contracts."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from homelab.control.cli import main
from homelab.control.render import state

DIGESTS = {
    "ffsclient": "sha256:" + "1" * 64,
    "github-capture": "sha256:" + "2" * 64,
    "recovery": "sha256:" + "3" * 64,
}


def test_render_is_deterministic_and_copies_vault_byte_for_byte(repo_root: Path) -> None:
    first = state.render(repo_root, DIGESTS, require_digests=True)
    second = state.render(repo_root, DIGESTS, require_digests=True)
    assert first.files == second.files
    assert (
        first.files["secrets/vault.yml"].content == (repo_root / "secrets/vault.yml").read_bytes()
    )
    assert set(first.files) >= {"MANIFEST.toml", "secrets/vault.yml"}
    assert all(
        path == "MANIFEST.toml" or path == "secrets/vault.yml" or path.startswith("components/")
        for path in first.files
    )
    for relative, rendered in first.files.items():
        if not relative.startswith("components/"):
            continue
        if relative.endswith("MANIFEST.toml") or relative.endswith(
            (".service", ".timer", ".toml", ".sh")
        ):
            assert rendered.content


def test_digest_resolution_pins_every_built_image_reference(repo_root: Path) -> None:
    rendered = state.render(repo_root, DIGESTS, require_digests=True)
    text_by_path = {
        path: rendered.files[path].content.decode("utf-8")
        for path in (
            "components/collectors/ffsclient-history.service",
            "components/gateway/recovery.container",
            "components/host-jobs/github-capture.service",
        )
    }
    assert (
        "ghcr.io/smores56/homelab/ffsclient@" + DIGESTS["ffsclient"]
        in text_by_path["components/collectors/ffsclient-history.service"]
    )
    assert (
        "ghcr.io/smores56/homelab/recovery@" + DIGESTS["recovery"]
        in text_by_path["components/gateway/recovery.container"]
    )
    assert (
        "ghcr.io/smores56/homelab/github-capture@" + DIGESTS["github-capture"]
        in text_by_path["components/host-jobs/github-capture.service"]
    )
    for text in text_by_path.values():
        assert "ghcr.io/smores56/homelab/ffsclient:latest" not in text
        assert "ghcr.io/smores56/homelab/github-capture:latest" not in text
        assert "ghcr.io/smores56/homelab/recovery:latest" not in text

    with pytest.raises(state.StateRenderError, match="built image ffsclient is unresolved"):
        state.render(repo_root, {}, require_digests=True)
    with pytest.raises(state.StateRenderError, match="unknown built image"):
        state.render(repo_root, {"other": "sha256:" + "0" * 64})


def test_generated_manifests_and_backup_outputs_are_renderer_owned(repo_root: Path) -> None:
    result = state.render(repo_root)
    root = result.files["MANIFEST.toml"].content.decode("utf-8")
    assert 'Components = ["gateway", "websites"]' in root
    assert "agent" in root
    assert "backups" in root
    backups_manifest = result.files["components/backups/MANIFEST.toml"].content.decode("utf-8")
    assert "BEGIN GENERATED BACKUP SERVICES" in backups_manifest
    assert "[profiles.files-ssd]" in result.files[
        "components/backups/profiles.toml"
    ].content.decode("utf-8")
    assert not (repo_root / "components/backups/resources/profiles.toml").exists()


def test_source_layout_check_rejects_generated_native_files(
    repo_root: Path, tmp_path: Path
) -> None:
    state.check_source_layout(repo_root)
    repo = tmp_path / "repo"
    (repo / "components" / "demo" / "resources").mkdir(parents=True)
    (repo / "components/demo/component.toml").write_text(
        'Hosts = ["server"]\nSecrets = []\n', encoding="utf-8"
    )
    (repo / "components/demo/resources/MANIFEST.toml").write_text("Secrets = []\n")
    with pytest.raises(state.StateRenderError, match="generated manifest"):
        state.check_source_layout(repo)


def test_state_cli_renders_and_checks(
    repo_root: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    digest_file = tmp_path / "digests.json"
    digest_file.write_text(json.dumps(DIGESTS), encoding="utf-8")
    assert main(["state", "check", "--repo", str(repo_root)]) == 0
    output = capsys.readouterr().out
    assert "deterministic native state" in output

    out_dir = tmp_path / "out"
    assert (
        main(
            [
                "state",
                "render",
                "--repo",
                str(repo_root),
                "--output",
                str(out_dir),
                "--image-digests",
                str(digest_file),
                "--require-digests",
            ]
        )
        == 0
    )
    assert (out_dir / "MANIFEST.toml").is_file()
    assert (out_dir / "secrets/vault.yml").read_bytes() == (
        repo_root / "secrets/vault.yml"
    ).read_bytes()
    assert any(
        "ghcr.io/smores56/homelab/recovery@" + DIGESTS["recovery"]
        in path.read_text(encoding="utf-8")
        for path in (out_dir / "components/gateway").glob("*.container")
    )
    assert main(["state", "render", "--repo", str(repo_root), "--output", str(out_dir)]) == 1
    assert "not empty" in capsys.readouterr().err
