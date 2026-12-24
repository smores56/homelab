"""Read-only parsing helpers for the hand-maintained native Materia source tree."""

from __future__ import annotations

import json
import re
import shlex
import tomllib
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

STATE_RELATIVE = Path("units/materia/state")
EXPECTED_HOSTS: dict[str, tuple[str, ...]] = {
    "smortress": (
        "opdshelf",
        "beszel",
        "navidrome",
        "syncthing",
        "immich",
        "agent-config",
        "agent",
        "zot",
        "host-jobs",
        "collectors",
        "backups",
        "wallpapers",
        "warpgate",
        "owner-secrets",
        "websites",
        "root-access",
    ),
    "smoresnet": ("gateway", "websites"),
    "smorespro": ("agent-config", "agent-laptop", "owner-secrets", "stremio", "syncthing-laptop"),
}
ALLOWED_ROOT_SECTIONS = frozenset(
    {"Hosts", "Roles", "Overrides", "Extensions", "Remotes", "Snippets"}
)
ALLOWED_COMPONENT_TOP_FIELDS = frozenset(
    {"Defaults", "Settings", "Services", "Scripts", "Secrets", "Snippets"}
)
SERVICE_FIELDS = frozenset(
    {
        "Service",
        "Type",
        "State",
        "Disabled",
        "Oneshot",
        "Timeout",
        "RestartedBy",
        "ReloadedBy",
    }
)
SERVICE_STATES = frozenset({"normal", "lazy", "inert"})
UNIT_SUFFIXES = frozenset({".service", ".timer", ".socket"})
QUADLET_SUFFIXES = frozenset(
    {".container", ".network", ".volume", ".pod", ".build", ".image", ".kube"}
)
SYSTEMD_UNIT_SUFFIXES = frozenset(
    {
        ".service",
        ".timer",
        ".socket",
        ".mount",
        ".path",
        ".target",
        ".slice",
        ".automount",
        ".swap",
        ".device",
    }
)
SCRIPT_SUFFIXES = frozenset({".sh"})
TEMPLATE_SUFFIXES = frozenset({".gotmpl"})
DATA_SUFFIXES = frozenset(
    {
        ".json",
        ".toml",
        ".yaml",
        ".yml",
        ".nft",
        ".conf",
        ".html",
        ".css",
        ".js",
        ".ts",
        ".svg",
        ".png",
        ".jpg",
        ".jpeg",
        ".ico",
        ".woff",
        ".woff2",
        ".txt",
    }
)
BINARY_SUFFIXES = frozenset({".png", ".jpg", ".jpeg", ".ico", ".woff", ".woff2"})
DATA_FILENAMES = frozenset({"Caddyfile", "bash"})
SECRET_TOKEN = re.compile(r"(?<![A-Za-z0-9_-])materia-[A-Za-z0-9][A-Za-z0-9_-]*")
# Component-scoped secrets whose runtime resources are already written for the
# rootful/owner-secrets/Fastmail split, but whose SOPS leaves cannot be added
# without the admin age identity that re-encrypts and MACs the central vault.
# Manifests must not declare these until that owner/operator migration lands.
OWNER_MIGRATION_SECRETS: dict[str, tuple[str, ...]] = {
    "collectors": (
        "collectors-fastmail-mail-password",
        "collectors-fastmail-calendar-password",
        "collectors-simplefin-access-url",
    ),
    "owner-secrets": (
        "github-token",
        "smortress-private-key",
        "opencode-server-password",
        "fastmail-caldav-password",
        "sops-age-key",
    ),
    "agent-laptop": (
        "agent-laptop-github-token",
        "agent-laptop-tinyfish-api-key",
    ),
}


def load_toml(path: Path) -> dict[str, Any]:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def component_names(state_root: Path) -> list[str]:
    return sorted(path.name for path in (state_root / "components").iterdir() if path.is_dir())


def expected_components() -> list[str]:
    return sorted({name for names in EXPECTED_HOSTS.values() for name in names})


@dataclass(frozen=True)
class UnitFile:
    """Parsed systemd/Quadlet unit-like file with duplicate-key preservation."""

    path: Path
    sections: dict[str, tuple[tuple[str, str], ...]]

    def values(self, section: str, key: str) -> tuple[str, ...]:
        return tuple(
            value for entry_key, value in self.sections.get(section, ()) if entry_key == key
        )

    def value(self, section: str, key: str) -> str | None:
        values = self.values(section, key)
        return values[0] if values else None

    def has_key(self, section: str, key: str) -> bool:
        return any(entry_key == key for entry_key, _ in self.sections.get(section, ()))


def parse_unit_file(path: Path) -> UnitFile:
    sections: dict[str, list[tuple[str, str]]] = {}
    current_section = ""
    logical = ""
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith(("#", ";")):
            continue
        logical = f"{logical} {line}" if logical else line
        if logical.endswith("\\"):
            logical = logical[:-1].rstrip()
            continue
        if logical.startswith("[") and logical.endswith("]"):
            current_section = logical[1:-1].strip()
            sections.setdefault(current_section, [])
            logical = ""
            continue
        if "=" in logical:
            key, value = logical.split("=", 1)
            sections.setdefault(current_section, []).append((key.strip(), value.strip()))
        logical = ""
    if logical:
        if logical.startswith("[") and logical.endswith("]"):
            current_section = logical[1:-1].strip()
            sections.setdefault(current_section, [])
        elif "=" in logical:
            key, value = logical.split("=", 1)
            sections.setdefault(current_section, []).append((key.strip(), value.strip()))
    return UnitFile(
        path=path,
        sections={section: tuple(entries) for section, entries in sections.items()},
    )


def environment_assignments(raw_value: str) -> dict[str, str]:
    try:
        tokens = shlex.split(raw_value, posix=True)
    except ValueError:
        tokens = [raw_value]
    assignments: dict[str, str] = {}
    for token in tokens:
        if "=" not in token:
            continue
        key, value = token.split("=", 1)
        assignments[key] = value
    return assignments


def unit_environment(unit: UnitFile, section: str = "Container") -> dict[str, str]:
    environment: dict[str, str] = {}
    for raw_value in unit.values(section, "Environment"):
        environment.update(environment_assignments(raw_value))
    return environment


def template_name(name: str) -> str | None:
    """Map a systemd template instance (`x@instance.timer`) to its template resource."""

    path = PurePosixPath(name)
    base = path.name
    if "@" not in base or "@." in base:
        return None
    at = base.index("@")
    dot = base.rfind(".")
    if dot <= at:
        return None
    return path.with_name(base[: at + 1] + base[dot:]).as_posix()


def is_safe_relative_resource(name: str) -> bool:
    if not isinstance(name, str) or not name.strip():
        return False
    path = PurePosixPath(name)
    return not path.is_absolute() and ".." not in path.parts and name not in {".", ""}


def resolve_resource(component_dir: Path, name: str) -> Path | None:
    if not isinstance(name, str) or not name.strip():
        return None
    candidates = [name, f"{name}.gotmpl"]
    template = template_name(name)
    if template is not None:
        candidates.extend((template, f"{template}.gotmpl"))
    for candidate in candidates:
        if not candidate:
            continue
        path = PurePosixPath(candidate)
        if path.is_absolute() or ".." in path.parts:
            continue
        target = component_dir.joinpath(*path.parts)
        if target.is_file():
            return target
    return None


def resource_files(component_dir: Path) -> list[str]:
    return sorted(
        path.relative_to(component_dir).as_posix()
        for path in component_dir.rglob("*")
        if path.is_file() and path.relative_to(component_dir).as_posix() != "MANIFEST.toml"
    )


def classify_resource(relative_path: str) -> str:
    path = PurePosixPath(relative_path)
    suffix = path.suffix
    if suffix in QUADLET_SUFFIXES:
        return "quadlet"
    if suffix in SYSTEMD_UNIT_SUFFIXES:
        return "systemd-unit"
    if suffix in SCRIPT_SUFFIXES:
        return "script"
    if suffix in TEMPLATE_SUFFIXES:
        return "template"
    if suffix in DATA_SUFFIXES or path.name in DATA_FILENAMES:
        return "data"
    if suffix == ".md" and path.name == "AGENTS.md" and "templates" in path.parts:
        return "data"
    return "unknown"
