"""Resticprofile v2 component profiles and real parser rendering."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from homelab.materia.source import load_toml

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
EXPECTED_PROFILES: dict[str, dict[str, list[str]]] = {
    "agent": {
        "feeds": ["/raw/email", "/raw/calendar", "/state/agent/feeds"],
        "agent-local": ["/state/agent/local"],
    },
    "beszel": {"beszel": ["/state/beszel"]},
    "host-jobs": {
        "wallpapers": ["/raw/wallpapers"],
        "github": ["/raw/github"],
        "home": ["/state/home"],
    },
    "immich": {"photos": ["/raw/photos", "/state/immich"]},
    "navidrome": {"music": ["/raw/music", "/state/navidrome"]},
    "opdshelf": {"books": ["/raw/books", "/state/opdshelf"]},
    "syncthing": {"files": ["/raw/files", "/state/syncthing"]},
    "warpgate": {"warpgate": ["/state/warpgate"]},
}


def _has_copy_section(value: Any) -> bool:
    if isinstance(value, dict):
        return "copy" in value or any(_has_copy_section(item) for item in value.values())
    if isinstance(value, list):
        return any(_has_copy_section(item) for item in value)
    return False


def test_component_profiles_share_v2_target_mixins_and_declare_33_profiles(
    state_root: Path,
) -> None:
    components_dir = state_root / "components"
    files = sorted(components_dir.glob("*/profiles.toml"))
    assert [path.parent.name for path in files] == sorted(EXPECTED_PROFILES)
    first_mixins: dict[str, Any] | None = None
    total = 0
    for path in files:
        component = path.parent.name
        data = load_toml(path)
        assert data.get("version") == "2", f'{path}: missing version = "2"'
        assert set(data) == {"version", "mixins", "profiles"}, (
            f"{path}: unexpected keys {sorted(data)}"
        )
        assert not _has_copy_section(data), f"{path}: contains a copy section"
        mixins = data["mixins"]
        assert set(mixins) == set(TARGETS), f"{path}: mixins {sorted(mixins)}"
        for target in TARGETS:
            mixin = mixins[target]
            assert mixin["repository"] == REPOSITORIES[target], (path, target)
            assert ("env-file" in mixin) == (target == "r2"), (path, target)
            assert mixin["password-file"] == RESTIC_PASSWORD, (path, target)
            assert mixin["cache-dir"] == "/var/cache/restic", (path, target)
            assert {"backup", "retention", "check"} <= set(mixin), (path, target)
        if first_mixins is None:
            first_mixins = mixins
        else:
            assert mixins == first_mixins, f"{component}: target mixins differ"
        profiles = data["profiles"]
        wanted: dict[str, tuple[str, str, list[str]]] = {}
        for service, sources in EXPECTED_PROFILES[component].items():
            for target in TARGETS:
                wanted[f"{service}-{target}"] = (target, service, sources)
        assert set(profiles) == set(wanted), f"{path}: profiles {sorted(profiles)}"
        for name, (target, service, sources) in wanted.items():
            profile = profiles[name]
            assert set(profile) == {"use", "backup"}, (path, name, sorted(profile))
            assert profile["use"] == [{"name": target, "UNIT": service}], (path, name)
            assert profile["backup"] == {"source": sources}, (path, name)
            total += 1
    assert total == 33, f"expected 33 profiles, found {total}"


def test_resticprofile_renders_and_shows_every_component_profile(
    state_root: Path,
) -> None:
    resticprofile = shutil.which("resticprofile")
    if resticprofile is None:
        pytest.skip("resticprofile is not on PATH (CI installs it)")

    for component in sorted(EXPECTED_PROFILES):
        config = state_root / "components" / component / "profiles.toml"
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
        expected_names = {
            f"{service}-{target}" for service in EXPECTED_PROFILES[component] for target in TARGETS
        }
        assert available == expected_names, f"{config}: parsed profiles differ"
        for service, sources in EXPECTED_PROFILES[component].items():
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
                if target == "r2":
                    assert "env-file:" in output and R2_ENV_FILE in output, profile
                else:
                    assert "env-file:" not in output, profile
