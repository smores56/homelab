"""One derivation of static boot inputs, sysext layers, and publish scopes.

Everything here reads committed files: the host Containerfile, the shared and
host pins, static systemd/rootfs trees and the named laptop sysext manifests.
No renderer, module selection or host facts directory participates.
"""

from __future__ import annotations

import glob
import os
import re
import shlex
import subprocess
import tomllib
from dataclasses import dataclass
from pathlib import Path

from homelab.tooling import _catalog
from homelab.tooling._core import glob_match, load_shell_env

HOSTS = ("server", "edge", "laptop")
SYSEXT_HOST = "laptop"
WORKFLOWS = (".github/workflows/publish.yml", ".github/workflows/publish-bootc.yml")


class DerivationError(Exception):
    """A tree or workflow input could not be derived."""


@dataclass(frozen=True)
class PublishScope:
    host: str
    repo: Path
    image_workflow: str
    sysext_workflow: str
    has_extension: bool
    boot_patterns: tuple[str, ...]
    runtime_patterns: tuple[str, ...]

    def _claims(self, patterns: tuple[str, ...], path: str) -> bool:
        hit = False
        for pattern in patterns:
            if pattern.startswith("!"):
                if glob_match(path, pattern[1:]):
                    hit = False
            elif glob_match(path, pattern):
                hit = True
        return hit

    def scope_of(self, path: str) -> str:
        in_boot = self._claims(self.boot_patterns, path)
        in_runtime = self._claims(self.runtime_patterns, path)
        if in_boot and in_runtime:
            return "both"
        if in_boot:
            return "boot"
        if in_runtime:
            return "runtime"
        return "neither"


def containerfile_path(host: str) -> str:
    return f"units/hosts/{host}/image/Containerfile"


def host_pins_files(host: str) -> tuple[str, ...]:
    if host == "laptop":
        return ("units/platform/state/pins.env", "units/hosts/laptop/state/pins.env")
    return ("units/platform/state/pins.env",)


def host_base_var(host: str) -> str:
    if host == "server":
        return "UCORE_IMAGE"
    if host == "edge":
        return "EDGE_IMAGE"
    if host == "laptop":
        return "BASE_IMAGE"
    raise DerivationError(f"unknown host: {host}")


def host_pins(repo: Path, host: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for relative in host_pins_files(host):
        try:
            values = load_shell_env(repo / relative, values)
        except (OSError, ValueError) as exc:
            raise DerivationError(f"cannot read {relative}: {exc}") from exc
    return values


def host_base_image(repo: Path, host: str) -> str:
    pins = host_pins(repo, host)
    value = pins.get(host_base_var(host), "")
    if not value:
        raise DerivationError(f"{host} pins do not declare {host_base_var(host)}")
    return value


def host_image_repo(host: str) -> str:
    return f"{_catalog.APP_REPO}/{host}"


def _readable(path: Path) -> bool:
    try:
        return path.is_file() and os.access(path, os.R_OK)
    except OSError:
        return False


def _repo_path(repo: Path, raw: str) -> Path:
    path = Path(raw)
    if path.is_absolute():
        return path
    return repo / path


def _containerfile_instructions(text: str) -> list[tuple[str, str]]:
    instructions: list[tuple[str, str]] = []
    stage = ""
    buffer = ""
    for raw in text.splitlines():
        line = raw.rstrip()
        if not buffer and line.lstrip().startswith("#"):
            continue
        if line.endswith("\\"):
            buffer += line[:-1] + " "
            continue
        line = (buffer + line).strip()
        buffer = ""
        if not line:
            continue
        if re.match(r"^FROM(?:\s|$)", line, re.IGNORECASE):
            stage = line
            instructions.append((stage, line))
            continue
        instructions.append((stage, line))
    if buffer.strip():
        instructions.append((stage, buffer.strip()))
    return instructions


def _final_stage_copy_sources(text: str) -> list[str]:
    instructions = _containerfile_instructions(text)
    final_image_stage = ""
    for stage, _instruction in instructions:
        if re.match(r"^FROM\s+.*\s+AS\s+image\s*$", stage, re.IGNORECASE):
            final_image_stage = stage
            break
    sources: list[str] = []
    for stage, instruction in instructions:
        if not stage or (
            final_image_stage and stage != final_image_stage and "AS image" not in stage
        ):
            # Multi-stage build inputs (uv, python-runtime, sudo-build) are
            # copied into the image; later stages' COPY --from flags skip their
            # internal source paths. Still include stage COPY sources below.
            pass
        match = re.match(r"^(COPY|ADD)\s+(.*)$", instruction, re.IGNORECASE)
        if match is None:
            continue
        if re.search(r"AS\s+validate\b", stage):
            continue
        try:
            tokens = shlex.split(match.group(2))
        except ValueError:
            tokens = match.group(2).split()
        if any(token.startswith("--from") for token in tokens):
            continue
        values = [token for token in tokens if not token.startswith("--")]
        if len(values) < 2:
            continue
        for token in values[:-1]:
            if token.startswith("/") or "$" in token:
                continue
            sources.append(token)
    return sources


def copy_sources(containerfile: Path, *, allow_add: bool = False) -> list[str]:
    """Every repository source token a Containerfile COPY (or ADD) reads."""

    try:
        lines = containerfile.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise DerivationError(f"cannot read {containerfile}: {exc}") from exc
    directive = r"^(COPY|ADD) " if allow_add else r"^COPY "
    sources: list[str] = []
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
        if not re.match(directive, line):
            continue
        tokens = line.split()
        for token in tokens[1:-1]:
            if token.startswith("--") or token.startswith("/"):
                continue
            sources.append(token)
    return sources


def expand_source(token: str, repo: Path) -> list[str]:
    if any(char in token for char in "*?["):
        matches = sorted(glob.glob(str(repo / token)))
        if matches:
            expanded: list[str] = []
            for match in matches:
                try:
                    expanded.append(Path(match).relative_to(repo).as_posix())
                except ValueError:
                    expanded.append(match)
            return expanded
        return [token]
    return [token]


def parse_payload_rows(manifest: Path) -> list[tuple[str, str]]:
    """Validate a two-column payload TSV and resolve trailing-slash destinations."""

    try:
        text = manifest.read_text(encoding="utf-8")
    except OSError as exc:
        raise DerivationError(f"malformed payload manifest: {manifest}") from exc
    rows: list[tuple[str, str]] = []
    for raw_line in text.split("\n"):
        line = raw_line.removesuffix("\r")
        if line.startswith("\t"):
            raise DerivationError(f"malformed payload manifest: {manifest}")
        if re.fullmatch(r"\s*", line) or re.match(r"^\s*#", line):
            continue
        fields = line.count("\t") + 1
        if fields != 2:
            raise DerivationError(f"malformed payload manifest: {manifest}")
        source, dest = line.split("\t", 1)
        if not source or not dest:
            raise DerivationError(f"malformed payload manifest: {manifest}")
        if dest.endswith("/"):
            dest += source.rsplit("/", 1)[-1]
        rows.append((source, dest))
    return rows


def _layer_manifest_paths(repo: Path, host: str) -> list[Path]:
    root = repo / f"units/hosts/{host}/state/sysext/layers"
    if not root.is_dir():
        return []
    return sorted(path for path in root.glob("*/manifest.toml") if path.is_file())


def boot_input_files(repo: Path, host: str) -> list[str]:
    """Repository files whose bytes determine a host image's output."""
    if host not in HOSTS:
        raise DerivationError(f"unknown host: {host}")
    containerfile = repo / containerfile_path(host)
    if not containerfile.is_file():
        raise DerivationError(f"missing committed Containerfile: {containerfile_path(host)}")
    files: set[str] = {containerfile_path(host)}
    for relative in host_pins_files(host):
        if (repo / relative).is_file():
            files.add(relative)
    for token in _final_stage_copy_sources(containerfile.read_text(encoding="utf-8")):
        clean = token.rstrip("/")
        candidates = [repo / clean]
        if any(char in clean for char in "*?["):
            candidates = [Path(match) for match in sorted(glob.glob(str(repo / clean)))]
        for candidate in candidates:
            if not candidate.exists() and not candidate.is_symlink():
                continue
            if candidate.is_dir():
                for child in candidate.rglob("*"):
                    if not (child.is_file() or child.is_symlink()):
                        continue
                    if (
                        any(
                            part in {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}
                            for part in child.parts
                        )
                        or child.suffix == ".pyc"
                    ):
                        continue
                    try:
                        files.add(child.relative_to(repo).as_posix())
                    except ValueError:
                        continue
            else:
                try:
                    files.add(candidate.relative_to(repo).as_posix())
                except ValueError:
                    continue
    for workflow in WORKFLOWS:
        if (repo / workflow).is_file():
            files.add(workflow)
    if not files:
        raise DerivationError(f"no boot input files for {host}")
    return sorted(files, key=lambda item: os.fsencode(item))


def boot_patterns(repo: Path, host: str) -> list[str]:
    containerfile = repo / containerfile_path(host)
    if not containerfile.is_file():
        raise DerivationError(f"missing committed Containerfile: {containerfile_path(host)}")
    patterns: list[str] = [containerfile_path(host), *host_pins_files(host), *WORKFLOWS]
    for token in _final_stage_copy_sources(containerfile.read_text(encoding="utf-8")):
        clean = token.rstrip("/")
        if token.endswith("/") or (repo / clean).is_dir():
            patterns.append(f"{clean}/**")
        else:
            patterns.append(clean)
    return list(dict.fromkeys(patterns))


def _runtime_patterns(repo: Path, host: str) -> tuple[list[str], list[str]]:
    manifests = _layer_manifest_paths(repo, host)
    if not manifests:
        return [], []
    patterns = [
        f"units/hosts/{host}/state/sysext/**",
        "units/platform/state/sysext/**",
        ".github/workflows/publish-sysext.yml",
        ".github/workflows/publish.yml",
    ]
    patterns.append(f"units/hosts/{host}/state/sysext/layers.toml")
    for manifest in manifests:
        try:
            data = tomllib.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError) as exc:
            raise DerivationError(f"cannot read layer manifest {manifest}: {exc}") from exc
        if not isinstance(data, dict):
            raise DerivationError(f"malformed layer manifest: {manifest}")
        source_raw = data.get("source_dir", ".")
        payload_raw = data.get("payload", "payload.tsv")
        if not isinstance(source_raw, str) or not isinstance(payload_raw, str):
            raise DerivationError(f"malformed layer manifest: {manifest}")
        source_dir = (manifest.parent / source_raw).resolve()
        payload_path = (source_dir / payload_raw).resolve()
        try:
            payload_path.relative_to(repo.resolve())
        except ValueError as exc:
            raise DerivationError(f"layer payload escapes the repository: {payload_path}") from exc
        try:
            layer_dir = manifest.parent.relative_to(repo).as_posix()
            patterns.append(f"{layer_dir}/**")
        except ValueError:
            pass
        if payload_path.is_file():
            for source, _dest in parse_payload_rows(payload_path):
                patterns.append(source)
    return list(dict.fromkeys(patterns)), [manifest.parent.name for manifest in manifests]


def derive_scope(
    repo: Path,
    host: str,
    image_workflow: str | None = None,
    sysext_workflow: str | None = None,
) -> PublishScope:
    if host not in HOSTS:
        raise DerivationError(f"unknown host: {host}")
    umbrella = ".github/workflows/publish.yml"
    if not image_workflow:
        image_workflow = umbrella
    if not sysext_workflow:
        sysext_workflow = umbrella
    if not _readable(_repo_path(repo, image_workflow)):
        raise DerivationError(f"cannot read {image_workflow}")
    boot = boot_patterns(repo, host)
    runtime, layers = _runtime_patterns(repo, host)
    has_extension = bool(layers)
    if has_extension and not _readable(_repo_path(repo, sysext_workflow)):
        raise DerivationError(f"cannot read {sysext_workflow}")
    return PublishScope(
        host=host,
        repo=repo,
        image_workflow=image_workflow,
        sysext_workflow=sysext_workflow,
        has_extension=has_extension,
        boot_patterns=tuple(boot),
        runtime_patterns=tuple(runtime),
    )


def workflow_complaints(scope: PublishScope) -> list[str]:
    complaints: list[str] = []
    image_text = _repo_path(scope.repo, scope.image_workflow).read_text(encoding="utf-8")
    if "plan-publish" not in image_text:
        complaints.append(f"{scope.image_workflow} has no publish plan")
    if "uses: ./.github/workflows/publish-bootc.yml" not in image_text:
        complaints.append(f"{scope.image_workflow} does not call the shared bootc definition")
    if "uses: ./.github/workflows/publish-image.yml" not in image_text:
        complaints.append(f"{scope.image_workflow} does not call the shared image definition")
    if scope.has_extension:
        sysext_text = _repo_path(scope.repo, scope.sysext_workflow).read_text(encoding="utf-8")
        if "uses: ./.github/workflows/publish-sysext.yml" not in sysext_text:
            complaints.append(f"{scope.sysext_workflow} does not call the shared sysext definition")
    return complaints


def machine_tracked(repo: Path) -> list[str]:
    proc = subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "ls-files",
            "--",
            ".",
            ":(exclude)units/dotfiles/**",
            ":(exclude)units/hosts/*/state/dotfiles/**",
            ":(exclude,glob)**/tests/**",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return []
    return [line for line in proc.stdout.splitlines() if line]
