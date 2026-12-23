"""Derived plane catalog, change-impact report and structural plane guards.

Every tracked path maps to one or more delivery targets -- bootc host/module,
shared boot contract, sysext layer, Materia component/state, mise/user, tofu,
app image or CI-only -- or is reported unowned. Classification is derived from
the repository's declarations: host module selections, module manifests and
layers, the host boot allowlists, Materia components, dotfiles profiles, tofu
state and the image catalog. Nothing here restates a host file list by hand.

The same module owns the structural guards: declared boot scope growth without
a boot-allowlist edit, layer manifests and `/etc` rejection, strict file-path
disjointness across the bootc image and sysext layers, wrong-plane payloads,
and cross-domain user reads of the machine tree.
"""

from __future__ import annotations

import fnmatch
import glob
import json
import os
import posixpath
import re
import shlex
import subprocess
import sys
import tomllib
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NoReturn

from homelab.tooling import _catalog
from homelab.tooling._core import ToolError, glob_match, repo_root, run_command
from homelab.tooling._publish import DerivationError, parse_payload_rows
from homelab.tooling.modules import (
    HOSTS,
    ModuleError,
    boot_allowlist_path,
    boot_input_files,
    boot_patterns,
    declared_boot_patterns,
    expand_boot_pattern,
    load_boot_allowlist,
    load_catalog,
    load_selection,
    render_host_text,
)

REBOOT_ORDER = {"none": 0, "soft": 1, "full": 2}
HOST_REBOOT = {"server": "soft", "edge": "soft", "laptop": "full", "tang": "full"}
BOOT_PLANE = "bootc"
KNOWN_ROOT_FILES = frozenset(
    {
        ".containerignore",
        ".dockerignore",
        ".editorconfig",
        ".githooks/pre-push",
        ".gitignore",
        ".python-version",
        ".sops.yaml",
        ".yamllint.yaml",
        "AGENTS.md",
        "README.md",
        "mise.lock",
        "mise.toml",
        "pyproject.toml",
        "uv.lock",
        "units/mise.toml",
        "units/ruff.toml",
    }
)
USER_TOOL_NAMES = frozenset(
    {
        "zellij",
        "opencode",
        "ghostty",
        "syncthing",
        "jq",
        "yq",
        "imagemagick",
        "magick",
        "convert",
        "wl-copy",
        "wl-paste",
        "wl-clipboard",
        "ripgrep",
        "rg",
        "fd",
        "fzf",
        "bat",
        "eza",
        "zoxide",
        "difftastic",
        "lazygit",
        "yazi",
        "fuse",
        "fuse-libs",
    }
)
BOOT_CONTRACT_PACKAGES = frozenset(
    {
        "age",
        "greenboot",
        "openssh-server",
        "python3",
        "sops",
        "tang",
        "uv",
    }
)
RUNTIME_STAGE_PREFIXES = ("/run/", "/tmp/", "/var/tmp/", "/dev/")
RETIRED_DOTFILES_PROFILE = re.compile(r"^units/dotfiles/([^/]+)(?:/|$)")
CROSS_DOMAIN_LEGACY = {
    "dotfiles/engine/src/homelab/dotfiles/sudo.py": (
        "user-env sudo pin check still names the server checkout; the pins move "
        "behind a runtime contract when the root installer retires"
    ),
    "dotfiles/engine/src/homelab/dotfiles/secrets.py": (
        "shared central vault decryption for the user profile; tracked as "
        "cross-domain debt until secrets are projected for the user plane"
    ),
}


def _user_unit_roots(repo: Path) -> tuple[str, ...]:
    """Discover user-scope units without naming their tree in machine code."""
    roots: list[str] = []
    units_root = repo / "units"
    if not units_root.is_dir():
        return ()
    manifests: list[Path] = []
    for top in sorted(units_root.iterdir()):
        if not top.is_dir():
            continue
        manifest = top / "unit.toml"
        if manifest.is_file():
            manifests.append(manifest)
            continue
        for child in sorted(top.iterdir()):
            if not child.is_dir():
                continue
            manifest = child / "unit.toml"
            if manifest.is_file():
                manifests.append(manifest)
    for manifest in manifests:
        try:
            data = tomllib.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError):
            continue
        if data.get("scope") == "user":
            roots.append(manifest.parent.relative_to(repo).as_posix())
    return tuple(sorted(set(roots)))


def _user_toml_files(repo: Path) -> list[Path]:
    files: set[Path] = set()
    for root in _user_unit_roots(repo):
        files.update(path for path in (repo / root).rglob("*.toml") if path.is_file())
    return sorted(files)


class ChangeImpactError(Exception):
    """A diff, catalog or guard input could not be evaluated."""


@dataclass(frozen=True)
class Target:
    plane: str
    kind: str
    name: str
    artifacts: tuple[str, ...]
    reboot: str
    hosts: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "plane": self.plane,
            "kind": self.kind,
            "name": self.name,
            "artifacts": list(self.artifacts),
            "reboot": self.reboot,
            "hosts": list(self.hosts),
        }


@dataclass(frozen=True)
class PathImpact:
    path: str
    targets: tuple[Target, ...]
    unowned: bool = False

    @property
    def planes(self) -> tuple[str, ...]:
        return _ordered_unique(target.plane for target in self.targets)

    @property
    def artifacts(self) -> tuple[str, ...]:
        return _ordered_unique(artifact for target in self.targets for artifact in target.artifacts)

    @property
    def reboot(self) -> str:
        impact = "none"
        for target in self.targets:
            if REBOOT_ORDER[target.reboot] > REBOOT_ORDER[impact]:
                impact = target.reboot
        return impact

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "unowned": self.unowned,
            "planes": list(self.planes),
            "artifacts": list(self.artifacts),
            "reboot": self.reboot,
            "targets": [target.to_dict() for target in self.targets],
        }


@dataclass(frozen=True)
class Finding:
    rule: str
    message: str
    path: str = ""

    def __str__(self) -> str:
        location = f"{self.path}: " if self.path else ""
        return f"{self.rule}: {location}{self.message}"


@dataclass(frozen=True)
class LayerManifest:
    host: str
    name: str
    path: str
    files: tuple[str, ...]
    sources: tuple[str, ...] = ()


@dataclass
class PlaneCatalog:
    repo: Path
    tracked: tuple[str, ...]
    _boot_patterns: dict[str, tuple[str, ...]] = field(default_factory=dict)
    _boot_files: dict[str, frozenset[str]] = field(default_factory=dict)
    _module_selection: dict[str, tuple[str, ...]] = field(default_factory=dict)
    _module_hosts: dict[str, tuple[str, ...]] = field(default_factory=dict)
    _layer_manifests: tuple[LayerManifest, ...] = field(default_factory=tuple)
    _layer_sources: dict[str, tuple[Target, ...]] = field(default_factory=dict)
    _layer_manifest_sources: tuple[tuple[str, Target], ...] = field(default_factory=tuple)
    _app_inputs: tuple[tuple[str, Target], ...] = field(default_factory=tuple)
    _unit_roots: frozenset[str] = frozenset()
    _components: frozenset[str] = frozenset()
    _user_roots: frozenset[str] = frozenset()
    _ci_group_roots: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        self._prepare()

    def _prepare(self) -> None:
        repo = self.repo
        self._unit_roots = frozenset(
            posixpath.dirname(path)
            for path in self.tracked
            if posixpath.basename(path) == "unit.toml"
        )
        self._user_roots = frozenset(_user_unit_roots(repo))
        self._ci_group_roots = frozenset(
            {"units/hosts", "units/agents"} | {root.rsplit("/", 1)[0] for root in self._user_roots}
        )
        self._components = frozenset(
            path.split("/")[4]
            for path in self.tracked
            if path.startswith("units/materia/state/components/") and len(path.split("/")) > 5
        )
        try:
            catalog = load_catalog(repo)
        except ModuleError:
            catalog = {}
        selected_by_host: dict[str, tuple[str, ...]] = {}
        module_hosts: dict[str, list[str]] = {name: [] for name in catalog}
        for host in self._present_hosts():
            try:
                selection = load_selection(repo, host, catalog)
            except ModuleError:
                continue
            names = tuple(module.name for module in selection)
            selected_by_host[host] = names
            for name in names:
                module_hosts.setdefault(name, []).append(host)
            try:
                self._boot_patterns[host] = boot_patterns(repo, host)
            except ModuleError:
                self._boot_patterns[host] = stated_patterns_safe(repo, host)
            try:
                self._boot_files[host] = frozenset(boot_input_files(repo, host))
            except ModuleError:
                self._boot_files[host] = frozenset()
        self._module_selection = selected_by_host
        self._module_hosts = {name: tuple(hosts) for name, hosts in module_hosts.items()}
        self._layer_manifests = tuple(load_layer_manifests(repo))
        manifest_sources: list[tuple[str, Target]] = []
        for manifest in self._layer_manifests:
            target = Target(
                "sysext",
                "sysext-layer",
                manifest.name,
                (f"{manifest.host}-{manifest.name}.sysext",),
                "none",
                (manifest.host,),
            )
            for source in manifest.sources:
                manifest_sources.append((source, target))
        self._layer_manifest_sources = tuple(manifest_sources)
        self._layer_sources = self._payload_source_targets()
        self._app_inputs = self._built_image_inputs()

    def _present_hosts(self) -> tuple[str, ...]:
        hosts = [
            host
            for host in HOSTS
            if (self.repo / "units/hosts" / host / "image/modules.txt").is_file()
        ]
        return tuple(hosts) if hosts else HOSTS

    def _payload_source_targets(self) -> dict[str, tuple[Target, ...]]:
        mapping: dict[str, tuple[Target, ...]] = {}
        for host in self._present_hosts():
            manifest = self.repo / "units/hosts" / host / "state/sysext/payload.tsv"
            if not manifest.is_file():
                continue
            try:
                rows = parse_payload_rows(manifest)
            except DerivationError:
                continue
            target = Target(
                plane="sysext",
                kind="sysext-layer",
                name=f"{host}-runtime",
                artifacts=(f"{host}-sysext",),
                reboot="none",
                hosts=(host,),
            )
            for source, _dest in rows:
                mapping[source] = (*mapping.get(source, ()), target)
        return mapping

    def _built_image_inputs(self) -> tuple[tuple[str, Target], ...]:
        entries: list[tuple[str, Target]] = []
        # python-base is a published base image outside the app matrix.
        python_base = Target(
            "app-image", "app-image", _catalog.PYTHON_BASE, ("python-base-image",), "none"
        )
        for path in self.tracked:
            if path.startswith("units/python-base/"):
                entries.append((path, python_base))
        names = list(_catalog.PUBLISH_PLAN_ORDER)
        for name in names:
            try:
                dockerfile = _catalog.built_dockerfile(name)
            except KeyError:
                continue
            entries.append(
                (dockerfile, Target("app-image", "app-image", name, (f"{name}-image",), "none"))
            )
            path = self.repo / dockerfile
            if not path.is_file():
                continue
            target = Target("app-image", "app-image", name, (f"{name}-image",), "none")
            for source in containerfile_copy_sources_simple(path.read_text(encoding="utf-8")):
                base = source[:-1] if source.endswith("/") else source
                if (self.repo / base).is_dir():
                    entries.append((f"{base}/**", target))
                else:
                    entries.append((base, target))
            # A derived image inherits its base image's inputs.
            for child, base in _catalog.DERIVES_FROM.items():
                if child == name:
                    try:
                        _catalog.built_dockerfile(base)
                    except KeyError:
                        continue
                    for pattern, base_target in list(entries):
                        if base_target.name == base:
                            entries.append((pattern, target))
        recovery = Target("app-image", "app-image", "recovery", ("recovery-image",), "none")
        for path in self.tracked:
            if path.startswith("units/recovery/"):
                entries.append((path, recovery))
        return tuple(entries)

    def boot_hosts(self, path: str) -> tuple[str, ...]:
        hosts: list[str] = []
        for host in self._present_hosts():
            if path in self._boot_files.get(host, frozenset()):
                hosts.append(host)
                continue
            if any(glob_match(path, pattern) for pattern in self._boot_patterns.get(host, ())):
                hosts.append(host)
        return tuple(hosts)

    def impact(self, path: str) -> PathImpact:
        normalized = path.lstrip("./") if path.startswith("./") else path
        targets: list[Target] = []
        boot_hosts = self.boot_hosts(normalized)
        module_name = self._module_of(normalized)
        if module_name is not None:
            hosts = self._module_hosts.get(module_name, ())
            reboot = _max_reboot(hosts)
            artifacts = tuple(f"{host}-image" for host in hosts) or (f"module:{module_name}",)
            targets.append(
                Target(
                    BOOT_PLANE,
                    "bootc-module",
                    module_name,
                    artifacts,
                    reboot,
                    hosts,
                )
            )
        elif boot_hosts:
            host_image_dir = self._host_image_dir(normalized)
            if host_image_dir is not None and host_image_dir in boot_hosts:
                targets.append(_host_boot_target(host_image_dir))
            elif len(boot_hosts) > 1:
                targets.append(
                    Target(
                        BOOT_PLANE,
                        "shared-boot-contract",
                        "shared-boot-contract",
                        tuple(f"{host}-image" for host in boot_hosts),
                        _max_reboot(boot_hosts),
                        boot_hosts,
                    )
                )
            else:
                targets.append(_host_boot_target(boot_hosts[0]))

        # Host ignition is a fresh-install contract, not a bootc image publish.
        match = re.match(r"^units/hosts/([^/]+)/state/ignition/", normalized)
        if match is not None and match.group(1) in HOSTS:
            host = match.group(1)
            targets.append(
                Target(
                    BOOT_PLANE,
                    "host-ignition",
                    host,
                    (f"{host}-ignition",),
                    "none",
                    (host,),
                )
            )

        # Sysext layers and their authored payload sources.
        sysext_match = re.match(r"^units/hosts/([^/]+)/state/sysext/(.*)$", normalized)
        if sysext_match is not None:
            host, rest = sysext_match.groups()
            layer_match = re.match(r"^layers/([^/]+)/", rest)
            if layer_match is not None:
                layer = layer_match.group(1)
                targets.append(
                    Target(
                        "sysext",
                        "sysext-layer",
                        layer,
                        (f"{host}-{layer}.sysext",),
                        "none",
                        (host,),
                    )
                )
            else:
                targets.append(
                    Target(
                        "sysext",
                        "sysext-layer",
                        f"{host}-runtime",
                        (f"{host}-sysext",),
                        "none",
                        (host,),
                    )
                )
        for target in self._layer_sources.get(normalized, ()):
            targets.append(target)
        for pattern, target in self._layer_manifest_sources:
            if pattern == normalized or glob_match(normalized, pattern):
                targets.append(target)

        # Materia components and repository state.
        materia_match = re.match(r"^units/materia/state/components/([^/]+)/", normalized)
        if materia_match is not None:
            component = materia_match.group(1)
            targets.append(
                Target(
                    "materia",
                    "materia-component",
                    component,
                    (f"materia:{component}",),
                    "none",
                )
            )
        elif normalized.startswith("units/materia/state/"):
            targets.append(Target("materia", "materia-state", "state", ("materia-state",), "none"))
        elif normalized.startswith("units/materia/"):
            targets.append(
                Target("materia", "materia-tooling", "materia", ("materia-tooling",), "none")
            )

        # mise / user scope, derived from the user-scope unit manifests.
        for root in sorted(self._user_roots):
            if normalized == root or normalized.startswith(root + "/"):
                profile = root.rsplit("/", 1)[-1]
                targets.append(
                    Target(
                        "mise",
                        "mise-user",
                        profile,
                        (f"dotfiles:{profile}",),
                        "none",
                    )
                )
                break
        # Host-specific dotfiles payloads live beside their host unit but are
        # still user-domain mise profiles, not boot or host image inputs.
        host_dotfiles = re.match(r"^units/hosts/[^/]+/state/dotfiles/([^/]+)(?:/|$)", normalized)
        if host_dotfiles is not None:
            profile = host_dotfiles.group(1)
            targets.append(
                Target(
                    "mise",
                    "mise-user",
                    profile,
                    (f"dotfiles:{profile}",),
                    "none",
                )
            )
        # Deleted paths from retired dotfiles profiles remain user-domain diffs
        # in a branch, even though the old unit.toml no longer declares them.
        retired_dotfiles = RETIRED_DOTFILES_PROFILE.match(normalized)
        if retired_dotfiles is not None and not any(
            artifact.startswith("dotfiles:") for target in targets for artifact in target.artifacts
        ):
            profile = retired_dotfiles.group(1)
            targets.append(
                Target(
                    "mise",
                    "mise-user",
                    profile,
                    (f"dotfiles:{profile}",),
                    "none",
                )
            )
        if normalized in {"mise.toml", "mise.lock", "units/mise.toml"} or normalized.endswith(
            "/mise.toml"
        ):
            targets.append(Target("mise", "mise", "mise-config", ("mise-config",), "none"))

        # OpenTofu.
        if normalized.startswith("units/tofu/"):
            targets.append(Target("tofu", "tofu", "tofu", ("tofu",), "none"))

        # Built application images (dockerfile and COPY inputs).
        for pattern, target in self._app_inputs:
            if pattern == normalized or glob_match(normalized, pattern):
                if target not in targets:
                    targets.append(target)

        # Stable CI/docs/config ownership for the remaining known paths.
        if not targets and self._owned_fallback(normalized):
            targets.append(Target("ci", "ci-only", "ci", ("ci",), "none"))
        unique = _ordered_unique_targets(targets)
        return PathImpact(normalized, unique, unowned=not unique)

    def _module_of(self, path: str) -> str | None:
        prefix = "units/platform/state/modules/"
        if not path.startswith(prefix):
            return None
        rest = path[len(prefix) :]
        if not rest or rest == "Containerfile.in":
            return None
        name = rest.split("/", 1)[0]
        if name in self._module_hosts:
            return name
        return None

    def _host_image_dir(self, path: str) -> str | None:
        match = re.match(r"^units/hosts/([^/]+)/image/", path)
        return match.group(1) if match is not None and match.group(1) in HOSTS else None

    def _owned_fallback(self, path: str) -> bool:
        if path in KNOWN_ROOT_FILES:
            return True
        if path.startswith((".github/", "docs/")):
            return True
        if posixpath.dirname(path) in self._ci_group_roots:
            return True
        for root in self._unit_roots:
            if path == root or path.startswith(root + "/"):
                return True
        return False


def _host_boot_target(host: str) -> Target:
    return Target(
        BOOT_PLANE,
        "host-bootc",
        host,
        (f"{host}-image",),
        HOST_REBOOT[host],
        (host,),
    )


def _max_reboot(hosts: Sequence[str]) -> str:
    if not hosts:
        return "none"
    return max((HOST_REBOOT[host] for host in hosts), key=lambda value: REBOOT_ORDER[value])


def _ordered_unique(values: Iterable[str]) -> tuple[str, ...]:
    seen: set[str] = set()
    ordered: list[str] = []
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        ordered.append(value)
    return tuple(ordered)


def _ordered_unique_targets(targets: Sequence[Target]) -> tuple[Target, ...]:
    seen: set[tuple[Any, ...]] = set()
    ordered: list[Target] = []
    for target in targets:
        key = (target.plane, target.kind, target.name, target.artifacts, target.reboot)
        if key in seen:
            continue
        seen.add(key)
        ordered.append(target)
    return tuple(ordered)


def stated_patterns_safe(repo: Path, host: str) -> tuple[str, ...]:
    try:
        return declared_boot_patterns(repo, host)
    except ModuleError:
        return ()


def git_tracked(repo: Path) -> tuple[str, ...]:
    proc = subprocess.run(
        ["git", "-C", str(repo), "ls-files", "-z"],
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        return ()
    return tuple(item for item in proc.stdout.decode("utf-8").split("\0") if item)


def build_catalog(repo: Path, tracked: Sequence[str] | None = None) -> PlaneCatalog:
    paths = tuple(tracked) if tracked is not None else git_tracked(repo)
    return PlaneCatalog(repo.resolve(), paths)


def containerfile_copy_sources_simple(text: str) -> list[str]:
    sources: list[str] = []
    for instruction in containerfile_instructions(text):
        match = re.match(r"^(COPY|ADD)\s+(.*)$", instruction, re.DOTALL)
        if match is None:
            continue
        tokens = _split_tokens(match.group(2))
        if any(token.startswith("--from") for token in tokens):
            continue
        values = [token for token in tokens if not token.startswith("--")]
        if len(values) < 2:
            continue
        for token in values[:-1]:
            if token.startswith(("/", "$")):
                continue
            if token.endswith("/") and token != "/":
                sources.append(token)
            else:
                sources.append(token)
    return sources


def _split_tokens(text: str) -> list[str]:
    try:
        return shlex.split(text, comments=False, posix=True)
    except ValueError:
        return text.split()


def containerfile_instructions(text: str) -> list[str]:
    lines = text.splitlines()
    instructions: list[str] = []
    buffer: list[str] = []
    for raw in lines:
        stripped = raw.strip()
        # Dockerfile comments and blank lines do not interrupt a backslash
        # continuation; a RUN body can carry prose comments between commands.
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.endswith("\\"):
            buffer.append(stripped[:-1].rstrip())
            continue
        buffer.append(stripped)
        instructions.append(" ".join(part for part in buffer if part).strip())
        buffer = []
    if buffer:
        instructions.append(" ".join(buffer).strip())
    return instructions


def _normalize_destination(dest: str) -> tuple[str, bool]:
    trailing = dest.endswith("/")
    normalized = posixpath.normpath(dest)
    if not normalized.startswith("/"):
        normalized = "/" + normalized
    if normalized == "//":
        normalized = "/"
    return normalized, trailing


def _is_temp_destination(path: str) -> bool:
    return any(
        path == prefix.rstrip("/") or path.startswith(prefix) for prefix in RUNTIME_STAGE_PREFIXES
    )


def _expand_context_source(repo: Path, token: str) -> list[str]:
    if any(char in token for char in "*?["):
        matches = sorted(glob.glob(str(repo / token), recursive=True))
        return [
            Path(match).relative_to(repo).as_posix()
            for match in matches
            if Path(match).exists() or Path(match).is_symlink()
        ]
    return [token]


def _add_copy_files(
    repo: Path,
    source: str,
    destination: str,
    destination_is_dir: bool,
    result: set[str],
) -> None:
    base = destination.rstrip("/") or "/"
    path = repo / source
    if path.is_dir() and not path.is_symlink():
        for child in sorted(path.rglob("*")):
            if not (child.is_file() or child.is_symlink()):
                continue
            relative = child.relative_to(path).as_posix()
            target = (
                posixpath.normpath(posixpath.join(base, relative))
                if base != "/"
                else f"/{relative}"
            )
            if not _is_temp_destination(target):
                result.add(target)
        return
    if destination_is_dir:
        target = posixpath.normpath(posixpath.join(base, posixpath.basename(source.rstrip("/"))))
    else:
        target = base
    if not _is_temp_destination(target):
        result.add(target)


def _rendered_unit_destinations(repo: Path, host: str) -> set[str]:
    destinations: set[str] = set()
    facts_path = repo / "units/platform/state/hosts.d" / f"{host}.env"
    if not facts_path.is_file():
        return destinations
    facts: dict[str, str] = {}
    for raw in facts_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if value[:1] in {"'", '"'} and value[-1:] == value[:1]:
            value = value[1:-1]
        facts[key.strip()] = value
    if facts.get("PLANE") != "1":
        return destinations
    templates_dir = repo / "units/platform/state/systemd/units"
    if not templates_dir.is_dir():
        return destinations
    templates = sorted(templates_dir.glob("*.in"))
    selection = facts.get("PLANE_TEMPLATES")
    if selection is not None:
        globs = selection.split()
        templates = [
            template
            for template in templates
            if any(fnmatch.fnmatchcase(template.name, pattern) for pattern in globs)
        ]
    for template in templates:
        destinations.add(f"/usr/lib/systemd/system/{template.name.removesuffix('.in')}")
    return destinations


INSTALL_OPTIONS_WITH_VALUE = frozenset(
    {
        "-m",
        "--mode",
        "-o",
        "--owner",
        "-g",
        "--group",
        "-t",
        "--target-directory",
        "-S",
        "--suffix",
        "--context",
        "-Z",
    }
)


def _shell_segments(instruction: str) -> list[str]:
    """Split one RUN body into simple command segments, keeping quotes."""
    segments: list[str] = []
    current: list[str] = []
    quote = ""
    escaped = False
    index = 0
    while index < len(instruction):
        char = instruction[index]
        if escaped:
            current.append(char)
            escaped = False
            index += 1
            continue
        if char == "\\" and quote != "'":
            current.append(char)
            escaped = True
            index += 1
            continue
        if quote:
            current.append(char)
            if char == quote:
                quote = ""
            index += 1
            continue
        if char in {"'", '"'}:
            quote = char
            current.append(char)
            index += 1
            continue
        if (
            char in {";", "\n"}
            or instruction.startswith("&&", index)
            or instruction.startswith("||", index)
        ):
            segments.append("".join(current).strip())
            current = []
            index += 2 if instruction.startswith(("&&", "||"), index) else 1
            continue
        current.append(char)
        index += 1
    if current:
        segments.append("".join(current).strip())
    return [segment for segment in segments if segment]


def _install_segment_destinations(segment: str) -> set[str]:
    match = re.search(r"(?:^|\s)install\s+(.*)$", segment)
    if match is None:
        return set()
    prefix = segment[: match.start()]
    if re.search(r"\bdnf5?\b", prefix):
        return set()
    body = match.group(1)
    # Drop a trailing shell keyword glued to the command in `do ... done`
    # without a separator; shlex would otherwise keep it as an argument.
    try:
        tokens = shlex.split(body, comments=False, posix=True)
    except ValueError:
        tokens = body.split()
    directory = False
    positional: list[str] = []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token == "--":
            positional.extend(tokens[index + 1 :])
            break
        if token in {"-d", "--directory"}:
            directory = True
            index += 1
            continue
        if token.startswith("-") and token != "-":
            if token in INSTALL_OPTIONS_WITH_VALUE:
                index += 2
            else:
                index += 1
            continue
        if token in {"then", "do", "done", "fi", "else"}:
            index += 1
            continue
        positional.append(token)
        index += 1
    if directory or len(positional) < 2:
        return set()
    destination = positional[-1]
    if not destination.startswith("/") or any(char in destination for char in "$`*?"):
        return set()
    normalized, trailing = _normalize_destination(destination)
    if _is_temp_destination(normalized):
        return set()
    if trailing or destination.endswith("/"):
        result: set[str] = set()
        for source in positional[:-1]:
            base = posixpath.basename(source.rstrip("/"))
            if not base or any(char in base for char in "$`*?{}"):
                continue
            target = posixpath.normpath(posixpath.join(normalized, base))
            if not _is_temp_destination(target):
                result.add(target)
        return result
    return {normalized}


def _remove_segment_paths(segment: str, destinations: set[str]) -> None:
    match = re.search(r"(?:^|\s)rm\s+(.*)$", segment)
    if match is None:
        return
    try:
        tokens = shlex.split(match.group(1), comments=False, posix=True)
    except ValueError:
        tokens = match.group(1).split()
    for token in tokens:
        if token.startswith("-") or not token.startswith("/"):
            continue
        normalized = posixpath.normpath(token)
        for current in list(destinations):
            if (
                current == normalized
                or current.startswith(normalized.rstrip("/") + "/")
                or glob_match(current, normalized)
            ):
                destinations.discard(current)


def _redirection_destinations(segment: str) -> set[str]:
    result: set[str] = set()
    for match in re.finditer(r"(?:^|\s)>>?\s*([\"']?)(/[^\s;\"'|&]+)\1?", segment):
        raw = match.group(2)
        if any(char in raw for char in "$`*?{}"):
            continue
        normalized = posixpath.normpath(raw)
        if _is_temp_destination(normalized):
            continue
        result.add(normalized)
    return result


def _loop_redirection_destinations(body: str) -> set[str]:
    result: set[str] = set()
    for match in re.finditer(
        r"\bfor\s+([A-Za-z_][A-Za-z0-9_]*)\s+in\s+([^;]+);\s*do\b(.*?)\bdone\b",
        body,
        re.DOTALL,
    ):
        variable = match.group(1)
        try:
            values = shlex.split(match.group(2), comments=False, posix=True)
        except ValueError:
            values = match.group(2).split()
        inner = match.group(3)
        for template in re.findall(r">>?\s*[\"']?(/[^\s;\"'|&]+)", inner):
            if f"${variable}" not in template and f"${{{variable}}}" not in template:
                continue
            for value in values:
                if any(char in value for char in "*?["):
                    continue
                candidate = template.replace(f"${{{variable}}}", value).replace(
                    f"${variable}", value
                )
                if "$" in candidate:
                    continue
                normalized = posixpath.normpath(candidate)
                if not _is_temp_destination(normalized):
                    result.add(normalized)
    return result


def rendered_installed_paths(rendered: str) -> set[str]:
    """Persistent absolute files installed by RUN commands."""
    destinations: set[str] = set()
    for instruction in containerfile_instructions(rendered):
        if not re.match(r"^RUN\b", instruction):
            continue
        body = instruction[3:].strip()
        # Skip RUN flags such as --mount=... before the shell body.
        while body.startswith("--"):
            parts = body.split(None, 1)
            if len(parts) < 2:
                body = ""
                break
            body = parts[1]
        destinations.update(_loop_redirection_destinations(body))
        for segment in _shell_segments(body):
            destinations.update(_install_segment_destinations(segment))
            destinations.update(_redirection_destinations(segment))
            _remove_segment_paths(segment, destinations)
    return destinations


def image_destination_files(repo: Path, host: str) -> set[str]:
    """File paths (or `dir/**` stage-copy globs) the rendered host image installs."""
    rendered = render_host_text(repo, host)
    instructions = containerfile_instructions(rendered)
    froms = [index for index, item in enumerate(instructions) if re.match(r"^FROM\b", item)]
    if not froms:
        raise ChangeImpactError(f"rendered {host} image has no FROM stage")
    final_stage = len(froms) - 1
    stage = -1
    destinations: set[str] = set()
    for instruction in instructions:
        if re.match(r"^FROM\b", instruction):
            stage += 1
            continue
        if stage != final_stage:
            continue
        match = re.match(r"^(COPY|ADD)\s+(.*)$", instruction, re.DOTALL)
        if match is None:
            continue
        tokens = _split_tokens(match.group(2))
        if len(tokens) < 2:
            continue
        flags = [token for token in tokens if token.startswith("--")]
        values = [token for token in tokens if not token.startswith("--")]
        if len(values) < 2:
            continue
        destination_raw = values[-1]
        sources = values[:-1]
        destination, dest_trailing = _normalize_destination(destination_raw)
        from_stage = any(flag.startswith("--from") for flag in flags)
        if from_stage:
            pattern = destination.rstrip("/") + "/**"
            if not _is_temp_destination(destination):
                destinations.add(pattern)
            continue
        multi = len(sources) > 1
        for token in sources:
            expanded = _expand_context_source(repo, token)
            tokens_to_use = expanded or [token]
            for source in tokens_to_use:
                source_path = repo / source
                if (
                    source.startswith(".rendered/")
                    and source.endswith("/")
                    and not source_path.exists()
                ):
                    # The build context renders this tree; rendered unit
                    # destinations are enumerated from the host facts below.
                    continue
                is_dir = source_path.is_dir() and not source_path.is_symlink()
                is_dir_dest = dest_trailing or multi or is_dir
                if (
                    not source_path.exists()
                    and not source_path.is_symlink()
                    and any(char in source for char in "*?[")
                ):
                    base = destination.rstrip("/")
                    target = posixpath.normpath(posixpath.join(base, posixpath.basename(source)))
                    if not _is_temp_destination(target):
                        destinations.add(target)
                    continue
                _add_copy_files(repo, source, destination, is_dir_dest, destinations)
    destinations.update(_rendered_unit_destinations(repo, host))
    destinations.update(rendered_installed_paths(rendered))
    return destinations


def destination_covered(path: str, patterns: Iterable[str]) -> bool:
    for pattern in patterns:
        if pattern == path:
            return True
        if path.endswith("/"):
            prefix = path.rstrip("/")
            if (
                pattern.startswith(prefix + "/")
                or pattern == prefix
                or pattern.startswith(prefix + "/**")
            ):
                return True
        if pattern.endswith("/**"):
            prefix = pattern[:-3]
            if path == prefix or path.startswith(prefix + "/"):
                return True
        if glob_match(path, pattern):
            return True
    return False


def _destination_matches_image(path: str, image_patterns: Iterable[str]) -> bool:
    return destination_covered(path, image_patterns)


def _image_pattern_matches_any(pattern: str, layer_files: Iterable[str]) -> list[str]:
    return [path for path in layer_files if _destination_matches_image(path, (pattern,))]


# --- installed packages / enabled units --------------------------------------


def rendered_packages(repo: Path, host: str) -> set[str]:
    rendered = render_host_text(repo, host)
    packages: set[str] = set()
    for instruction in containerfile_instructions(rendered):
        if not re.match(r"^RUN\b", instruction):
            continue
        for match in re.finditer(r"\bdnf5?\b[^;]*?\binstall\b([^;]*)", instruction):
            segment = match.group(1)
            for raw in segment.split():
                token = raw.strip("\"'\\")
                if not token or token.startswith("-"):
                    continue
                if token in {"&&", "||", ";", "|", ">", "<"}:
                    break
                if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9+._:@~-]*", token):
                    continue
                if token in {"install", "setopt"}:
                    continue
                packages.add(token)
    return packages


def rendered_enabled_units(repo: Path, host: str) -> set[str]:
    rendered = render_host_text(repo, host)
    units: set[str] = set()
    for instruction in containerfile_instructions(rendered):
        if not re.match(r"^RUN\b", instruction):
            continue
        for match in re.finditer(r"\bsystemctl\s+(?:--global\s+)?enable\b([^;]*)", instruction):
            segment = match.group(1)
            for raw in segment.split():
                token = raw.strip("\"'\\")
                if not token or token.startswith("-"):
                    continue
                if token in {"&&", "||", ";", "|"}:
                    break
                if re.fullmatch(
                    r"[A-Za-z0-9@._-]+\.(?:service|timer|socket|path|target|mount|automount)", token
                ):
                    units.add(token)
    return units


# --- layer manifests ---------------------------------------------------------


LAYER_ALLOWED_KEYS = frozenset({"name", "description", "files", "sources", "packages", "status"})
SYSEXT_MANIFEST_KEYS = frozenset(
    {
        "name",
        "layer",
        "description",
        "source_dir",
        "payload",
        "packages",
        "required",
        "capability",
        "probe",
        "reload_manager",
        "restart_units",
        "reload_or_restart_units",
        "extension_reload_manager",
        "extension_restart_units",
        "extension_reload_or_restart_units",
        "metadata",
        "enable_units",
        "enable_user_units",
        "sysusers",
        "tmpfiles",
        "udev_reload",
        "closure",
        "requires",
        "dependencies",
    }
)


def _manifest_destination(entry: Any, label: str) -> tuple[str, str]:
    if isinstance(entry, str):
        if "\t" in entry:
            source, dest = entry.split("\t", 1)
            dest = dest.strip()
            if dest.endswith("/"):
                dest += posixpath.basename(source.strip())
            return source.strip(), dest
        return "", entry
    if isinstance(entry, dict):
        dest = entry.get("destination", entry.get("dest", entry.get("path")))
        source = entry.get("source", "")
        if not isinstance(dest, str) or not dest:
            raise ChangeImpactError(f"{label}: file entry needs a destination")
        if not isinstance(source, str):
            raise ChangeImpactError(f"{label}: file entry source must be a string")
        if dest.endswith("/"):
            dest += posixpath.basename(source.rstrip("/")) if source else ""
        return source, dest
    raise ChangeImpactError(f"{label}: file entry must be a string or table")


def _layer_manifest_identity(
    data: dict[str, object], host: str, directory_name: str, relative: str
) -> str:
    raw_name = data.get("name", data.get("layer", directory_name))
    if not isinstance(raw_name, str) or not raw_name:
        raise ChangeImpactError(f"{relative} needs a string layer name")
    expected = (
        directory_name if directory_name.startswith(f"{host}-") else f"{host}-{directory_name}"
    )
    if raw_name not in (directory_name, expected):
        raise ChangeImpactError(
            f"{relative} names itself {raw_name!r}, not its directory {directory_name!r}"
        )
    return directory_name


def _resolve_manifest_path(base: Path, raw: object, label: str, repo: Path) -> Path:
    if not isinstance(raw, str) or not raw:
        raise ChangeImpactError(f"{label} must be a non-empty path")
    candidate = Path(raw)
    result = (candidate if candidate.is_absolute() else base / candidate).resolve()
    try:
        result.relative_to(repo.resolve())
    except ValueError as exc:
        raise ChangeImpactError(f"{label} escapes the repository: {raw}") from exc
    return result


def _sysext_layer_manifest(
    repo: Path,
    path: Path,
    host: str,
    directory_name: str,
    relative: str,
    data: dict[str, object],
) -> LayerManifest:
    unknown = set(data) - SYSEXT_MANIFEST_KEYS
    if unknown:
        raise ChangeImpactError(f"{relative} has unknown fields: {', '.join(sorted(unknown))}")
    name = _layer_manifest_identity(data, host, directory_name, relative)
    source_dir = _resolve_manifest_path(
        path.parent, data.get("source_dir", "."), f"{relative}: source_dir", repo
    )
    payload = _resolve_manifest_path(
        source_dir, data.get("payload", "payload.tsv"), f"{relative}: payload", repo
    )
    if not payload.is_file():
        raise ChangeImpactError(f"{relative}: layer has no payload manifest: {payload}")
    try:
        rows = parse_payload_rows(payload)
    except (DerivationError, OSError) as exc:
        raise ChangeImpactError(f"{relative}: {exc}") from exc
    destinations: list[str] = []
    sources: list[str] = []
    for source, dest in rows:
        if not dest.startswith("/") or ".." in Path(dest).parts:
            raise ChangeImpactError(f"{relative}: destination must be absolute: {dest!r}")
        if dest in destinations:
            raise ChangeImpactError(f"{relative}: duplicate destination {dest!r}")
        destinations.append(dest)
        if source:
            sources.append(source)
    packages_raw = data.get("packages")
    if packages_raw is not None:
        packages = _resolve_manifest_path(source_dir, packages_raw, f"{relative}: packages", repo)
        sources.append(packages.relative_to(repo.resolve()).as_posix())
    return LayerManifest(
        host=host,
        name=name,
        path=relative,
        files=tuple(destinations),
        sources=tuple(sources),
    )


def _simple_layer_manifest(
    host: str, directory_name: str, relative: str, data: dict[str, object]
) -> LayerManifest:
    unknown = set(data) - LAYER_ALLOWED_KEYS
    if unknown:
        raise ChangeImpactError(f"{relative} has unknown fields: {', '.join(sorted(unknown))}")
    name = _layer_manifest_identity(data, host, directory_name, relative)
    raw_files = data.get("files", [])
    if not isinstance(raw_files, list):
        raise ChangeImpactError(f"{relative}: files must be a list")
    destinations: list[str] = []
    sources: list[str] = []
    for entry in raw_files:
        source, dest = _manifest_destination(entry, relative)
        if source:
            sources.append(source)
        if not dest.startswith("/") or ".." in Path(dest).parts:
            raise ChangeImpactError(f"{relative}: destination must be absolute: {dest!r}")
        if dest in destinations:
            raise ChangeImpactError(f"{relative}: duplicate destination {dest!r}")
        destinations.append(dest)
    raw_sources = data.get("sources", [])
    if not isinstance(raw_sources, list) or any(not isinstance(item, str) for item in raw_sources):
        raise ChangeImpactError(f"{relative}: sources must be a list of strings")
    sources.extend(raw_sources)
    return LayerManifest(
        host=host,
        name=name,
        path=relative,
        files=tuple(destinations),
        sources=tuple(sources),
    )


def load_layer_manifests(repo: Path) -> list[LayerManifest]:
    manifests: list[LayerManifest] = []
    pattern = "units/hosts/*/state/sysext/layers/*/manifest.toml"
    for path in sorted(repo.glob(pattern)):
        relative = path.relative_to(repo).as_posix()
        parts = relative.split("/")
        host = parts[2]
        directory_name = parts[6]
        try:
            data = tomllib.loads(path.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError) as exc:
            raise ChangeImpactError(f"malformed layer manifest {relative}: {exc}") from exc
        if not isinstance(data, dict):
            raise ChangeImpactError(f"malformed layer manifest {relative}")
        if "files" in data or "sources" in data or "status" in data:
            manifest = _simple_layer_manifest(host, directory_name, relative, data)
        else:
            manifest = _sysext_layer_manifest(repo, path, host, directory_name, relative, data)
        manifests.append(manifest)
    return manifests


def _validated_payload_rows(repo: Path, host: str) -> tuple[str, list[tuple[str, str]]]:
    manifest = repo / "units/hosts" / host / "state/sysext/payload.tsv"
    if not manifest.is_file():
        return "", []
    relative = manifest.relative_to(repo).as_posix()
    try:
        rows = parse_payload_rows(manifest)
    except DerivationError as exc:
        raise ChangeImpactError(str(exc)) from exc
    for _source, dest in rows:
        if not dest.startswith("/") or ".." in Path(dest).parts:
            raise ChangeImpactError(f"{relative}: payload destination must be absolute: {dest!r}")
    return relative, rows


def _layer_entries(repo: Path) -> list[tuple[str, str, str, str]]:
    """(host, layer, manifest path, destination) for every layer file."""
    entries: list[tuple[str, str, str, str]] = []
    for manifest in load_layer_manifests(repo):
        for dest in manifest.files:
            normalized = posixpath.normpath(dest)
            is_etc = normalized == "/etc" or normalized.startswith("/etc/")
            if dest.endswith("/") and not is_etc:
                continue
            entries.append((manifest.host, manifest.name, manifest.path, normalized))
    for host in HOSTS:
        relative, rows = _validated_payload_rows(repo, host)
        for _source, dest in rows:
            entries.append((host, f"{host}-runtime", relative, posixpath.normpath(dest)))
    deduped: list[tuple[str, str, str, str]] = []
    seen_entries: set[tuple[str, str, str]] = set()
    for host, layer, manifest_path, dest in entries:
        key = (host, layer, dest)
        if key in seen_entries:
            continue
        seen_entries.add(key)
        deduped.append((host, layer, manifest_path, dest))
    return deduped


def layer_findings(repo: Path) -> list[Finding]:
    findings: list[Finding] = []
    try:
        entries = _layer_entries(repo)
    except ChangeImpactError as exc:
        return [Finding("layer-manifest", str(exc))]
    seen: dict[tuple[str, str], list[str]] = {}
    for host, layer, manifest_path, dest in entries:
        if dest == "/etc" or dest.startswith("/etc/"):
            findings.append(
                Finding(
                    "layer-etc",
                    f"sysext layer {layer} ships {dest}; /etc payloads must ride Materia, not a layer",
                    manifest_path,
                )
            )
        owners = seen.setdefault((host, dest), [])
        if layer not in owners:
            owners.append(layer)
    for (host, dest), owners in sorted(seen.items()):
        if len(owners) > 1:
            findings.append(
                Finding(
                    "layer-collision",
                    f"{host} layers declare the same file path {dest}: {', '.join(owners)}",
                )
            )
    # Strict disjoint file paths between a host's bootc image and its layers.
    image_cache: dict[str, set[str]] = {}
    for host in HOSTS:
        if not (repo / "units/hosts" / host / "image/modules.txt").is_file():
            continue
        try:
            image_cache[host] = image_destination_files(repo, host)
        except (ModuleError, ChangeImpactError):
            continue
    for layer_host, layer, manifest_path, dest in entries:
        image_files = image_cache.get(layer_host)
        if image_files is None:
            continue
        for image_file in sorted(image_files):
            if _destination_matches_image(dest, (image_file,)) or _destination_matches_image(
                image_file, (dest,)
            ):
                findings.append(
                    Finding(
                        "image-collision",
                        f"{layer} ({layer_host}) ships {dest}, colliding with the "
                        f"{layer_host} image path {image_file}",
                        manifest_path,
                    )
                )
                break
    return findings


# --- wrong-plane, user tools and check code ---------------------------------


def user_tool_names(repo: Path) -> set[str]:
    tools = set(USER_TOOL_NAMES)
    for path in _user_toml_files(repo):
        try:
            data = tomllib.loads(path.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError):
            continue
        table = data.get("tools")
        if isinstance(table, dict):
            for key in table:
                leaf = str(key).rsplit("/", 1)[-1].rsplit(":", 1)[-1].lower()
                if leaf:
                    tools.add(leaf)
    return {tool for tool in tools if tool and len(tool) > 1}


def _user_service_names(repo: Path) -> set[str]:
    names: set[str] = set()
    for path in _user_toml_files(repo):
        try:
            data = tomllib.loads(path.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError):
            continue
        units = data.get("bootstrap", {})
        if not isinstance(units, dict):
            continue
        linux = units.get("linux", {})
        if not isinstance(linux, dict):
            continue
        systemd = linux.get("systemd", {})
        if not isinstance(systemd, dict):
            continue
        table = systemd.get("units", {})
        if isinstance(table, dict):
            for key in table:
                key = str(key)
                names.add(
                    key
                    if key.endswith((".service", ".timer", ".socket", ".path", ".target", ".mount"))
                    else f"{key}.service"
                )
    return names


QUADLET_SUFFIXES = (".container", ".network", ".volume", ".pod", ".kube", ".build", ".image")
UNIT_SUFFIXES = (
    ".service",
    ".timer",
    ".socket",
    ".path",
    ".target",
    ".mount",
    ".automount",
)


def _generated_service_name(filename: str) -> str | None:
    for suffix in QUADLET_SUFFIXES:
        if filename.endswith(suffix):
            stem = filename.removesuffix(suffix)
            if suffix == ".container":
                return f"{stem}.service"
            return f"{stem}-{suffix[1:]}.service"
    return None


def _runtime_service_names(repo: Path) -> set[str]:
    names: set[str] = set()
    components = repo / "units/materia/state/components"
    if components.is_dir():
        for path in sorted(components.glob("**/*")):
            if not path.is_file():
                continue
            if path.suffix in UNIT_SUFFIXES or path.name.endswith(QUADLET_SUFFIXES):
                names.add(path.name)
                if path.name.endswith(QUADLET_SUFFIXES):
                    generated = _generated_service_name(path.name)
                    if generated is not None:
                        names.add(generated)
            if path.name == "MANIFEST.toml":
                try:
                    data = tomllib.loads(path.read_text(encoding="utf-8"))
                except (OSError, tomllib.TOMLDecodeError):
                    continue
                services = data.get("Services", [])
                if isinstance(services, list):
                    for service in services:
                        if isinstance(service, dict) and isinstance(service.get("Service"), str):
                            names.add(service["Service"])
                top = data.get("Service")
                if isinstance(top, str):
                    names.add(top)
    for host in HOSTS:
        manifest = repo / "units/hosts" / host / "state/sysext/payload.tsv"
        if manifest.is_file():
            try:
                rows = parse_payload_rows(manifest)
            except DerivationError:
                rows = []
            for _source, dest in rows:
                base = posixpath.basename(dest.rstrip("/"))
                if base.endswith(UNIT_SUFFIXES) or base.endswith(QUADLET_SUFFIXES):
                    names.add(base)
                    generated = _generated_service_name(base)
                    if generated is not None:
                        names.add(generated)
    return names


def _systemd_unit_for_path(path: str) -> tuple[str, bool] | None:
    suffix = "|".join(re.escape(item.lstrip(".")) for item in UNIT_SUFFIXES)
    match = re.match(
        rf"^/(?:etc|usr/lib)/systemd/(?:system|user)/([A-Za-z0-9@._-]+\.(?:{suffix}))(\.d)?(?:/.*)?$",
        path,
    )
    if match is None:
        return None
    return match.group(1), bool(match.group(2))


def _tool_name_matches(text: str, tools: set[str]) -> bool:
    lowered = text.lower()
    if lowered in tools:
        return True
    for tool in tools:
        if lowered.startswith((f"{tool}-", f"{tool}.", f"{tool}_")):
            return True
    return False


RETIRED_IMAGE_TOKENS = ("opencode-desktop",)


def _wrong_plane_kind(
    path: str,
    runtime_services: set[str],
    user_services: set[str],
    tools: set[str],
) -> str | None:
    normalized = posixpath.normpath(path)
    lowered = normalized.lower()
    if re.search(r"(^|/)(?:usr/share|etc|run)/containers/systemd(?:/|$)", normalized):
        return "quadlet"
    if normalized.endswith((".container", ".network", ".volume", ".pod", ".kube")):
        return "quadlet"
    if (
        "/usr/share/homelab/agent/" in normalized
        or normalized.endswith(("Caddyfile", ".template", ".tmpl"))
        or "/templates/" in normalized
        or "/etc/caddy" in normalized
        or "/var/lib/materia/" in normalized
    ):
        return "runtime-config"
    if any(token in lowered for token in RETIRED_IMAGE_TOKENS):
        return "user-tool"
    unit = _systemd_unit_for_path(normalized)
    if unit is not None:
        unit_name, is_dropin = unit
        if unit_name in runtime_services:
            return "runtime-config" if is_dropin else "non-boot-service"
        effective_tools = tools - BOOT_CONTRACT_BINARIES
        if unit_name in user_services or _tool_name_matches(unit_name, effective_tools):
            return "user-tool"
    basename = posixpath.basename(normalized)
    if basename == "vault.yml" or normalized.startswith("/etc/homelab/secrets/"):
        return "runtime-secret"
    if (
        normalized.startswith("/usr/libexec/homelab/venv")
        or normalized.startswith("/usr/libexec/homelab/python")
        or basename == "homelab-tooling"
    ):
        return "full-tooling"
    if basename == "check.py" or re.search(r"(^|/)check[_-][^/]*\.py$", normalized):
        return "check-code"
    if normalized.startswith("/usr/bin/homelab-tooling"):
        return "full-tooling"
    return None


BOOT_CONTRACT_BINARIES = frozenset({"sops", "age", "age-keygen", "python", "python3", "uv"})


def _is_user_tool_path(path: str, tools: set[str]) -> bool:
    normalized = posixpath.normpath(path)
    lowered = normalized.lower()
    if "opencode-desktop" in lowered:
        return True
    if not any(
        segment in normalized for segment in ("/bin/", "/sbin/", "/usr/libexec/", "/usr/local/bin/")
    ):
        return False
    basename = posixpath.basename(normalized)
    lowered = basename.lower()
    if lowered in BOOT_CONTRACT_BINARIES:
        return False
    if lowered in tools:
        return True
    for tool in tools - BOOT_CONTRACT_BINARIES:
        if lowered == f"{tool}.bin" or lowered.startswith((f"{tool}-", f"{tool}.")):
            if path.startswith(("/usr/bin/", "/usr/local/bin/", "/usr/libexec/")):
                return True
    return False


def _wrong_plane_package(package: str, tools: set[str]) -> str | None:
    lowered = package.lower()
    if lowered in BOOT_CONTRACT_PACKAGES:
        return None
    if lowered in tools or lowered.replace("_", "-") in tools:
        return "user-tool"
    for tool in tools:
        if lowered in {f"{tool}-bin", f"{tool}-cli", f"{tool}-desktop"}:
            return "user-tool"
    return None


def _wrong_plane_unit(
    unit: str,
    runtime_services: set[str],
    user_services: set[str],
    tools: set[str],
) -> str | None:
    if unit in runtime_services:
        return "non-boot-service"
    effective_tools = tools - BOOT_CONTRACT_BINARIES
    if unit in user_services:
        return "user-tool"
    stem = unit
    for suffix in UNIT_SUFFIXES:
        if stem.endswith(suffix):
            stem = stem[: -len(suffix)]
            break
    if _tool_name_matches(stem, effective_tools):
        return "user-tool"
    return None


def _check_code_kind(path: str) -> str | None:
    basename = posixpath.basename(path)
    if basename == "check.py" or re.search(r"(^|/)check[_-][^/]*\.py$", path):
        return "check-code"
    if (
        path.startswith("/usr/libexec/homelab/venv")
        or path.startswith("/usr/libexec/homelab/python")
        or basename in {"homelab-tooling"}
    ):
        return "full-tooling"
    return None


def _legacy_matches(allowlist: Any, path: str, kind: str) -> bool:
    if allowlist is None:
        return False
    for entry in allowlist.legacy:
        if entry.path == path or glob_match(path, entry.path):
            if not entry.kind or entry.kind == kind:
                return True
    return False


def _collect_host_wrong_plane(
    repo: Path,
    host: str,
    tools: set[str],
    services: set[str],
    user_services: set[str],
) -> list[tuple[str, str, str]]:
    rendered = render_host_text(repo, host)
    destinations = image_destination_files(repo, host)
    candidates: list[tuple[str, str, str]] = []
    seen: set[tuple[str, str]] = set()

    def add(marker: str, kind: str, message: str) -> None:
        key = (marker, kind)
        if key in seen:
            return
        seen.add(key)
        candidates.append((marker, kind, message))

    for destination in sorted(destinations):
        representative = destination[:-3] if destination.endswith("/**") else destination
        kind = _wrong_plane_kind(representative, services, user_services, tools)
        if kind is None and _is_user_tool_path(representative, tools):
            kind = "user-tool"
        if kind is None:
            kind = _check_code_kind(representative)
        if kind is not None:
            add(
                destination,
                kind,
                f"{host} bootc image installs {kind} content {destination}",
            )
    for package in sorted(rendered_packages(repo, host)):
        kind = _wrong_plane_package(package, tools)
        if kind is not None:
            add(
                f"package:{package}",
                kind,
                f"{host} bootc image installs {kind} package {package}",
            )
    for unit in sorted(rendered_enabled_units(repo, host)):
        kind = _wrong_plane_unit(unit, services, user_services, tools)
        if kind is not None:
            add(
                f"unit:{unit}",
                kind,
                f"{host} bootc image enables {kind} unit {unit}",
            )
    for token, kind in sorted(_rendered_wrong_plane_tokens(rendered)):
        add(
            f"content:{token}",
            kind,
            f"{host} bootc image build contains {kind}: {token}",
        )
    return candidates


def wrong_plane_findings(repo: Path) -> list[Finding]:
    findings: list[Finding] = []
    tools = user_tool_names(repo)
    services = _runtime_service_names(repo)
    user_services = _user_service_names(repo)
    for host in HOSTS:
        if not (repo / "units/hosts" / host / "image/modules.txt").is_file():
            continue
        try:
            allowlist = load_boot_allowlist(repo, host)
            candidates = _collect_host_wrong_plane(repo, host, tools, services, user_services)
        except (ModuleError, ChangeImpactError) as exc:
            findings.append(Finding("wrong-plane", str(exc), host))
            continue
        for marker, kind, message in candidates:
            if not _legacy_matches(allowlist, marker, kind):
                findings.append(Finding("wrong-plane", message, boot_allowlist_path(host)))
        if allowlist is not None:
            for entry in allowlist.legacy:
                matched = any(
                    (marker == entry.path or glob_match(marker, entry.path))
                    and (not entry.kind or entry.kind == kind)
                    for marker, kind, _message in candidates
                )
                if not matched:
                    findings.append(
                        Finding(
                            "stale-allowlist",
                            f"legacy exception {entry.path!r} no longer matches current "
                            f"{entry.kind or 'wrong-plane'} content",
                            boot_allowlist_path(host),
                        )
                    )
    # Module manifests are declarations in their own right, even if no host
    # currently selects a module or an allowlist were edited to hide the copy.
    try:
        catalog = load_catalog(repo)
    except ModuleError as exc:
        findings.append(Finding("module-manifest", str(exc)))
        catalog = {}
    for module in catalog.values():
        declared = set(module.files) | module_fragment_destinations(repo, module)
        for destination in sorted(declared):
            kind = _wrong_plane_kind(destination, services, user_services, tools)
            if kind is None and _is_user_tool_path(destination, tools):
                kind = "user-tool"
            if kind is None:
                kind = _check_code_kind(destination)
            if kind is not None:
                allowed = False
                for host in HOSTS:
                    if module.name in self_hosts(repo, host):
                        try:
                            allowlist = load_boot_allowlist(repo, host)
                        except ModuleError:
                            allowlist = None
                        if _legacy_matches(allowlist, destination, kind):
                            allowed = True
                            break
                if not allowed:
                    findings.append(
                        Finding(
                            "wrong-plane",
                            f"module {module.name} declares {kind} destination {destination}",
                            f"units/platform/state/modules/{module.name}/module.toml",
                        )
                    )
    # Built application/runtime images reject explicit check modules.
    for name in _catalog.PUBLISH_PLAN_ORDER:
        try:
            dockerfile = _catalog.built_dockerfile(name)
        except KeyError:
            continue
        path = repo / dockerfile
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        for source in containerfile_copy_sources_simple(text):
            if _check_code_kind(source) is not None:
                findings.append(
                    Finding(
                        "wrong-plane",
                        f"runtime image {name} copies check/tooling code {source}",
                        dockerfile,
                    )
                )
    # Layer payloads may carry native /usr and /opt apps, but never check
    # modules or the full workspace tooling runtime.
    try:
        layer_manifests = load_layer_manifests(repo)
    except ChangeImpactError as exc:
        findings.append(Finding("layer-manifest", str(exc)))
        layer_manifests = []
    for manifest in layer_manifests:
        for destination in manifest.files:
            kind = _check_code_kind(destination)
            if kind is not None:
                findings.append(
                    Finding(
                        "wrong-plane",
                        f"sysext layer {manifest.name} declares {kind} destination {destination}",
                        manifest.path,
                    )
                )
    return findings


def self_hosts(repo: Path, host: str) -> tuple[str, ...]:
    try:
        selection = load_selection(repo, host)
    except ModuleError:
        return ()
    return tuple(module.name for module in selection)


def _rendered_wrong_plane_tokens(rendered: str) -> set[tuple[str, str]]:
    tokens: set[tuple[str, str]] = set()
    for match in re.finditer(r"homelab\.[A-Za-z0-9_]+\.check(?:[A-Za-z0-9_.]*)", rendered):
        tokens.add((match.group(0), "check-code"))
    for match in re.finditer(r"homelab\.tooling\.cli", rendered):
        tokens.add((match.group(0), "full-tooling"))
    if re.search(r"uv sync --frozen --package", rendered):
        tokens.add(("uv sync --frozen --package", "full-tooling"))
    return tokens


# --- boot allowlists and scope growth ----------------------------------------


def boot_scope_findings(repo: Path, host: str) -> list[Finding]:
    findings: list[Finding] = []
    allowlist_path = boot_allowlist_path(host)
    try:
        allowlist = load_boot_allowlist(repo, host)
    except ModuleError as exc:
        return [Finding("boot-allowlist", str(exc), allowlist_path)]
    if allowlist is None:
        return [Finding("boot-allowlist", "missing host boot allowlist", allowlist_path)]
    try:
        catalog = load_catalog(repo)
        selection = load_selection(repo, host, catalog)
    except ModuleError as exc:
        return [Finding("boot-allowlist", str(exc), allowlist_path)]
    selected = tuple(module.name for module in selection)
    if selected != allowlist.modules:
        findings.append(
            Finding(
                "boot-scope",
                f"selected modules {list(selected)} do not match allowlist {list(allowlist.modules)}; "
                "a boot-contract edit must update the allowlist",
                allowlist_path,
            )
        )
    declared = declared_boot_patterns(repo, host)
    missing = [pattern for pattern in declared if pattern not in allowlist.sources]
    if missing:
        findings.append(
            Finding(
                "boot-scope",
                "boot scope grew without a declared boot-contract edit; missing allowlist sources: "
                + ", ".join(missing),
                allowlist_path,
            )
        )
    for source in allowlist.sources:
        if not expand_boot_pattern(repo, source):
            findings.append(
                Finding(
                    "boot-allowlist",
                    f"allowlist source {source} matches no current file (stale reference)",
                    allowlist_path,
                )
            )
    try:
        image_destinations = image_destination_files(repo, host)
    except (ModuleError, ChangeImpactError) as exc:
        findings.append(Finding("boot-allowlist", str(exc), allowlist_path))
        image_destinations = set()
    for destination in sorted(image_destinations):
        if not destination_covered(destination, allowlist.destinations):
            findings.append(
                Finding(
                    "boot-scope",
                    f"image installs undeclared destination {destination}; update {allowlist_path}",
                    allowlist_path,
                )
            )
    for declared_dest in allowlist.destinations:
        if not any(
            destination_covered(current, (declared_dest,)) for current in image_destinations
        ):
            findings.append(
                Finding(
                    "boot-allowlist",
                    f"allowlist destination {declared_dest} matches no current image file (stale reference)",
                    allowlist_path,
                )
            )
    try:
        packages = rendered_packages(repo, host)
        units = rendered_enabled_units(repo, host)
    except (ModuleError, ChangeImpactError) as exc:
        findings.append(Finding("boot-allowlist", str(exc), allowlist_path))
        packages = set()
        units = set()
    for package in sorted(packages - set(allowlist.packages)):
        findings.append(
            Finding(
                "boot-scope",
                f"image installs undeclared package {package}; update {allowlist_path}",
                allowlist_path,
            )
        )
    for unit in sorted(units - set(allowlist.enabled_units)):
        findings.append(
            Finding(
                "boot-scope",
                f"image enables undeclared unit {unit}; update {allowlist_path}",
                allowlist_path,
            )
        )
    for package in sorted(set(allowlist.packages) - packages):
        findings.append(
            Finding(
                "boot-allowlist",
                f"allowlist package {package} is not installed by the current image "
                "(stale reference)",
                allowlist_path,
            )
        )
    for unit in sorted(set(allowlist.enabled_units) - units):
        findings.append(
            Finding(
                "boot-allowlist",
                f"allowlist enabled unit {unit} is not enabled by the current image "
                "(stale reference)",
                allowlist_path,
            )
        )
    # Module file manifests must explain every persistent fragment COPY.
    for module in selection:
        manifest_path = f"units/platform/state/modules/{module.name}/module.toml"
        destinations = module_fragment_destinations(repo, module)
        for destination in sorted(destinations):
            if not destination_covered(destination, module.files):
                findings.append(
                    Finding(
                        "module-manifest",
                        f"module {module.name} fragment installs {destination}, not declared in module.toml files",
                        manifest_path,
                    )
                )
    return findings


def module_fragment_destinations(repo: Path, module: Any) -> set[str]:
    destinations: set[str] = set()
    for relative in module.fragments:
        path = repo / relative
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        for instruction in containerfile_instructions(text):
            match = re.match(r"^(COPY|ADD)\s+(.*)$", instruction, re.DOTALL)
            if match is None:
                continue
            tokens = _split_tokens(match.group(2))
            values = [token for token in tokens if not token.startswith("--")]
            if len(values) < 2:
                continue
            destination = values[-1]
            if destination.startswith(("/run/", "/tmp/", "/build", "/src", "$")):
                continue
            normalized, trailing = _normalize_destination(destination)
            if _is_temp_destination(normalized):
                continue
            if trailing or len(values) > 2:
                destinations.add(normalized.rstrip("/") + "/")
            else:
                destinations.add(normalized)
    return destinations


# --- cross-domain user reads -------------------------------------------------


GENERATED_DIRS = frozenset({"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".venv"})


def _user_runtime_files(repo: Path) -> list[Path]:
    files: list[Path] = []
    for root in _user_unit_roots(repo):
        root_path = repo / root
        if not root_path.is_dir():
            continue
        for path in sorted(root_path.rglob("*")):
            if not path.is_file():
                continue
            if any(part in GENERATED_DIRS for part in path.parts):
                continue
            relative = path.relative_to(repo).as_posix()
            if "/tests/" in relative or path.name in {"README.md", "runbook.md"}:
                continue
            if path.suffix in {".md", ".lock", ".pyc", ".pyo"}:
                continue
            if path.suffix == ".toml" and "/state/" not in relative:
                continue
            files.append(path)
    return sorted(set(files))


MACHINE_TREE_REF = re.compile(
    r"units[\s/\\()]*hosts[\s/\\()]*(?:server|edge|laptop|tang)\b"
    r"|units[\s/\\()]*(?:materia|platform|secrets|tofu|tooling)\b",
    re.IGNORECASE,
)


def cross_domain_findings(repo: Path) -> list[Finding]:
    findings: list[Finding] = []
    for path in _user_runtime_files(repo):
        relative = path.relative_to(repo).as_posix()
        if relative.removeprefix("units/") in CROSS_DOMAIN_LEGACY:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        code_lines: list[str] = []
        for raw in text.splitlines():
            stripped = raw.strip()
            if not stripped or stripped.startswith("#"):
                continue
            # Strip inline comments conservatively for shell/Python lines.
            if " #" in stripped and not stripped.startswith(('"', "'")):
                stripped = stripped.split(" #", 1)[0]
            if re.match(r"^(?:printf|echo)\b", stripped):
                continue
            code_lines.append(stripped)
        joined = " ".join(code_lines)
        # Normalize common quoted path pieces (`"units" / "hosts" / "server"`)
        normalized = re.sub(r"[\"'`]", "", joined)
        match = MACHINE_TREE_REF.search(normalized)
        if match is not None:
            findings.append(
                Finding(
                    "cross-domain",
                    f"user-domain file reads or names the machine tree ({match.group(0)!r})",
                    relative,
                )
            )
    return findings


# --- full guard and CLI ------------------------------------------------------


def guard_findings(repo: Path, tracked: Sequence[str] | None = None) -> list[Finding]:
    repo = repo.resolve()
    paths = tuple(tracked) if tracked is not None else git_tracked(repo)
    catalog = PlaneCatalog(repo, paths)
    findings: list[Finding] = []
    for host in catalog._present_hosts():
        findings.extend(boot_scope_findings(repo, host))
    findings.extend(layer_findings(repo))
    findings.extend(wrong_plane_findings(repo))
    findings.extend(cross_domain_findings(repo))
    # Unowned tracked paths are a guard failure too.
    for path in paths:
        impact = catalog.impact(path)
        if impact.unowned:
            findings.append(Finding("unowned", "tracked path has no delivery target", path))
    return findings


def unowned_paths(repo: Path, paths: Sequence[str]) -> list[str]:
    catalog = build_catalog(repo)
    return [path for path in paths if catalog.impact(path).unowned]


def diff_paths(repo: Path, before: str, after: str) -> list[str]:
    proc = subprocess.run(
        ["git", "-C", str(repo), "diff", "--no-renames", "--name-only", before, after],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise ChangeImpactError(f"cannot diff {before}..{after}: {proc.stderr.strip()}")
    return [line for line in proc.stdout.splitlines() if line]


@dataclass(frozen=True)
class DiffReport:
    paths: tuple[PathImpact, ...]
    affected_artifacts: tuple[str, ...]
    planes: tuple[str, ...]
    reboot_impact: str
    guards: tuple[Finding, ...] = ()

    def to_dict(self, *, before: str = "", after: str = "") -> dict[str, Any]:
        return {
            "before": before,
            "after": after,
            "paths": [impact.to_dict() for impact in self.paths],
            "affected_artifacts": list(self.affected_artifacts),
            "planes": list(self.planes),
            "reboot_impact": self.reboot_impact,
            "guards": [finding.__dict__ for finding in self.guards],
        }


def build_report(
    repo: Path,
    paths: Sequence[str],
    *,
    check_full_guards: bool = False,
    tracked: Sequence[str] | None = None,
) -> DiffReport:
    catalog = build_catalog(repo, tracked)
    impacts = tuple(catalog.impact(path) for path in paths)
    artifacts = _ordered_unique(artifact for impact in impacts for artifact in impact.artifacts)
    planes = _ordered_unique(plane for impact in impacts for plane in impact.planes)
    reboot = "none"
    for impact in impacts:
        if REBOOT_ORDER[impact.reboot] > REBOOT_ORDER[reboot]:
            reboot = impact.reboot
    guards: list[Finding] = []
    if check_full_guards:
        guards = guard_findings(repo, tracked)
    for impact in impacts:
        if impact.unowned and not any(
            finding.rule == "unowned" and finding.path == impact.path for finding in guards
        ):
            guards.append(Finding("unowned", "path has no delivery target", impact.path))
    return DiffReport(impacts, artifacts, planes, reboot, tuple(guards))


def _usage() -> str:
    return (
        "usage: homelab-tooling change-impact [--path PATH]... [--paths FILE|-] "
        "[--changed BEFORE [AFTER]] [--check] [--json] [--github-output] [PATH]...\n"
        "\n"
        "Classify every path to delivery targets, artifacts, planes and reboot impact.\n"
        "--check runs the boot allowlist, module/layer manifest, wrong-plane, collision\n"
        "and cross-domain guards (and fails on unowned paths)."
    )


def _die(message: str, code: int = 2) -> NoReturn:
    raise ToolError(f"change-impact: {message}", code)


def _print_findings(findings: Sequence[Finding]) -> None:
    for finding in findings:
        print(f"change-impact: {finding}", file=sys.stderr)


def _append_github_outputs(
    report: DiffReport,
    *,
    unowned: Sequence[str],
    findings: Sequence[Finding],
) -> None:
    output_path = os.environ.get("GITHUB_OUTPUT", "")
    lines = [
        f"reboot-impact={report.reboot_impact}",
        f"affected-artifacts={','.join(report.affected_artifacts)}",
        f"planes={','.join(report.planes)}",
        f"unowned={','.join(unowned)}",
        f"guard-findings={len(findings)}",
    ]
    payload = "\n".join(lines) + "\n"
    if output_path:
        with open(output_path, "a", encoding="utf-8") as handle:
            handle.write(payload)
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY", "")
    if summary_path:
        rows = "\n".join(
            f"| `{impact.path}` | {', '.join(impact.planes) or 'unowned'} | "
            f"{', '.join(impact.artifacts) or '-'} | {impact.reboot} |"
            for impact in report.paths
        )
        summary = (
            "### Change impact\n\n"
            f"- reboot impact: **{report.reboot_impact}**\n"
            f"- affected artifacts: {', '.join(report.affected_artifacts) or 'none'}\n"
            f"- planes: {', '.join(report.planes) or 'none'}\n"
            f"- guard findings: {len(findings)}\n\n"
            "| path | planes | artifacts | reboot |\n"
            "| --- | --- | --- | --- |\n"
            f"{rows}\n"
        )
        with open(summary_path, "a", encoding="utf-8") as handle:
            handle.write(summary)


def _change_impact_impl(args: list[str]) -> int:
    paths: list[str] = []
    paths_file = ""
    changed_before = ""
    changed_after = ""
    changed_mode = False
    check = False
    json_mode = False
    github_output = False
    index = 0
    while index < len(args):
        arg = args[index]
        if arg in ("-h", "--help"):
            print(_usage())
            return 0
        if arg == "--path":
            if index + 1 >= len(args) or not args[index + 1]:
                _die("--path needs a value")
            paths.append(args[index + 1])
            index += 2
        elif arg == "--paths":
            if index + 1 >= len(args) or not args[index + 1]:
                _die("--paths needs a file or -")
            paths_file = args[index + 1]
            index += 2
        elif arg == "--changed":
            changed_mode = True
            if (
                index + 2 < len(args)
                and not args[index + 1].startswith("-")
                and not args[index + 2].startswith("-")
            ):
                changed_before, changed_after = args[index + 1], args[index + 2]
                index += 3
            elif index + 1 < len(args) and not args[index + 1].startswith("-"):
                changed_before, changed_after = args[index + 1], "HEAD"
                index += 2
            else:
                _die("--changed needs BEFORE [AFTER]")
        elif arg == "--check":
            check = True
            index += 1
        elif arg == "--json":
            json_mode = True
            index += 1
        elif arg == "--github-output":
            github_output = True
            index += 1
        elif arg == "--":
            paths.extend(args[index + 1 :])
            break
        elif arg.startswith("-"):
            _die(f"unknown option: {arg}", 2)
        else:
            paths.append(arg)
            index += 1
    if paths_file and paths:
        _die("--paths takes no positional paths")
    if changed_mode and (paths_file or paths):
        _die("--changed takes no explicit paths")
    repo = repo_root()
    if paths_file:
        if paths_file == "-":
            text = sys.stdin.read()
        else:
            try:
                text = Path(paths_file).read_text(encoding="utf-8")
            except OSError:
                _die(f"cannot read {paths_file}")
        paths.extend(line for line in text.split("\n") if line)
    before = ""
    after = ""
    if changed_mode:
        try:
            paths = diff_paths(repo, changed_before, changed_after)
        except ChangeImpactError as exc:
            _die(str(exc))
        before, after = changed_before, changed_after
    if not paths and not check and not changed_mode:
        _die("no path, --paths, --changed or --check given")
    try:
        report = build_report(repo, paths, check_full_guards=check)
    except ChangeImpactError as exc:
        _die(str(exc), 1)
    unowned = [impact.path for impact in report.paths if impact.unowned]
    findings = list(report.guards)
    if json_mode:
        print(json.dumps(report.to_dict(before=before, after=after), ensure_ascii=False, indent=2))
    else:
        if not changed_mode and not check:
            for impact in report.paths:
                planes = ",".join(impact.planes) or "unowned"
                artifacts = ",".join(impact.artifacts) or "-"
                print(f"{impact.path}\t{planes}\t{artifacts}\t{impact.reboot}")
        else:
            if changed_mode:
                print(f"change-impact: {changed_before}..{changed_after}")
            for impact in report.paths:
                planes = ",".join(impact.planes) or "unowned"
                artifacts = ",".join(impact.artifacts) or "-"
                print(f"{impact.path}\t{planes}\t{artifacts}\t{impact.reboot}")
            print(f"affected artifacts: {', '.join(report.affected_artifacts) or 'none'}")
            print(f"planes: {', '.join(report.planes) or 'none'}")
            print(f"reboot impact: {report.reboot_impact}")
            if check:
                tracked_count = len(git_tracked(repo))
                print(
                    f"change-impact: {tracked_count} tracked paths checked, "
                    f"{len(unowned)} unowned, {len(findings)} guard finding(s)"
                )
    if findings:
        _print_findings(findings)
    if github_output:
        _append_github_outputs(report, unowned=unowned, findings=findings)
    return 1 if findings else 0


def change_impact(args: list[str]) -> int:
    return run_command(_change_impact_impl, args)


COMMANDS: dict[str, Callable[[list[str]], int]] = {"change-impact": change_impact}
