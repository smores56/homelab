"""Resticprofile v2 grouped backup profiles and real parser rendering."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from homelab.control.inventory.materia_source import load_toml

TARGETS = ("ssd", "hdd", "r2")
RESTIC_PASSWORD = "/run/homelab/secrets/restic-password.yaml"
R2_ENV_FILE = "/run/homelab/secrets/r2-credentials.yaml"
REPOSITORIES = {
    "ssd": "/var/lib/restic/ssd/restic",
    "hdd": "/var/lib/restic/hdd/restic",
    "r2": (
        "s3:https://385f7d47e2e8438fbda5d6f76d760434.r2.cloudflarestorage.com/"
        "homelab-restic/smortress"
    ),
}
EXPECTED_SERVICES: dict[str, list[str]] = {
    "files": ["/raw/files", "/state/syncthing"],
    "photos": ["/raw/photos", "/state/immich"],
    "books": ["/raw/books", "/state/opdshelf"],
    "beszel": ["/state/beszel"],
    "music": ["/raw/music", "/state/navidrome"],
    "wallpapers": ["/raw/wallpapers"],
    "github": ["/raw/github"],
    "feeds": [
        "/raw/email",
        "/raw/calendar",
        "/raw/finance",
        "/raw/history",
        "/raw/sdlc",
        "/state/collectors",
    ],
    "agent-local": ["/state/agent/local"],
    "agent-coding": ["/state/agent/coding"],
    "zot": ["/state/zot"],
}
EXPECTED_EXCLUDES = (
    "/cache/**",
    "/var/lib/cache/**",
    "/var/home/smores/**",
    "/state/agent/*/.cache/**",
    "/state/agent/*/.local/share/mise/**",
    "/state/agent/*/.local/state/mise/**",
    "/state/agent/*/browser-profile/**",
    "/state/agent/*/downloads/**",
    "/state/zot/blobs/**",
)


def _has_copy_section(value: Any) -> bool:
    if isinstance(value, dict):
        return "copy" in value or any(_has_copy_section(item) for item in value.values())
    if isinstance(value, list):
        return any(_has_copy_section(item) for item in value)
    return False


def test_grouped_component_profiles_share_v2_target_mixins_and_declare_33_profiles(
    state_root: Path,
) -> None:
    components_dir = state_root / "components"
    files = sorted(components_dir.glob("*/profiles.toml"))
    assert [path.relative_to(state_root).as_posix() for path in files] == [
        "components/backups/profiles.toml"
    ]
    path = files[0]
    data = load_toml(path)
    assert data.get("version") == "2"
    assert set(data) == {"version", "mixins", "profiles"}
    assert not _has_copy_section(data)
    mixins = data["mixins"]
    assert set(mixins) == set(TARGETS)
    for target in TARGETS:
        mixin = mixins[target]
        assert mixin["repository"] == REPOSITORIES[target]
        assert ("env-file" in mixin) == (target == "r2")
        assert mixin["password-file"] == RESTIC_PASSWORD
        assert mixin["cache-dir"] == "/var/cache/restic"
        assert {"backup", "retention", "check"} <= set(mixin)
        assert mixin["backup"]["exclude"] == list(EXPECTED_EXCLUDES)
        assert mixin["retention"]["keep-daily"] == 14
        assert mixin["retention"]["keep-weekly"] == 8
        assert mixin["retention"]["keep-monthly"] == 12
        assert mixin["backup"]["check-after"] is True
        assert mixin["check"]["read-data-subset"] == "1/30"
    profiles = data["profiles"]
    wanted: dict[str, tuple[str, str, list[str]]] = {}
    for service, sources in EXPECTED_SERVICES.items():
        for target in TARGETS:
            wanted[f"{service}-{target}"] = (target, service, sources)
    assert set(profiles) == set(wanted), f"profiles {sorted(profiles)}"
    assert len(profiles) == 33
    for name, (target, service, sources) in wanted.items():
        profile = profiles[name]
        assert set(profile) == {"use", "backup"}
        assert profile["use"] == [{"name": target, "UNIT": service}]
        expected_backup = {"source": sources}
        if service in {"agent-local", "agent-coding"}:
            kind = service.partition("-")[2]
            expected_backup["exclude"] = [
                f"/state/agent/{kind}/.local/share/mise",
                f"/state/agent/{kind}/.cache",
                f"/state/agent/{kind}/.local/state/mise",
            ]
        assert profile["backup"] == expected_backup


@pytest.mark.skipif(shutil.which("resticprofile") is None, reason="resticprofile is not installed")
def test_resticprofile_renders_and_shows_every_grouped_profile(state_root: Path) -> None:
    resticprofile = shutil.which("resticprofile")
    assert resticprofile is not None
    config = state_root / "components" / "backups" / "profiles.toml"
    completed = subprocess.run(
        [resticprofile, "--config", str(config), "profiles"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    available = {
        match.group(1)
        for line in completed.stdout.splitlines()
        if (match := re.match(r"^\s{2}([a-z0-9-]+):", line))
    }
    expected_names = {f"{service}-{target}" for service in EXPECTED_SERVICES for target in TARGETS}
    assert available == expected_names
    for service, sources in EXPECTED_SERVICES.items():
        for target in TARGETS:
            profile = f"{service}-{target}"
            shown = subprocess.run(
                [
                    resticprofile,
                    "--config",
                    str(config),
                    "--name",
                    profile,
                    "show",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            assert shown.returncode == 0, (profile, shown.stderr)
            output = shown.stdout
            assert f"profile {profile}:" in output, profile
            assert "repository:" in output and REPOSITORIES[target] in output, profile
            assert "password-file:" in output and RESTIC_PASSWORD in output, profile
            assert "cache-dir:" in output and "/var/cache/restic" in output, profile
            assert re.search(r"^\s+initialize:\s+true$", output, re.MULTILINE), profile
            assert "host:" in output and "smortress" in output, profile
            assert re.search(r"^\s+one-file-system:\s+true$", output, re.MULTILINE), profile
            assert re.search(r"^\s+check-after:\s+true$", output, re.MULTILINE), profile
            assert re.search(r"^\s+after-backup:\s+true$", output, re.MULTILINE), profile
            assert re.search(r"^\s+prune:\s+true$", output, re.MULTILINE), profile
            assert re.search(r"^\s+keep-daily:\s+14$", output, re.MULTILINE), profile
            assert re.search(r"^\s+keep-weekly:\s+8$", output, re.MULTILINE), profile
            assert re.search(r"^\s+keep-monthly:\s+12$", output, re.MULTILINE), profile
            assert re.search(r"^\s+read-data-subset:\s+1/30$", output, re.MULTILINE), profile
            assert f"unit:{service}" in output, profile
            assert "verified" in output, profile
            assert f"unit:{service},verified" in output, profile
            for source in sources:
                assert source in output, (profile, source)
            for pattern in EXPECTED_EXCLUDES:
                assert pattern in output, (profile, pattern)
            if target == "r2":
                assert "env-file:" in output and R2_ENV_FILE in output, profile
            else:
                assert "env-file:" not in output, profile
