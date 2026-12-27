"""Validate the named source layout: hosts, components, images and dotfiles.

There is no ``units/`` tree and no unit manifest. Each source kind is named by
its top-level directory and carries only its own source metadata.
"""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

ROLES = {
    "server": "smortress",
    "edge": "smoresnet",
    "laptop": "smorespro",
    "tang": "smorespi",
}
COMPONENT_ENTRIES = frozenset({"component.toml", "resources", "specs", "tests", "README.md"})
PROFILES = ("common", "personal", "work")
TARGETS = ("desktop-linux", "desktop-macos")
PACKAGES = ("boot", "control", "proxy", "sdlc", "testing")


def _load(path: Path) -> dict[str, Any]:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def test_named_top_level_source_layout(repo_root: Path) -> None:
    for name in (
        "components",
        "dotfiles",
        "docs",
        "hosts",
        "images",
        "packages",
        "secrets",
        "tofu",
    ):
        assert (repo_root / name).is_dir(), name
    assert not (repo_root / "units").exists()
    assert not (repo_root / "hosts.toml").exists()
    assert not list(repo_root.rglob("unit.toml"))


def test_host_metadata_names_roles_and_hostnames(repo_root: Path) -> None:
    host_dirs = sorted(path.name for path in (repo_root / "hosts").iterdir() if path.is_dir())
    assert set(host_dirs) == {*ROLES, "shared"}
    for role, hostname in ROLES.items():
        root = repo_root / "hosts" / role
        manifest = _load(root / "host.toml")
        assert manifest == {"role": role, "hostname": hostname}, role
        assert (root / "README.md").is_file(), role
        assert (root / "runbook.md").is_file(), role
        assert (root / "boot").is_dir(), role
        assert not (root / "state").exists(), role
        assert not (root / "host.toml").read_text(encoding="utf-8").count("smortress") > 1
    assert not (repo_root / "hosts/shared/host.toml").exists()
    assert (repo_root / "hosts/shared/README.md").is_file()
    for role in ("server", "edge", "laptop"):
        assert (repo_root / "hosts" / role / "image/Containerfile").is_file(), role
    assert not (repo_root / "hosts/tang/image").exists()


def test_components_carry_only_named_source_slots(repo_root: Path) -> None:
    components = repo_root / "components"
    names = sorted(path.name for path in components.iterdir() if path.is_dir())
    assert names
    for name in names:
        root = components / name
        entries = {path.name for path in root.iterdir()}
        assert entries <= COMPONENT_ENTRIES, (name, sorted(entries - COMPONENT_ENTRIES))
        assert "component.toml" in entries, name
        manifest = _load(root / "component.toml")
        assert isinstance(manifest.get("Hosts"), list) and manifest["Hosts"], name
        assert set(manifest["Hosts"]) <= set(ROLES), name
        assert (root / "resources").is_dir(), name
        assert not list(root.rglob("MANIFEST.toml")), name
        assert not list(root.glob("*-backup-*.service")), name
        assert not (root / "profiles.toml").exists(), name


def test_images_catalog_and_source_directories(repo_root: Path) -> None:
    catalog = _load(repo_root / "images/catalog.toml")
    assert catalog["app_repo"] == "ghcr.io/smores56/homelab"
    assert catalog["publish_plan_order"] == ["ffsclient", "github-capture", "recovery"]
    rows = catalog["images"]
    names = [row["name"] for row in rows]
    assert len(names) == len(set(names))
    assert {"ffsclient", "github-capture", "recovery", "immich-server", "agentgateway"} <= set(
        names
    )
    for name in catalog["publish_plan_order"]:
        assert (repo_root / "images" / name / "Containerfile").is_file(), name
    for child in sorted((repo_root / "images").iterdir()):
        if child.is_dir():
            assert (child / "Containerfile").is_file(), child.name
    assert (repo_root / "images/recovery/src/homelab/recovery").is_dir()
    assert (repo_root / "images/recovery/tests").is_dir()


def test_dotfiles_profiles_and_targets_are_named_sources(repo_root: Path) -> None:
    dotfiles = repo_root / "dotfiles"
    assert sorted(path.name for path in (dotfiles / "profiles").iterdir()) == sorted(PROFILES)
    assert sorted(path.name for path in (dotfiles / "targets").iterdir()) == sorted(TARGETS)
    for name in PROFILES:
        root = dotfiles / "profiles" / name
        assert (root / "home").is_dir(), name
        assert (root / f"mise.{name}.toml").is_file(), name
    for name in TARGETS:
        root = dotfiles / "targets" / name
        assert (root / "home").is_dir(), name
        assert (root / f"mise.{name}.toml").is_file(), name
    assert (dotfiles / "engine/pyproject.toml").is_file()
    assert (dotfiles / "engine/state").is_dir()
    for retired in ("common", "personal", "work", "desktop-linux", "desktop-macos"):
        assert not (dotfiles / retired).exists(), retired
    assert not (repo_root / "hosts/work").exists()


def test_packages_are_the_named_workspace_distributions(repo_root: Path) -> None:
    packages = repo_root / "packages"
    assert sorted(path.name for path in packages.iterdir() if path.is_dir()) == sorted(PACKAGES)
    expected = {
        "boot": "homelab-boot",
        "control": "homelab-control",
        "proxy": "homelab-proxy",
        "sdlc": "homelab-sdlc",
        "testing": "homelab-testing",
    }
    for name, distribution in expected.items():
        root = packages / name
        manifest = _load(root / "pyproject.toml")
        assert manifest["project"]["name"] == distribution, name
        assert (root / "src/homelab" / name).is_dir(), name
        assert (root / "tests").is_dir(), name
    forbidden = {
        "homelab-core",
        "homelab-tooling",
        "homelab-platform",
        "homelab-materia",
        "homelab-secrets",
        "homelab-tofu",
    }
    for path in sorted(repo_root.rglob("pyproject.toml")):
        if ".worktrees" in path.parts or ".venv" in path.parts:
            continue
        name = _load(path).get("project", {}).get("name")
        assert name not in forbidden, path
