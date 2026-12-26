"""Derived static catalog, change-impact report and repository guards.

Every tracked path maps to delivery targets by deriving host image inputs from
the committed Containerfiles and pins, laptop sysext manifests, the app catalog
and the unit tree. Structural guards check static sysext boundaries, wrong-plane
final image inputs, user-domain references into the machine tree, and unowned
paths. No renderer, module selection manifest or hosts.d fact participates.
"""

from __future__ import annotations

import json
import os
import posixpath
import re
import subprocess
import sys
import tomllib
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NoReturn

from homelab.tooling import _catalog
from homelab.tooling._core import ToolError, glob_match, repo_root, run_command
from homelab.tooling._publish import (
    HOSTS,
    SYSEXT_HOST,
    DerivationError,
    boot_input_files,
    boot_patterns,
    containerfile_path,
    copy_sources,
    parse_payload_rows,
)

REBOOT_ORDER = {"none": 0, "soft": 1, "full": 2}
HOST_REBOOT = {"server": "soft", "edge": "soft", "laptop": "full"}
BOOT_PLANE = "bootc"
EXPECTED_LAPTOP_LAYERS = (
    "laptop-desktop-runtime",
    "laptop-session-apps",
    "laptop-credential-apps",
    "laptop-print-runtime",
)
PUBLISH_TOOLING = frozenset(
    {
        "images.py",
        "publish.py",
        "_publish.py",
        "_catalog.py",
        "ci_plan.py",
        "change_impact.py",
        "build_check.py",
        "cli.py",
    }
)
KNOWN_ROOT_FILES = frozenset(
    {
        ".editorconfig",
        ".githooks/pre-push",
        ".gitignore",
        ".python-version",
        ".sops.yaml",
        ".yamllint.yaml",
        ".dockerignore",
        ".containerignore",
        "README.md",
        "AGENTS.md",
        "pyproject.toml",
        "uv.lock",
        "mise.toml",
        "mise.lock",
        "units/mise.toml",
        "units/tasks.toml",
        "units/ruff.toml",
    }
)
RETIRED_DOTFILES_PROFILE = re.compile(r"^units/dotfiles/([^/]+)(?:/|$)")
GENERATED_DIRS = frozenset({"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".venv"})
MACHINE_TREE_REF = re.compile(
    r"units[\s/\\()]*hosts[\s/\\()]*(?:server|edge|laptop|tang)\b"
    r"|units[\s/\\()]*(?:materia|platform|secrets|tofu|tooling)\b",
    re.IGNORECASE,
)
CROSS_DOMAIN_LEGACY: dict[str, str] = {
    "dotfiles/engine/src/homelab/dotfiles/sudo.py": (
        "user-env sudo pin check still names the server checkout; the pins move "
        "behind a runtime contract when the root installer retires"
    ),
}
FORBIDDEN_IMAGE_COPY_PREFIXES = (
    "units/python-base",
    "units/tooling",
    "units/agents/agent-runtime",
    "units/agents/assistant",
    "units/agents/agent-jmap",
    "units/agents/agent-egress",
    "units/agents/browser",
)
FORBIDDEN_POLICY_TOKENS = ("sigstoreSigned", "signedBy", "keyPath")


class ChangeImpactError(Exception):
    """A tree, manifest or diff could not be classified."""


@dataclass(frozen=True)
class Target:
    plane: str
    kind: str
    name: str
    artifacts: tuple[str, ...]
    reboot: str
    hosts: tuple[str, ...] = ()


@dataclass(frozen=True)
class PathImpact:
    path: str
    targets: tuple[Target, ...]
    unowned: bool = False

    @property
    def planes(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(target.plane for target in self.targets))

    @property
    def artifacts(self) -> tuple[str, ...]:
        return tuple(
            dict.fromkeys(artifact for target in self.targets for artifact in target.artifacts)
        )

    @property
    def reboot(self) -> str:
        value = "none"
        for target in self.targets:
            if REBOOT_ORDER.get(target.reboot, 0) > REBOOT_ORDER[value]:
                value = target.reboot
        return value

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "planes": list(self.planes),
            "artifacts": list(self.artifacts),
            "reboot": self.reboot,
            "targets": [
                {
                    "plane": target.plane,
                    "kind": target.kind,
                    "name": target.name,
                    "artifacts": list(target.artifacts),
                    "reboot": target.reboot,
                    "hosts": list(target.hosts),
                }
                for target in self.targets
            ],
        }


@dataclass(frozen=True)
class Finding:
    rule: str
    message: str
    path: str


@dataclass(frozen=True)
class LayerManifest:
    host: str
    name: str
    path: str
    sources: tuple[str, ...]
    closure: bool
    packages: str
    manifest_path: Path = field(compare=False, repr=False)

    def to_dict(self) -> dict[str, Any]:
        return {
            "host": self.host,
            "name": self.name,
            "path": self.path,
            "sources": list(self.sources),
        }


def git_tracked(repo: Path) -> tuple[str, ...]:
    proc = subprocess.run(
        ["git", "-C", str(repo), "ls-files"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return ()
    return tuple(line for line in proc.stdout.splitlines() if line)


def _canonical_layer_name(host: str, raw: str) -> str:
    if not raw:
        raise ChangeImpactError(f"{host}: layer manifest has no name")
    if raw == host or raw.startswith(f"{host}-"):
        name = raw
    else:
        name = f"{host}-{raw}"
    if re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name) is None:
        raise ChangeImpactError(f"{host}: invalid layer name {raw!r}")
    return name


def load_layer_manifests(repo: Path) -> list[LayerManifest]:
    """Read every committed layer manifest and validate its local sources."""

    repo = repo.resolve()
    manifests: list[LayerManifest] = []
    hosts_root = repo / "units/hosts"
    if not hosts_root.is_dir():
        return []
    for host_dir in sorted(hosts_root.iterdir(), key=lambda item: item.name):
        if not host_dir.is_dir():
            continue
        host = host_dir.name
        layers_dir = host_dir / "state/sysext/layers"
        if not layers_dir.is_dir():
            continue
        for layer_dir in sorted(layers_dir.iterdir(), key=lambda item: item.name):
            manifest_path = layer_dir / "manifest.toml"
            if not manifest_path.is_file():
                continue
            try:
                data = tomllib.loads(manifest_path.read_text(encoding="utf-8"))
            except (OSError, tomllib.TOMLDecodeError) as exc:
                raise ChangeImpactError(
                    f"cannot read layer manifest {manifest_path}: {exc}"
                ) from exc
            if not isinstance(data, dict):
                raise ChangeImpactError(f"malformed layer manifest: {manifest_path}")
            raw_name = data.get("name", layer_dir.name)
            if not isinstance(raw_name, str):
                raise ChangeImpactError(f"{manifest_path}: name must be a string")
            name = _canonical_layer_name(host, raw_name)
            if layer_dir.name not in (name, raw_name):
                raise ChangeImpactError(
                    f"{manifest_path}: directory {layer_dir.name!r} does not belong to layer {name}"
                )
            source_dir = (layer_dir / str(data.get("source_dir", "."))).resolve()
            payload = (source_dir / str(data.get("payload", "payload.tsv"))).resolve()
            packages = (source_dir / str(data.get("packages", "packages.txt"))).resolve()
            try:
                payload.relative_to(repo)
                packages.relative_to(repo)
            except ValueError as exc:
                raise ChangeImpactError(f"{manifest_path}: payload escapes the repository") from exc
            sources: set[str] = {manifest_path.relative_to(repo).as_posix()}
            for item in layer_dir.rglob("*"):
                if item.is_file():
                    sources.add(item.relative_to(repo).as_posix())
            if payload.is_file():
                for source, _dest in parse_payload_rows(payload):
                    if source.startswith("/"):
                        continue
                    if not (repo / source).exists():
                        raise ChangeImpactError(
                            f"{manifest_path}: payload source is missing: {source}"
                        )
                    sources.add(source)
            manifests.append(
                LayerManifest(
                    host=host,
                    name=name,
                    path=manifest_path.relative_to(repo).as_posix(),
                    sources=tuple(sorted(sources)),
                    closure=data.get("closure") is True,
                    packages=packages.relative_to(repo).as_posix(),
                    manifest_path=manifest_path,
                )
            )
    return manifests


def _ordered_unique(values: Iterable[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(values))


def _user_unit_roots(repo: Path, tracked: Sequence[str]) -> tuple[str, ...]:
    roots: list[str] = []
    for path in tracked:
        if posixpath.basename(path) != "unit.toml":
            continue
        manifest = repo / path
        try:
            data = tomllib.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError):
            continue
        if data.get("scope") == "user":
            roots.append(posixpath.dirname(path))
    return tuple(sorted(roots))


@dataclass
class PlaneCatalog:
    repo: Path
    tracked: tuple[str, ...]
    _boot_patterns: dict[str, tuple[str, ...]] = field(default_factory=dict)
    _boot_files: dict[str, frozenset[str]] = field(default_factory=dict)
    _layers: tuple[LayerManifest, ...] = field(default_factory=tuple)
    _app_inputs: tuple[tuple[str, Target], ...] = field(default_factory=tuple)
    _unit_roots: frozenset[str] = frozenset()
    _user_roots: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        self._unit_roots = frozenset(
            posixpath.dirname(path)
            for path in self.tracked
            if posixpath.basename(path) == "unit.toml"
        )
        self._user_roots = frozenset(_user_unit_roots(self.repo, self.tracked))
        for host in HOSTS:
            try:
                self._boot_patterns[host] = tuple(boot_patterns(self.repo, host))
                self._boot_files[host] = frozenset(boot_input_files(self.repo, host))
            except DerivationError:
                try:
                    self._boot_patterns[host] = (containerfile_path(host),)
                except DerivationError:
                    self._boot_patterns[host] = ()
                self._boot_files[host] = frozenset()
        try:
            self._layers = tuple(load_layer_manifests(self.repo))
        except ChangeImpactError:
            self._layers = ()
        app_entries: list[tuple[str, Target]] = []
        for name in _catalog.PUBLISH_PLAN_ORDER:
            try:
                dockerfile = _catalog.built_dockerfile(name)
            except KeyError:
                continue
            target = Target("app-image", "app-image", name, (f"{name}-image",), "none")
            app_entries.append((dockerfile, target))
            path = self.repo / dockerfile
            if path.is_file():
                try:
                    for source in copy_sources(path, allow_add=True):
                        clean = source.rstrip("/")
                        base = self.repo / clean
                        if base.is_dir():
                            app_entries.append((f"{clean}/**", target))
                        else:
                            app_entries.append((clean, target))
                except DerivationError:
                    pass
        if any(path.startswith("units/recovery/") for path in self.tracked):
            recovery = Target("app-image", "app-image", "recovery", ("recovery-image",), "none")
            for path in self.tracked:
                if path.startswith("units/recovery/"):
                    app_entries.append((path, recovery))
        self._app_inputs = tuple(dict.fromkeys(app_entries))

    def boot_hosts(self, path: str) -> tuple[str, ...]:
        hosts: list[str] = []
        for host in HOSTS:
            if path in self._boot_files.get(host, frozenset()) or any(
                glob_match(path, pattern) for pattern in self._boot_patterns.get(host, ())
            ):
                hosts.append(host)
        return tuple(hosts)

    def _host_boot_target(self, host: str) -> Target:
        return Target(
            BOOT_PLANE,
            "host-image",
            host,
            (f"{host}-image",),
            HOST_REBOOT.get(host, "soft"),
            (host,),
        )

    def _boot_target(self, hosts: tuple[str, ...]) -> Target:
        if len(hosts) == 1:
            return self._host_boot_target(hosts[0])
        reboot = max(
            (HOST_REBOOT.get(host, "soft") for host in hosts), key=lambda r: REBOOT_ORDER[r]
        )
        return Target(
            BOOT_PLANE,
            "shared-boot-contract",
            "shared-boot-contract",
            tuple(f"{host}-image" for host in hosts),
            reboot,
            hosts,
        )

    def _layer_target(self, layer: LayerManifest) -> Target:
        return Target(
            "sysext",
            "sysext-layer",
            layer.name,
            (f"{layer.host}-{layer.name}.sysext",),
            "none",
            (layer.host,),
        )

    def _sysext_targets(self, path: str) -> list[Target]:
        targets: list[Target] = []
        for layer in self._layers:
            if path == layer.path or path in layer.sources:
                targets.append(self._layer_target(layer))
                continue
            layer_dir = posixpath.dirname(layer.path)
            if path.startswith(layer_dir + "/"):
                targets.append(self._layer_target(layer))
                continue
            if layer.closure and path in {
                sibling.packages
                for sibling in self._layers
                if sibling.host == layer.host and sibling.name != layer.name
            }:
                targets.append(self._layer_target(layer))
        if path.startswith("units/platform/state/sysext/"):
            for layer in self._layers:
                targets.append(self._layer_target(layer))
        if path == f"units/hosts/{SYSEXT_HOST}/state/sysext/layers.toml":
            artifacts = tuple(f"{layer.host}-{layer.name}.sysext" for layer in self._layers)
            if artifacts:
                targets.append(
                    Target(
                        "sysext",
                        "sysext-config",
                        "laptop-layers",
                        artifacts,
                        "none",
                        (SYSEXT_HOST,),
                    )
                )
        if path in {".github/workflows/publish.yml", ".github/workflows/publish-sysext.yml"}:
            for layer in self._layers:
                targets.append(self._layer_target(layer))
        return targets

    def _publish_tooling_target(self, path: str) -> Target | None:
        prefix = "units/tooling/src/homelab/tooling/"
        if not path.startswith(prefix):
            return None
        name = path[len(prefix) :]
        if "/" in name or name not in PUBLISH_TOOLING:
            return None
        artifacts = tuple(
            [
                *(f"{name}-image" for name in _catalog.PUBLISH_PLAN_ORDER),
                *(f"{host}-image" for host in HOSTS),
                *(f"{layer.host}-{layer.name}.sysext" for layer in self._layers),
            ]
        )
        return Target("ci", "publish-tooling", name, tuple(artifacts), "none", HOSTS)

    def _owned_fallback(self, path: str) -> bool:
        if path in KNOWN_ROOT_FILES:
            return True
        if path.startswith((".github/", "docs/")):
            return True
        for root in self._unit_roots:
            if path == root or path.startswith(root + "/"):
                return True
        explicit_roots = (
            "components/",
            "secrets/",
            "hosts.toml",
            "units/hosts/",
            "units/platform/",
            "units/materia/",
            "units/tooling/",
            "units/tofu/",
            "units/secrets/",
            "units/recovery/",
            "units/agents/",
            "units/python-base/",
            "units/boot-helper/",
            "units/homelab/",
        )
        if path.startswith(explicit_roots):
            return True
        return any(path == root or path.startswith(root + "/") for root in self._user_roots)

    def impact(self, path: str) -> PathImpact:
        normalized = path[2:] if path.startswith("./") else path
        targets: list[Target] = []
        hosts = self.boot_hosts(normalized)
        if hosts:
            targets.append(self._boot_target(hosts))
        ignition = re.match(r"^units/hosts/([^/]+)/state/ignition/", normalized)
        if ignition is not None and ignition.group(1) in (*HOSTS, "tang"):
            host = ignition.group(1)
            targets.append(
                Target(BOOT_PLANE, "host-ignition", host, (f"{host}-ignition",), "none", (host,))
            )
        if (
            normalized.startswith(f"units/hosts/{SYSEXT_HOST}/state/sysext/")
            or normalized.startswith("units/platform/state/sysext/")
            or normalized
            in {".github/workflows/publish.yml", ".github/workflows/publish-sysext.yml"}
        ):
            targets.extend(self._sysext_targets(normalized))
        if normalized.startswith("units/hosts/tang/"):
            targets.append(Target("tang", "tang-shell", "tang", ("tang-shell",), "none", ("tang",)))
        tooling = self._publish_tooling_target(normalized)
        if tooling is not None:
            targets.append(tooling)
        materia = re.match(r"^components/([^/]+)/", normalized)
        if materia is not None:
            component = materia.group(1)
            targets.append(
                Target(
                    "materia",
                    "materia-component",
                    component,
                    (f"materia:{component}",),
                    "none",
                )
            )
        elif (
            normalized.startswith("components/")
            or normalized.startswith("secrets/")
            or normalized == "hosts.toml"
        ):
            targets.append(Target("materia", "materia-state", "state", ("materia-state",), "none"))
        elif normalized.startswith("units/materia/"):
            targets.append(
                Target("materia", "materia-tooling", "materia", ("materia-tooling",), "none")
            )
        for root in sorted(self._user_roots):
            if normalized == root or normalized.startswith(root + "/"):
                profile = root.rsplit("/", 1)[-1]
                targets.append(
                    Target("mise", "mise-user", profile, (f"dotfiles:{profile}",), "none")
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
        if normalized in {
            "mise.toml",
            "mise.lock",
            "units/mise.toml",
            "units/tasks.toml",
        } or normalized.endswith("/mise.toml"):
            targets.append(Target("mise", "mise", "mise-config", ("mise-config",), "none"))
        if normalized.startswith("units/tofu/"):
            targets.append(Target("tofu", "tofu", "tofu", ("tofu",), "none"))
        for pattern, target in self._app_inputs:
            if pattern == normalized or glob_match(normalized, pattern):
                if target not in targets:
                    targets.append(target)
                break
        if not targets and self._owned_fallback(normalized):
            targets.append(Target("ci", "ci-only", "ci", ("ci",), "none"))
        unique = tuple(dict.fromkeys(targets))
        return PathImpact(normalized, unique, unowned=not unique)


def build_catalog(repo: Path, tracked: Sequence[str] | None = None) -> PlaneCatalog:
    repo = repo.resolve()
    paths = tuple(tracked) if tracked is not None else git_tracked(repo)
    return PlaneCatalog(repo, paths)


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


def layer_findings(repo: Path) -> list[Finding]:
    findings: list[Finding] = []
    try:
        manifests = load_layer_manifests(repo)
    except ChangeImpactError as exc:
        return [Finding("layer-manifest", str(exc), "units/hosts")]
    by_host: dict[str, list[LayerManifest]] = {}
    for manifest in manifests:
        by_host.setdefault(manifest.host, []).append(manifest)
    for host in HOSTS:
        host_layers = by_host.get(host, [])
        if host == "laptop":
            names = tuple(sorted(layer.name for layer in host_layers))
            if names != tuple(sorted(EXPECTED_LAPTOP_LAYERS)):
                findings.append(
                    Finding(
                        "layer-manifest",
                        f"laptop layers must be exactly {list(EXPECTED_LAPTOP_LAYERS)}, found {list(names)}",
                        f"units/hosts/{host}/state/sysext/layers",
                    )
                )
        elif host_layers:
            findings.append(
                Finding(
                    "layer-manifest",
                    f"{host} must not declare sysext layers",
                    f"units/hosts/{host}/state/sysext/layers",
                )
            )
    destinations: dict[str, str] = {}
    for manifest in manifests:
        layer_dir = (repo / manifest.path).parent
        try:
            data = tomllib.loads((repo / manifest.path).read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError) as exc:
            findings.append(Finding("layer-manifest", str(exc), manifest.path))
            continue
        requires = data.get("requires", [])
        if not isinstance(requires, list) or any(not isinstance(item, str) for item in requires):
            findings.append(Finding("layer-manifest", "requires must be a list", manifest.path))
            requires = []
        available = {layer.name for layer in manifests if layer.host == manifest.host}
        for dependency in requires:
            canonical = (
                dependency
                if dependency.startswith(f"{manifest.host}-")
                else f"{manifest.host}-{dependency}"
            )
            if canonical not in available:
                findings.append(
                    Finding("layer-manifest", f"requires unknown layer {dependency}", manifest.path)
                )
        payload = layer_dir / "payload.tsv"
        if not payload.is_file():
            findings.append(Finding("layer-manifest", "missing payload.tsv", manifest.path))
            continue
        try:
            rows = parse_payload_rows(payload)
        except DerivationError as exc:
            findings.append(Finding("layer-manifest", str(exc), manifest.path))
            continue
        for source, dest in rows:
            if dest == "/etc" or dest.startswith("/etc/"):
                findings.append(
                    Finding(
                        "wrong-plane",
                        f"sysext layer {manifest.name} rejects /etc destination {dest}",
                        manifest.path,
                    )
                )
            if not (dest.startswith("/usr/") or dest.startswith("/opt/")):
                findings.append(
                    Finding(
                        "layer-manifest",
                        f"sysext layer {manifest.name} destination must be /usr or /opt: {dest}",
                        manifest.path,
                    )
                )
            if not source.startswith("/") and not (repo / source).is_file():
                findings.append(
                    Finding(
                        "layer-manifest",
                        f"sysext layer {manifest.name} payload source is missing: {source}",
                        manifest.path,
                    )
                )
            owner = destinations.get(dest)
            if owner is not None and owner != manifest.name:
                findings.append(
                    Finding(
                        "layer-collision",
                        f"payload destination {dest} is shipped by both {owner} and {manifest.name}",
                        manifest.path,
                    )
                )
            destinations[dest] = manifest.name
    network = repo / "units/hosts/laptop/state/sysext/layers/laptop-network"
    if network.exists():
        findings.append(
            Finding(
                "layer-manifest",
                "laptop-network layer must be absent",
                "units/hosts/laptop/state/sysext/layers/laptop-network",
            )
        )
    for host in ("server", "edge"):
        if (repo / f"units/hosts/{host}/state/sysext").exists():
            findings.append(
                Finding(
                    "layer-manifest",
                    f"{host} must not carry sysext support",
                    f"units/hosts/{host}/state/sysext",
                )
            )
    return findings


def wrong_plane_findings(repo: Path) -> list[Finding]:
    findings: list[Finding] = []
    for host in HOSTS:
        relative = containerfile_path(host)
        path = repo / relative
        if not path.is_file():
            continue
        try:
            sources = copy_sources(path, allow_add=True)
        except DerivationError:
            continue
        for source in sources:
            for prefix in FORBIDDEN_IMAGE_COPY_PREFIXES:
                if source == prefix or source.startswith(prefix + "/"):
                    findings.append(
                        Finding(
                            "wrong-plane",
                            f"{host} final image copies {source}, which is not a boot-contract input",
                            relative,
                        )
                    )
        text = path.read_text(encoding="utf-8")
        if re.search(r"homelab\.tooling", text.split("AS validate", 1)[0]):
            findings.append(
                Finding(
                    "wrong-plane",
                    f"{host} final image references homelab.tooling",
                    relative,
                )
            )
    policy = repo / "units/platform/state/containers/policy.json"
    if policy.is_file():
        text = policy.read_text(encoding="utf-8", errors="ignore")
        for token in FORBIDDEN_POLICY_TOKENS:
            if token in text:
                findings.append(
                    Finding(
                        "wrong-plane",
                        f"container policy carries removed signing token {token}",
                        "units/platform/state/containers/policy.json",
                    )
                )
    for relative in (
        "units/platform/state/modules",
        "units/platform/state/hosts.d",
        "units/platform/state/containers/cosign.pub",
        "units/platform/state/containers/sysext-verity.pem",
        "units/platform/state/containers/render-policy.sh",
        "units/platform/state/containers/policy.d",
        "units/platform/state/containers/registries.d",
    ):
        if (repo / relative).exists():
            findings.append(
                Finding("wrong-plane", f"removed artifact is present: {relative}", relative)
            )
    return findings


def _user_runtime_files(repo: Path) -> list[Path]:
    from homelab.tooling.scope import load_unit_scopes

    files: list[Path] = []
    try:
        scopes = load_unit_scopes(repo)
    except (OSError, ValueError):
        return []
    for root in sorted(path for path, scope in scopes.items() if scope == "user"):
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
            if " #" in stripped and not stripped.startswith(('"', "'")):
                stripped = stripped.split(" #", 1)[0]
            if re.match(r"^(?:printf|echo)\b", stripped):
                continue
            code_lines.append(stripped)
        joined = " ".join(code_lines)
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


def guard_findings(repo: Path, tracked: Sequence[str] | None = None) -> list[Finding]:
    repo = repo.resolve()
    paths = tuple(tracked) if tracked is not None else git_tracked(repo)
    catalog = PlaneCatalog(repo, paths)
    findings: list[Finding] = []
    findings.extend(layer_findings(repo))
    findings.extend(wrong_plane_findings(repo))
    findings.extend(cross_domain_findings(repo))
    for path in paths:
        if catalog.impact(path).unowned:
            findings.append(Finding("unowned", "tracked path has no delivery target", path))
    unique: list[Finding] = []
    seen: set[tuple[str, str, str]] = set()
    for finding in findings:
        key = (finding.rule, finding.path, finding.message)
        if key in seen:
            continue
        seen.add(key)
        unique.append(finding)
    return unique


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
    guards: list[Finding] = list(guard_findings(repo, tracked)) if check_full_guards else []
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
        "--check runs the static plane, sysext-boundary and ownership guards."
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
