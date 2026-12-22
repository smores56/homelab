"""Source module catalog and build-time Containerfile rendering for bootc hosts."""

from __future__ import annotations

import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

from homelab.tooling._core import die, repo_root, run_command

HOSTS = ("server", "edge", "laptop", "tang")

MODULES_DIR = "units/platform/state/modules"
TEMPLATE_FILE = f"{MODULES_DIR}/Containerfile.in"


def boot_allowlist_path(host: str) -> str:
    if not HOST_NAME.fullmatch(host):
        raise ModuleError(f"invalid host name: {host}")
    return f"units/hosts/{host}/image/boot-allowlist.toml"


APPROVED_MODULES = (
    "core-boot",
    "boot-helper-runtime",
    "boot-secrets",
    "storage-zfs",
    "local-auth",
    "tailnet",
    "firewall",
    "update-plane",
    "container-policy",
    "materia-runtime",
    "sysext-support",
    "hardware-nvidia",
    "desktop-login",
)
REQUIRED_MODULES = ("core-boot", "sysext-support")

HOST_PINS_FILES: dict[str, tuple[str, ...]] = {
    "server": ("units/platform/state/pins.env",),
    "edge": ("units/platform/state/pins.env",),
    "laptop": ("units/platform/state/pins.env", "units/hosts/laptop/state/pins.env"),
    "tang": ("units/hosts/tang/state/pins.env",),
}

# Build definitions and build-time inputs that shape every host image. Runtime
# trees, workspace sources, docs, check modules and the python-base README are
# deliberately absent: they are not part of the declared boot contract.
# Python-base inputs belong only to the boot-helper-runtime module that selects
# them, so a host without that module (tang) does not depend on them.
FIXED_BOOT_PATTERNS = (
    ".containerignore",
    "units/platform/state/pins.env",
    "units/tooling/src/homelab/tooling/images.py",
    "units/tooling/src/homelab/tooling/publish.py",
    "units/tooling/src/homelab/tooling/_publish.py",
    "units/tooling/src/homelab/tooling/_core.py",
    "units/tooling/src/homelab/tooling/ci_plan.py",
    "units/tooling/src/homelab/tooling/cli.py",
    "units/tooling/src/homelab/tooling/modules.py",
    ".github/workflows/publish-bootc.yml",
    ".github/workflows/publish.yml",
)

MODULE_NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
HOST_NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
INCLUDE = re.compile(r"\{\{include:([^{}]+)\}\}")
INCLUDE_SPEC = re.compile(r"^([a-z0-9]+(?:-[a-z0-9]+)*):([A-Za-z0-9._/-]+)$")

FORBIDDEN_PATH_PARTS = ("secrets/vault.yml",)
FORBIDDEN_BASENAMES = {"vault.yml", ".sops.yaml"}
FORBIDDEN_TEXT = (
    "secrets/vault.yml",
    "BEGIN PRIVATE KEY",
    "BEGIN RSA PRIVATE KEY",
    "BEGIN OPENSSH PRIVATE KEY",
    "AGE-SECRET-KEY-",
    "tskey-",
)

ALLOWED_MODULE_KEYS = frozenset({"name", "description", "requires", "fragments", "inputs", "files"})
ALLOWED_HOST_INPUT_KEYS = frozenset({"paths"})
ALLOWED_ALLOWLIST_KEYS = frozenset(
    {
        "schema",
        "host",
        "modules",
        "sources",
        "destinations",
        "packages",
        "enabled_units",
        "legacy",
    }
)
ALLOWED_LEGACY_KEYS = frozenset({"path", "reason", "kind"})


class ModuleError(Exception):
    """A module manifest, selection or build-context render was refused."""


@dataclass(frozen=True)
class Module:
    name: str
    path: Path
    description: str
    requires: tuple[str, ...]
    fragments: tuple[str, ...]
    inputs: tuple[str, ...]
    files: tuple[str, ...] = ()


@dataclass(frozen=True)
class LegacyException:
    path: str
    reason: str
    kind: str = ""


@dataclass(frozen=True)
class BootAllowlist:
    host: str
    modules: tuple[str, ...]
    sources: tuple[str, ...]
    destinations: tuple[str, ...]
    packages: tuple[str, ...]
    enabled_units: tuple[str, ...]
    legacy: tuple[LegacyException, ...]


def _read_text(path: Path, label: str) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ModuleError(f"cannot read {label}: {exc}") from exc


def _relative(repo: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(repo.resolve()).as_posix()
    except ValueError as exc:
        raise ModuleError(f"path escapes the repository: {path}") from exc


def _validate_relative_pattern(value: str, label: str) -> str:
    if not isinstance(value, str) or not value:
        raise ModuleError(f"{label} must be a non-empty path pattern")
    path = Path(value)
    if path.is_absolute() or ".." in path.parts:
        raise ModuleError(f"{label} escapes the repository: {value}")
    return value


def _scan_forbidden(module: Module, repo: Path) -> None:
    try:
        paths = sorted(module.path.rglob("*"))
    except OSError as exc:
        raise ModuleError(f"module {module.name}: cannot read tree: {exc}") from exc
    for path in paths:
        if path.is_symlink():
            resolved = path.resolve()
            try:
                resolved.relative_to(repo.resolve())
            except ValueError as exc:
                raise ModuleError(
                    f"module {module.name} contains a symlink outside the repository: "
                    f"{path.relative_to(repo).as_posix()}"
                ) from exc
        if not path.is_file():
            continue
        relative = path.relative_to(repo).as_posix()
        lowered = relative.lower()
        if (
            any(part in lowered for part in FORBIDDEN_PATH_PARTS)
            or path.name in FORBIDDEN_BASENAMES
        ):
            raise ModuleError(f"module {module.name} contains forbidden file: {relative}")
        try:
            data = path.read_bytes()
        except OSError as exc:
            raise ModuleError(f"cannot read module {module.name} file {relative}: {exc}") from exc
        text = data.decode("utf-8", errors="ignore")
        for needle in FORBIDDEN_TEXT:
            if needle in text:
                raise ModuleError(
                    f"module {module.name} contains forbidden content in {relative}: {needle}"
                )


def parse_module(repo: Path, directory: Path) -> Module:
    manifest_path = directory / "module.toml"
    if not manifest_path.is_file():
        raise ModuleError(f"module {directory.name} is missing module.toml")
    try:
        manifest = tomllib.loads(_read_text(manifest_path, f"{directory.name}/module.toml"))
    except tomllib.TOMLDecodeError as exc:
        raise ModuleError(f"malformed module.toml in module {directory.name}: {exc}") from exc
    if not isinstance(manifest, dict):
        raise ModuleError(f"malformed module.toml in module {directory.name}")
    unknown = set(manifest) - ALLOWED_MODULE_KEYS
    if unknown:
        raise ModuleError(
            f"module {directory.name} has unknown module.toml fields: {', '.join(sorted(unknown))}"
        )
    name = manifest.get("name", directory.name)
    if not isinstance(name, str) or not MODULE_NAME.fullmatch(name):
        raise ModuleError(f"module {directory.name} has invalid name: {name!r}")
    if name != directory.name:
        raise ModuleError(f"module {directory.name} names itself {name!r}")
    description = manifest.get("description", "")
    if not isinstance(description, str):
        raise ModuleError(f"module {name} description must be a string")
    requires_raw = manifest.get("requires", [])
    if not isinstance(requires_raw, list) or any(
        not isinstance(item, str) for item in requires_raw
    ):
        raise ModuleError(f"module {name} requires must be a list of module names")
    requires: list[str] = []
    for item in requires_raw:
        if not MODULE_NAME.fullmatch(item):
            raise ModuleError(f"module {name} requires invalid module name: {item!r}")
        if item == name:
            raise ModuleError(f"module {name} requires itself")
        if item in requires:
            raise ModuleError(f"module {name} lists duplicate requirement: {item}")
        requires.append(item)
    fragments_raw = manifest.get("fragments")
    fragments: list[str] = []
    if fragments_raw is not None:
        if not isinstance(fragments_raw, list) or any(
            not isinstance(item, str) for item in fragments_raw
        ):
            raise ModuleError(f"module {name} fragments must be a list of file paths")
        for item in fragments_raw:
            relative = _validate_relative_pattern(item, f"module {name} fragment")
            candidate = directory / relative
            if not candidate.is_file():
                raise ModuleError(f"module {name} names missing fragment: {item}")
            fragments.append(_relative(repo, candidate))
    else:
        for candidate in sorted((directory / "fragments").rglob("*.Containerfile")):
            if candidate.is_file():
                fragments.append(_relative(repo, candidate))
    inputs_raw = manifest.get("inputs", [])
    if not isinstance(inputs_raw, list) or any(not isinstance(item, str) for item in inputs_raw):
        raise ModuleError(f"module {name} inputs must be a list of path patterns")
    inputs = tuple(_validate_relative_pattern(item, f"module {name} input") for item in inputs_raw)
    files_raw = manifest.get("files", [])
    if not isinstance(files_raw, list) or any(not isinstance(item, str) for item in files_raw):
        raise ModuleError(f"module {name} files must be a list of image destination paths")
    files: list[str] = []
    for item in files_raw:
        if not item.startswith("/") or ".." in Path(item).parts:
            raise ModuleError(f"module {name} files entry must be an absolute image path: {item!r}")
        if item in files:
            raise ModuleError(f"module {name} lists duplicate file destination: {item}")
        files.append(item)
    module = Module(
        name=name,
        path=directory,
        description=description,
        requires=tuple(requires),
        fragments=tuple(fragments),
        inputs=inputs,
        files=tuple(files),
    )
    _scan_forbidden(module, repo)
    return module


def load_catalog(repo: Path) -> dict[str, Module]:
    root = repo / MODULES_DIR
    if not root.is_dir():
        raise ModuleError(f"module catalog is missing: {MODULES_DIR}")
    catalog: dict[str, Module] = {}
    for directory in sorted(root.iterdir(), key=lambda item: item.name):
        if not directory.is_dir():
            continue
        module = parse_module(repo, directory)
        if module.name in catalog:
            raise ModuleError(f"duplicate module in catalog: {module.name}")
        catalog[module.name] = module
    if not catalog:
        raise ModuleError(f"module catalog is empty: {MODULES_DIR}")
    for module in catalog.values():
        for requirement in module.requires:
            if requirement not in catalog:
                raise ModuleError(f"module {module.name} requires unknown module {requirement}")

    def check_cycle(name: str, trail: tuple[str, ...]) -> None:
        if name in trail:
            cycle = " -> ".join((*trail[trail.index(name) :], name))
            raise ModuleError(f"module requirement cycle: {cycle}")
        for requirement in catalog[name].requires:
            check_cycle(requirement, (*trail, name))

    for name in catalog:
        check_cycle(name, ())
    return catalog


def host_selection_path(host: str) -> str:
    if not HOST_NAME.fullmatch(host):
        raise ModuleError(f"invalid host name: {host}")
    return f"units/hosts/{host}/image/modules.txt"


def load_selection(
    repo: Path, host: str, catalog: dict[str, Module] | None = None
) -> tuple[Module, ...]:
    if catalog is None:
        catalog = load_catalog(repo)
    path = repo / host_selection_path(host)
    if not path.is_file():
        raise ModuleError(f"missing module selection for {host}: {host_selection_path(host)}")
    text = _read_text(path, host_selection_path(host))
    names: list[str] = []
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if not MODULE_NAME.fullmatch(line):
            raise ModuleError(f"invalid module name in {host} selection: {line!r}")
        if line in names:
            raise ModuleError(f"duplicate module in {host} selection: {line}")
        if line not in catalog:
            raise ModuleError(f"unknown module in {host} selection: {line}")
        names.append(line)
    for required in REQUIRED_MODULES:
        if required not in names:
            raise ModuleError(f"host {host} is missing required module: {required}")
    chosen = set(names)
    for name in names:
        for requirement in catalog[name].requires:
            if requirement not in chosen:
                raise ModuleError(
                    f"module {name} requires module {requirement}, which host {host} does not select"
                )
    order = {name: index for index, name in enumerate(APPROVED_MODULES)}
    ordered = sorted(
        names,
        key=lambda item: (order.get(item, len(order)), item if item not in order else ""),
    )
    return tuple(catalog[name] for name in ordered)


def selected_modules(repo: Path, host: str) -> tuple[Module, ...]:
    return load_selection(repo, host, load_catalog(repo))


def validate_selection(repo: Path, host: str) -> tuple[Module, ...]:
    """Validate a host's selection manifest and the selected module trees."""
    return selected_modules(repo, host)


def _read_host_inputs(repo: Path, host: str) -> tuple[str, ...]:
    path = repo / "units/hosts" / host / "image/fragments/inputs.toml"
    if not path.is_file():
        return ()
    try:
        manifest = tomllib.loads(_read_text(path, path.relative_to(repo).as_posix()))
    except tomllib.TOMLDecodeError as exc:
        raise ModuleError(f"malformed host fragment inputs for {host}: {exc}") from exc
    if not isinstance(manifest, dict):
        raise ModuleError(f"malformed host fragment inputs for {host}")
    unknown = set(manifest) - ALLOWED_HOST_INPUT_KEYS
    if unknown:
        raise ModuleError(
            f"host {host} fragment inputs has unknown fields: {', '.join(sorted(unknown))}"
        )
    raw = manifest.get("paths", [])
    if not isinstance(raw, list) or any(not isinstance(item, str) for item in raw):
        raise ModuleError(f"host {host} fragment inputs paths must be a list of strings")
    return tuple(_validate_relative_pattern(item, f"host {host} fragment input") for item in raw)


def host_fragment_files(repo: Path, host: str) -> tuple[Path, ...]:
    if not HOST_NAME.fullmatch(host):
        raise ModuleError(f"invalid host name: {host}")
    directory = repo / "units/hosts" / host / "image/fragments"
    if not directory.is_dir():
        raise ModuleError(f"host {host} has no image fragments directory")
    files = tuple(
        sorted(path for path in directory.rglob("*") if path.is_file() or path.is_symlink())
    )
    renderable = tuple(
        path
        for path in files
        if path.name.endswith(".Containerfile") or path.name == "Containerfile"
    )
    if not renderable:
        raise ModuleError(f"host {host} has no Containerfile fragment files")
    return files


def _fragment_map(module: Module, repo: Path) -> dict[str, Path]:
    mapping: dict[str, Path] = {}
    for relative in module.fragments:
        path = repo / relative
        module_relative = path.relative_to(module.path).as_posix()
        for key in (relative, module_relative, Path(relative).name, Path(relative).stem):
            existing = mapping.get(key)
            if existing is not None and existing != path:
                raise ModuleError(f"module {module.name} has ambiguous fragment name {key!r}")
            mapping[key] = path
    return mapping


def _expand_includes(
    text: str,
    *,
    repo: Path,
    host: str,
    catalog: dict[str, Module],
    selected: set[str],
    stack: tuple[str, ...] = (),
) -> str:
    def replace(match: re.Match[str]) -> str:
        spec = match.group(1)
        parsed = INCLUDE_SPEC.fullmatch(spec)
        if parsed is None:
            raise ModuleError(f"malformed include directive: {match.group(0)}")
        module_name, fragment_name = parsed.group(1), parsed.group(2)
        if module_name not in catalog:
            raise ModuleError(f"unknown module in include: {module_name}")
        if module_name not in selected:
            raise ModuleError(f"module {module_name} is not selected for {host}")
        fragments = _fragment_map(catalog[module_name], repo)
        fragment = fragments.get(fragment_name)
        if fragment is None:
            raise ModuleError(f"unknown fragment {fragment_name!r} in module {module_name}")
        key = _relative(repo, fragment)
        if key in stack:
            raise ModuleError(f"include cycle: {' -> '.join((*stack, key))}")
        content = _read_text(fragment, key)
        return _expand_includes(
            content,
            repo=repo,
            host=host,
            catalog=catalog,
            selected=selected,
            stack=(*stack, key),
        )

    expanded = INCLUDE.sub(replace, text)
    if "{{include:" in expanded:
        raise ModuleError("malformed include directive: unclosed include")
    return expanded


def load_template(repo: Path) -> str:
    path = repo / TEMPLATE_FILE
    if not path.is_file():
        raise ModuleError(f"shared Containerfile template is missing: {TEMPLATE_FILE}")
    text = _read_text(path, TEMPLATE_FILE)
    if "{{HOST_FRAGMENT}}" not in text:
        raise ModuleError(f"{TEMPLATE_FILE} is missing the {{{{HOST_FRAGMENT}}}} slot")
    return text


def render_host_text(repo: Path, host: str) -> str:
    catalog = load_catalog(repo)
    selection = load_selection(repo, host, catalog)
    template = load_template(repo)
    fragments = host_fragment_files(repo, host)
    renderable = [
        path
        for path in fragments
        if path.name.endswith(".Containerfile") or path.name == "Containerfile"
    ]
    chunks: list[str] = []
    for path in renderable:
        content = _read_text(path, path.relative_to(repo).as_posix())
        chunks.append(content.rstrip("\n"))
    host_fragment = "\n\n".join(chunks)
    combined = template.replace("{{HOST_FRAGMENT}}", host_fragment)
    selected_names = {module.name for module in selection}
    combined = _expand_includes(
        combined,
        repo=repo,
        host=host,
        catalog=catalog,
        selected=selected_names,
    )
    combined = combined.replace("{{HOST}}", host)
    combined = combined.replace("{{MODULES}}", ", ".join(module.name for module in selection))
    return combined.rstrip("\n") + "\n"


def _copy_entry(repo: Path, relative: str, destination: Path) -> None:
    source = repo / relative
    if not source.exists() and not source.is_symlink():
        raise ModuleError(f"missing build-context source: {relative}")
    target = destination / relative
    if target.exists() or target.is_symlink():
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    if source.is_symlink():
        target.symlink_to(os.readlink(source))
        return
    if source.is_dir():
        target.mkdir(parents=True, exist_ok=True)
        for child in sorted(source.rglob("*")):
            if not (child.is_file() or child.is_symlink() or child.is_dir()):
                continue
            child_relative = child.relative_to(repo).as_posix()
            _copy_entry(repo, child_relative, destination)
        return
    try:
        os.link(source, target)
    except OSError:
        shutil.copy2(source, target)


def containerfile_copy_sources(text: str) -> list[str]:
    sources: list[str] = []
    lines = text.splitlines()
    index = 0
    while index < len(lines):
        line = lines[index]
        index += 1
        while re.search(r"\\\s*$", line):
            line = re.sub(r"\\\s*$", "", line)
            if index >= len(lines):
                break
            line += " " + lines[index]
            index += 1
        if not re.match(r"^(COPY|ADD) ", line):
            continue
        tokens = line.split()[1:-1]
        if any(token.startswith("--from") for token in tokens):
            continue
        for token in tokens:
            if token.startswith("--") or token.startswith("/") or token.startswith("$"):
                continue
            sources.append(token)
    return sources


GENERATED_PREFIX = ".rendered/"
GENERATED_UNITS = f"{GENERATED_PREFIX}systemd/"
GENERATED_POLICY = f"{GENERATED_PREFIX}containers/policy.json"
GENERATED_SYSEXT = f"{GENERATED_PREFIX}sysext/layers.toml"
POLICY_ROLE = {"server": "server", "edge": "server", "laptop": "laptop", "tang": "tang"}


def _render_units(repo: Path, host: str, destination: Path) -> None:
    renderer = repo / "units/platform/src/homelab/platform/render_units.py"
    facts = repo / f"units/platform/state/hosts.d/{host}.env"
    templates = repo / "units/platform/state/systemd/units"
    missing = [str(path.relative_to(repo)) for path in (renderer, facts) if not path.is_file()]
    if not templates.is_dir():
        missing.append(str(templates.relative_to(repo)))
    if missing:
        raise ModuleError(f"host {host} unit render inputs are missing: {', '.join(missing)}")
    out = destination / GENERATED_UNITS.rstrip("/")
    out.mkdir(parents=True, exist_ok=True)
    completed = subprocess.run(
        [
            sys.executable,
            str(renderer),
            "--facts",
            str(facts),
            "--templates",
            str(templates),
            "--out",
            str(out),
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        detail = (completed.stdout + completed.stderr).strip()
        raise ModuleError(f"host {host} unit rendering failed: {detail}")


def _render_policy(repo: Path, host: str, destination: Path) -> None:
    renderer = repo / "units/platform/state/containers/render-policy.sh"
    if not renderer.is_file():
        raise ModuleError(f"policy renderer is missing: {renderer.relative_to(repo)}")
    completed = subprocess.run(
        ["bash", str(renderer), POLICY_ROLE[host]],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        detail = (completed.stdout + completed.stderr).strip()
        raise ModuleError(f"host {host} policy rendering failed: {detail}")
    try:
        policy = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise ModuleError(f"host {host} policy rendering produced invalid JSON: {exc}") from exc
    default = policy.get("default") if isinstance(policy, dict) else None
    docker = (
        policy.get("transports", {}).get("docker")
        if isinstance(policy, dict) and isinstance(policy.get("transports"), dict)
        else None
    )
    if (
        not isinstance(default, list)
        or not default
        or not isinstance(default[0], dict)
        or default[0].get("type") != "reject"
        or not isinstance(docker, dict)
        or "" in docker
    ):
        raise ModuleError(f"host {host} policy rendering failed its reject-by-default assertion")
    target = destination / GENERATED_POLICY
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(completed.stdout, encoding="utf-8")


def _render_sysext_layers(repo: Path, host: str, destination: Path) -> None:
    renderer = repo / "units/platform/state/sysext/layer.py"
    if not renderer.is_file():
        raise ModuleError(f"sysext layer renderer is missing: {renderer.relative_to(repo)}")
    target = destination / GENERATED_SYSEXT
    target.parent.mkdir(parents=True, exist_ok=True)
    completed = subprocess.run(
        [
            sys.executable,
            str(renderer),
            "config",
            "--repo",
            str(repo),
            "--host",
            host,
            "--out",
            str(target),
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        detail = (completed.stdout + completed.stderr).strip()
        raise ModuleError(f"host {host} sysext layer rendering failed: {detail}")
    if not target.is_file():
        raise ModuleError(f"host {host} sysext layer rendering produced no configuration")


def stage_build_context(repo: Path, host: str, rendered: str, destination: Path) -> Path:
    destination.mkdir(parents=True, exist_ok=True)
    if host not in POLICY_ROLE:
        raise ModuleError(f"invalid host name: {host}")
    catalog = load_catalog(repo)
    selection = load_selection(repo, host, catalog)
    copy_sources = containerfile_copy_sources(rendered)
    if any(source.rstrip("/") == GENERATED_UNITS.rstrip("/") for source in copy_sources):
        _render_units(repo, host, destination)
    if GENERATED_POLICY in copy_sources:
        _render_policy(repo, host, destination)
    if GENERATED_SYSEXT in copy_sources:
        _render_sysext_layers(repo, host, destination)
    _copy_entry(repo, TEMPLATE_FILE, destination)
    _copy_entry(repo, host_selection_path(host), destination)
    for module in selection:
        _copy_entry(repo, _relative(repo, module.path), destination)
    for path in host_fragment_files(repo, host):
        _copy_entry(repo, path.relative_to(repo).as_posix(), destination)
    for token in copy_sources:
        if token.startswith(GENERATED_PREFIX):
            if not (destination / token.rstrip("/")).exists():
                raise ModuleError(f"generated build-context source is missing: {token}")
            continue
        if any(char in token for char in "*?["):
            matches = sorted(glob.glob(str(repo / token), recursive=True))
            if not matches:
                raise ModuleError(f"COPY source matches nothing: {token}")
            for match in matches:
                path = Path(match)
                relative = path.relative_to(repo).as_posix()
                _copy_entry(repo, relative, destination)
            continue
        _copy_entry(repo, token.rstrip("/"), destination)
    for optional in (".containerignore", ".dockerignore"):
        if (repo / optional).exists():
            _copy_entry(repo, optional, destination)
    (destination / "Containerfile").write_text(rendered, encoding="utf-8")
    return destination / "Containerfile"


def _expand_pattern(repo: Path, pattern: str) -> list[str]:
    if any(char in pattern for char in "*?["):
        matches = sorted(glob.glob(str(repo / pattern), recursive=True, include_hidden=True))
        files: list[str] = []
        for match in matches:
            path = Path(match)
            if path.is_dir() and not path.is_symlink():
                continue
            files.append(path.relative_to(repo).as_posix())
        return files
    path = repo / pattern
    if path.exists() or path.is_symlink():
        if path.is_dir() and not path.is_symlink():
            return []
        return [path.relative_to(repo).as_posix()]
    return []


def _dedupe_patterns(patterns: list[str]) -> tuple[str, ...]:
    unique: list[str] = []
    seen: set[str] = set()
    for pattern in patterns:
        if not pattern or pattern in seen:
            continue
        seen.add(pattern)
        unique.append(pattern)
    return tuple(unique)


def declared_boot_patterns(repo: Path, host: str) -> tuple[str, ...]:
    """Boot input patterns derived from module contracts and host declarations."""
    catalog = load_catalog(repo)
    selection = load_selection(repo, host, catalog)
    patterns: list[str] = [
        host_selection_path(host),
        TEMPLATE_FILE,
        boot_allowlist_path(host),
        f"units/hosts/{host}/image/fragments/**",
    ]
    host_env = f"units/platform/state/hosts.d/{host}.env"
    if (repo / host_env).is_file():
        patterns.append(host_env)
    for module in selection:
        patterns.append(f"{_relative(repo, module.path)}/**")
        patterns.extend(module.inputs)
    patterns.extend(_read_host_inputs(repo, host))
    for pins in HOST_PINS_FILES.get(host, ()):
        if (repo / pins).is_file():
            patterns.append(pins)
    host_pins = f"units/hosts/{host}/state/pins.env"
    if (repo / host_pins).is_file():
        patterns.append(host_pins)
    patterns.extend(pattern for pattern in FIXED_BOOT_PATTERNS if _expand_pattern(repo, pattern))
    return _dedupe_patterns(patterns)


def load_boot_allowlist(repo: Path, host: str) -> BootAllowlist | None:
    """Read a host's declared boot-contract allowlist, or None if absent."""
    if not HOST_NAME.fullmatch(host):
        raise ModuleError(f"invalid host name: {host}")
    path = repo / boot_allowlist_path(host)
    if not path.is_file():
        return None
    label = boot_allowlist_path(host)
    try:
        manifest = tomllib.loads(_read_text(path, label))
    except tomllib.TOMLDecodeError as exc:
        raise ModuleError(f"malformed {label}: {exc}") from exc
    if not isinstance(manifest, dict):
        raise ModuleError(f"malformed {label}")
    unknown = set(manifest) - ALLOWED_ALLOWLIST_KEYS
    if unknown:
        raise ModuleError(f"{label} has unknown fields: {', '.join(sorted(unknown))}")
    if manifest.get("schema", 1) != 1:
        raise ModuleError(f"{label} has unsupported schema: {manifest.get('schema')!r}")
    declared_host = manifest.get("host", host)
    if declared_host != host:
        raise ModuleError(f"{label} declares host {declared_host!r}, not {host!r}")

    def string_list(key: str) -> tuple[str, ...]:
        raw = manifest.get(key, [])
        if not isinstance(raw, list) or any(not isinstance(item, str) for item in raw):
            raise ModuleError(f"{label} {key} must be a list of strings")
        if len(set(raw)) != len(raw):
            raise ModuleError(f"{label} {key} lists duplicates")
        return tuple(raw)

    modules = string_list("modules")
    for name in modules:
        if not MODULE_NAME.fullmatch(name):
            raise ModuleError(f"{label} modules holds invalid module name: {name!r}")
    sources = tuple(
        _validate_relative_pattern(item, f"{label} source") for item in string_list("sources")
    )
    destinations = string_list("destinations")
    for dest in destinations:
        if not dest.startswith("/") or ".." in Path(dest).parts:
            raise ModuleError(f"{label} destination must be absolute: {dest!r}")
    raw_legacy = manifest.get("legacy", [])
    if not isinstance(raw_legacy, list):
        raise ModuleError(f"{label} legacy must be a list of tables")
    legacy: list[LegacyException] = []
    for entry in raw_legacy:
        if not isinstance(entry, dict):
            raise ModuleError(f"{label} legacy entry must be a table")
        unknown_entry = set(entry) - ALLOWED_LEGACY_KEYS
        if unknown_entry:
            raise ModuleError(
                f"{label} legacy entry has unknown fields: {', '.join(sorted(unknown_entry))}"
            )
        legacy_path = entry.get("path")
        reason = entry.get("reason")
        kind = entry.get("kind", "")
        if not isinstance(legacy_path, str) or not legacy_path:
            raise ModuleError(f"{label} legacy entry needs a path")
        if not isinstance(reason, str) or not reason.strip():
            raise ModuleError(f"{label} legacy entry {legacy_path!r} needs a reason")
        if not isinstance(kind, str):
            raise ModuleError(f"{label} legacy entry {legacy_path!r} kind must be a string")
        legacy.append(LegacyException(legacy_path, reason.strip(), kind))
    return BootAllowlist(
        host=host,
        modules=modules,
        sources=sources,
        destinations=destinations,
        packages=string_list("packages"),
        enabled_units=string_list("enabled_units"),
        legacy=tuple(legacy),
    )


def boot_patterns(repo: Path, host: str) -> tuple[str, ...]:
    """The declared boot scope: the allowlist once present, else declarations."""
    derived = declared_boot_patterns(repo, host)
    try:
        allowlist = load_boot_allowlist(repo, host)
    except ModuleError:
        raise
    if allowlist is None:
        return derived
    return allowlist.sources


def expand_boot_pattern(repo: Path, pattern: str) -> list[str]:
    """Expand one boot-contract pattern to the repository files it names."""
    return _expand_pattern(repo, pattern)


def boot_input_files(repo: Path, host: str) -> list[str]:
    files: set[str] = set()
    for pattern in boot_patterns(repo, host):
        files.update(_expand_pattern(repo, pattern))
    return sorted(files, key=os.fsencode)


def _render_host_help() -> str:
    return """Render a host's Containerfile from the shared template, module selection and host fragments.

  homelab-tooling render-host <server|edge|laptop|tang> [--host <host>] [--out FILE]

The shared template lives at units/platform/state/modules/Containerfile.in, the
module catalog under units/platform/state/modules/<name>/ and the host's
selection and fragments under units/hosts/<host>/image/. Nothing rendered is
committed; build-image renders a fresh copy into a temporary build context."""


def _render_host_impl(args: list[str]) -> int:
    host = ""
    out_file = ""
    index = 0
    while index < len(args):
        arg = args[index]
        if arg in ("-h", "--help"):
            print(_render_host_help())
            return 0
        if arg in ("--host", "-o", "--out"):
            if index + 1 >= len(args) or not args[index + 1]:
                die("render-host", f"{arg} takes a value", 2)
            if arg == "--host":
                host = args[index + 1]
            else:
                out_file = args[index + 1]
            index += 2
            continue
        if arg.startswith("-"):
            die("render-host", f"unknown argument: {arg}", 2)
        if not host:
            host = arg
            index += 1
            continue
        die("render-host", f"unexpected argument: {arg}", 2)
    if not host:
        die("render-host", "a host is required (server, edge, laptop or tang)", 2)
    cwd = Path.cwd().resolve()
    repo = repo_root()
    for candidate in (cwd, *cwd.parents):
        if (candidate / "units/platform/state/modules").is_dir() and (
            candidate / "units/hosts"
        ).is_dir():
            repo = candidate
            break
    try:
        rendered = render_host_text(repo, host)
    except ModuleError as exc:
        die("render-host", str(exc), 2)
    if out_file:
        try:
            Path(out_file).write_text(rendered, encoding="utf-8")
        except OSError as exc:
            die("render-host", f"cannot write {out_file}: {exc}", 1)
        return 0
    sys.stdout.write(rendered)
    return 0


def render_host(args: list[str]) -> int:
    return run_command(_render_host_impl, args)


COMMANDS = {"render-host": render_host}
