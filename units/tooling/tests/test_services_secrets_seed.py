"""Behavior tests for the boot secrets-seed command."""

from __future__ import annotations

import grp
import json
import os
import pwd
import stat
import subprocess
import sys
from pathlib import Path

TESTS = Path(__file__).resolve().parent
REPO = TESTS.parents[2]


def run_cli(
    command: str,
    *args: str,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    child = os.environ.copy()
    source = str(REPO / "units" / "tooling" / "src")
    existing = child.get("PYTHONPATH", "")
    child["PYTHONPATH"] = os.pathsep.join(part for part in (source, existing) if part)
    if env:
        child.update(env)
    return subprocess.run(
        [sys.executable, "-m", "homelab.tooling.cli", command, *args],
        cwd=REPO,
        env=child,
        capture_output=True,
        text=True,
        check=False,
    )


def write_stub(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def make_seed_fixture(tmp_path: Path) -> dict[str, Path]:
    baked = tmp_path / "baked"
    dst = tmp_path / "dst"
    retired = tmp_path / "retired"
    manifest = tmp_path / "etc" / "homelab" / "secrets.manifest"
    index = tmp_path / "index.json"
    baked.mkdir()
    dst.mkdir()
    (dst / "old.yaml").write_text("old\n", encoding="utf-8")
    (dst / "boot.json").write_text("old-boot\n", encoding="utf-8")
    (baked / "vault.yml").write_text("vault-image\n", encoding="utf-8")
    outputs = [
        {
            "name": "restic-password.yaml",
            "bundle": "vault.yml",
            "key": "hosts.server.restic.password",
            "uid": "root",
            "gid": "root",
            "mode": "0400",
            "output": "value",
        },
        {
            "name": "notifications.yaml",
            "bundle": "vault.yml",
            "key": "hosts.server.notifications",
            "uid": "root",
            "gid": "root",
            "mode": "0400",
            "output": "document",
        },
    ]
    index.write_text(
        json.dumps(
            {
                "bundles": {row["name"]: row["bundle"] for row in outputs},
                "outputs": outputs,
            }
        ),
        encoding="utf-8",
    )
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    index_bin = bin_dir / "secrets-index"
    write_stub(
        index_bin,
        f"#!/bin/sh\nexec '{sys.executable}' '{REPO / 'units' / 'tooling' / 'src' / 'homelab' / 'tooling' / 'secrets.py'}' \"$@\"\n",
    )
    return {
        "baked": baked,
        "dst": dst,
        "retired": retired,
        "manifest": manifest,
        "index": index,
        "index_bin": index_bin,
    }


def seed_env(fixture: dict[str, Path], **extra: str) -> dict[str, str]:
    env = {
        "SMORTRESS_SECRETS_BAKED": str(fixture["baked"]),
        "SMORTRESS_SECRETS_SRC": str(fixture["dst"]),
        "SMORTRESS_SECRETS_IMAGE_INDEX": str(fixture["index"]),
        "HOMELAB_SECRETS_MANIFEST": str(fixture["manifest"]),
        "SMORTRESS_SECRETS_RETIRED": str(fixture["retired"]),
        "SMORTRESS_INDEX_BIN": str(fixture["index_bin"]),
    }
    env.update(extra)
    return env


def test_boot_seed_copies_missing_vault_once_and_retires_old_boot_bundle(tmp_path: Path) -> None:
    fixture = make_seed_fixture(tmp_path)
    result = run_cli("secrets-seed", env=seed_env(fixture))
    assert result.returncode == 0, result.stderr
    assert "seeded 1 ciphertext file(s)" in result.stderr
    assert "retired 2 unlisted ciphertext file(s)" in result.stderr
    assert "replaced" in result.stderr
    dst = fixture["dst"]
    assert (dst / "vault.yml").read_text(encoding="utf-8") == "vault-image\n"
    assert stat.S_IMODE((dst / "vault.yml").stat().st_mode) == 0o600
    assert stat.S_IMODE(dst.stat().st_mode) == 0o700
    assert not (dst / "old.yaml").exists()
    assert not (dst / "boot.json").exists()
    retired_files = sorted(
        path.name
        for path in fixture["retired"].rglob("*")
        if path.is_file() and not path.name.startswith(".")
    )
    assert retired_files == ["boot.json", "old.yaml"]
    manifest = fixture["manifest"]
    assert manifest.read_text(encoding="utf-8").splitlines() == [
        "restic-password.yaml vault.yml hosts.server.restic.password root root 0400 value",
        "notifications.yaml vault.yml hosts.server.notifications root root 0400 document",
    ]

    second = run_cli("secrets-seed", env=seed_env(fixture))
    assert second.returncode == 0, second.stderr
    assert "seeded" not in second.stderr
    assert "retired" not in second.stderr
    assert "replaced" not in second.stderr
    assert (dst / "vault.yml").read_text(encoding="utf-8") == "vault-image\n"


def test_staged_vault_rotation_is_never_overwritten(tmp_path: Path) -> None:
    fixture = make_seed_fixture(tmp_path)
    (fixture["dst"] / "vault.yml").write_text("vault-rotated\n", encoding="utf-8")
    result = run_cli("secrets-seed", env=seed_env(fixture))
    assert result.returncode == 0, result.stderr
    assert "seeded" not in result.stderr
    assert "retired 2 unlisted ciphertext file(s)" in result.stderr
    assert (fixture["dst"] / "vault.yml").read_text(encoding="utf-8") == "vault-rotated\n"
    assert "vault.yml" in fixture["manifest"].read_text(encoding="utf-8")


def test_rollback_restores_retired_set_and_removes_empty_run(tmp_path: Path) -> None:
    fixture = make_seed_fixture(tmp_path)
    manifest = fixture["manifest"]
    manifest.parent.mkdir(parents=True)
    manifest.write_text("old manifest\n", encoding="utf-8")
    assert run_cli("secrets-seed", env=seed_env(fixture)).returncode == 0
    result = run_cli("secrets-seed", "--rollback", env=seed_env(fixture))
    assert result.returncode == 0, result.stderr
    assert "restored the ciphertext retired in" in result.stderr
    assert "preserved 1 active ciphertext file(s)" in result.stderr
    dst = fixture["dst"]
    assert (dst / "old.yaml").read_text(encoding="utf-8") == "old\n"
    assert (dst / "boot.json").read_text(encoding="utf-8") == "old-boot\n"
    assert not (dst / "vault.yml").exists()
    assert manifest.read_text(encoding="utf-8") == "old manifest\n"
    assert not [
        path
        for path in fixture["retired"].rglob("*")
        if path.is_dir() and not path.name.startswith(".")
    ]
    assert len(list(fixture["retired"].rglob("vault.yml"))) == 1


def test_rollback_leaves_a_ciphertext_set_the_decrypt_accepts(tmp_path: Path) -> None:
    fixture = make_seed_fixture(tmp_path)
    manifest = fixture["manifest"]
    manifest.parent.mkdir(parents=True)
    user = pwd.getpwuid(os.getuid()).pw_name
    group = grp.getgrgid(os.getgid()).gr_name
    old_manifest = (
        f"restic-password.yaml boot.json hosts.server.restic.password {user} {group} 0400 value\n"
        f"old-widget.yaml old.yaml hosts.server.restic.password {user} {group} 0400 value\n"
    )
    manifest.write_text(old_manifest, encoding="utf-8")
    assert run_cli("secrets-seed", env=seed_env(fixture)).returncode == 0
    assert run_cli("secrets-seed", "--rollback", env=seed_env(fixture)).returncode == 0
    assert manifest.read_text(encoding="utf-8") == old_manifest

    fake_sops = tmp_path / "sops"
    write_stub(fake_sops, "#!/bin/sh\nprintf 'synthetic-old-value\\n'\n")
    age = tmp_path / "age"
    age.write_text("AGE-SECRET-KEY-TEST\n", encoding="utf-8")
    run_dir = tmp_path / "decrypted"
    result = run_cli(
        "sops-decrypt",
        env={
            "SMORTRESS_SECRETS_SRC": str(fixture["dst"]),
            "SMORTRESS_SECRETS_DST": str(run_dir),
            "HOMELAB_SECRETS_MANIFEST": str(manifest),
            "SMORTRESS_AGE_KEY": str(age),
            "SOPS_BIN": str(fake_sops),
        },
    )
    assert result.returncode == 0, result.stderr
    assert (run_dir / "restic-password.yaml").read_text(encoding="utf-8") == (
        "synthetic-old-value\n"
    )


def test_rollback_fails_with_no_retired_set(tmp_path: Path) -> None:
    fixture = make_seed_fixture(tmp_path)
    result = run_cli("secrets-seed", "--rollback", env=seed_env(fixture))
    assert result.returncode == 1
    assert "no retired ciphertext to restore" in result.stderr


def test_rollback_ignores_an_empty_retirement_run_and_leaves_active_files(
    tmp_path: Path,
) -> None:
    fixture = make_seed_fixture(tmp_path)
    empty = fixture["retired"] / "20260101T000000Z.empty"
    empty.mkdir(parents=True)
    result = run_cli("secrets-seed", "--rollback", env=seed_env(fixture))
    assert result.returncode == 1
    assert "no retired ciphertext to restore" in result.stderr
    assert (fixture["dst"] / "old.yaml").read_text(encoding="utf-8") == "old\n"
    assert (fixture["dst"] / "boot.json").read_text(encoding="utf-8") == "old-boot\n"
    assert empty.is_dir()
    assert not [path for path in fixture["retired"].iterdir() if path.name.startswith(".removed-")]


def test_rollback_refuses_to_overwrite_a_current_ciphertext(tmp_path: Path) -> None:
    fixture = make_seed_fixture(tmp_path)
    assert run_cli("secrets-seed", env=seed_env(fixture)).returncode == 0
    (fixture["dst"] / "old.yaml").write_text("newer\n", encoding="utf-8")
    result = run_cli("secrets-seed", "--rollback", env=seed_env(fixture))
    assert result.returncode == 1
    assert "refusing to overwrite" in result.stderr
    assert (fixture["dst"] / "old.yaml").read_text(encoding="utf-8") == "newer\n"


def test_rollback_uses_the_latest_retirement_run(tmp_path: Path) -> None:
    fixture = make_seed_fixture(tmp_path)
    retired = fixture["retired"]
    old_run = retired / "20240101T000000Z.aaaaaa"
    new_run = retired / "20250101T000000Z.bbbbbb"
    empty_newest = retired / "20260101T000000Z.cccccc"
    old_run.mkdir(parents=True)
    new_run.mkdir(parents=True)
    empty_newest.mkdir(parents=True)
    (old_run / "old.yaml").write_text("older\n", encoding="utf-8")
    (new_run / "old.yaml").write_text("newer\n", encoding="utf-8")
    (fixture["dst"] / "old.yaml").unlink()
    (fixture["dst"] / "boot.json").unlink()
    result = run_cli("secrets-seed", "--rollback", env=seed_env(fixture))
    assert result.returncode == 0, result.stderr
    assert (fixture["dst"] / "old.yaml").read_text(encoding="utf-8") == "newer\n"
    assert not new_run.exists()
    assert old_run.exists()
    assert empty_newest.exists()


def test_manifest_falls_back_to_image_manifest_without_an_index(tmp_path: Path) -> None:
    fixture = make_seed_fixture(tmp_path)
    for path in fixture["baked"].iterdir():
        path.unlink()
    image_manifest = tmp_path / "image.manifest"
    image_manifest.write_text("fallback line\n", encoding="utf-8")
    env = seed_env(
        fixture,
        SMORTRESS_SECRETS_IMAGE_INDEX=str(tmp_path / "absent-index.json"),
        SMORTRESS_SECRETS_IMAGE_MANIFEST=str(image_manifest),
        SMORTRESS_INDEX_BIN=str(tmp_path / "absent-index-bin"),
    )
    result = run_cli("secrets-seed", env=env)
    assert result.returncode == 0, result.stderr
    manifest = fixture["manifest"]
    assert manifest.read_text(encoding="utf-8") == "fallback line\n"
    assert stat.S_IMODE(manifest.stat().st_mode) == 0o644
    assert not fixture["retired"].exists()


def test_seed_is_a_noop_when_the_image_carries_nothing_to_install(tmp_path: Path) -> None:
    fixture = make_seed_fixture(tmp_path)
    for directory in (fixture["baked"], fixture["dst"]):
        for path in directory.iterdir():
            path.unlink()
    env = seed_env(
        fixture,
        SMORTRESS_SECRETS_IMAGE_INDEX=str(tmp_path / "absent-index.json"),
        SMORTRESS_SECRETS_IMAGE_MANIFEST=str(tmp_path / "absent.manifest"),
        SMORTRESS_INDEX_BIN=str(tmp_path / "absent-index-bin"),
    )
    env["SMORTRESS_SECRETS_SRC"] = str(tmp_path / "fresh-dst")
    result = run_cli("secrets-seed", env=env)
    assert result.returncode == 0, result.stderr
    assert not (tmp_path / "fresh-dst").exists()
    assert not fixture["manifest"].exists()


def test_bundles_failure_skips_retirement_but_still_renders_manifest(tmp_path: Path) -> None:
    fixture = make_seed_fixture(tmp_path)
    flaky = tmp_path / "bin" / "flaky-index"
    real_wrapper = fixture["index_bin"]
    write_stub(
        flaky,
        f"""#!/bin/sh
if [ "$1" = bundles ]; then exit 7; fi
exec "{real_wrapper}" "$@"
""",
    )
    result = run_cli("secrets-seed", env=seed_env(fixture, SMORTRESS_INDEX_BIN=str(flaky)))
    assert result.returncode == 0, result.stderr
    assert (fixture["dst"] / "old.yaml").exists()
    assert (fixture["dst"] / "boot.json").exists()
    assert not fixture["retired"].exists()
    assert fixture["manifest"].is_file()


def test_manifest_render_failure_propagates_and_cleans_its_temp(tmp_path: Path) -> None:
    fixture = make_seed_fixture(tmp_path)
    broken = tmp_path / "bin" / "broken-index"
    write_stub(broken, "#!/bin/sh\nexit 9\n")
    result = run_cli("secrets-seed", env=seed_env(fixture, SMORTRESS_INDEX_BIN=str(broken)))
    assert result.returncode == 9
    assert not fixture["manifest"].exists()
    manifest_dir = fixture["manifest"].parent
    assert not list(manifest_dir.glob(".secrets.manifest.*"))
