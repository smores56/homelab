"""One derivation of Containerfile inputs, publish scopes, and payload rows.

The host image sets, their COPY sources, the publish plan's per-row inputs and
the push classifier all start here. Keeping the derivation in one place is what
keeps a boot path from being classified two different ways by two programs.
"""

from __future__ import annotations

import glob
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from homelab.tooling._core import glob_match

HOSTS = ("server", "edge", "laptop", "tang")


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


def copy_sources(containerfile: Path, *, allow_add: bool = False) -> list[str]:
    """Every repository source token a Containerfile COPY (or ADD) reads.

    A stage's paths (`--from=`) belong to another image's filesystem and an
    absolute destination is not a source, so only relative source tokens
    survive. Line continuations are joined before tokenizing.
    """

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
            if token.startswith("--"):
                continue
            if token.startswith("/"):
                continue
            sources.append(token)
    return sources


def expand_source(token: str, repo: Path) -> list[str]:
    """The repository paths a COPY token names, expanding shell globs."""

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


def _dedupe(patterns: list[str]) -> tuple[str, ...]:
    seen: set[str] = set()
    unique: list[str] = []
    for pattern in patterns:
        if not pattern or pattern in seen:
            continue
        seen.add(pattern)
        unique.append(pattern)
    return tuple(unique)


def derive_scope(
    repo: Path,
    host: str,
    image_workflow: str | None = None,
    sysext_workflow: str | None = None,
) -> PublishScope:
    if host not in HOSTS:
        raise DerivationError(f"unknown host: {host}")
    image_definition = f".github/workflows/publish-{host}-image.yml"
    sysext_caller = f".github/workflows/publish-{host}-sysext.yml"
    if not image_workflow:
        image_workflow = image_definition
    if not sysext_workflow:
        sysext_workflow = sysext_caller
    sysext_shared = ".github/workflows/publish-sysext.yml"
    containerfile = f"units/{host}/image/Containerfile"
    manifest = f"units/{host}/state/sysext/payload.tsv"

    if not _readable(_repo_path(repo, containerfile)):
        raise DerivationError(f"cannot read {containerfile}")
    if not _readable(_repo_path(repo, image_workflow)):
        raise DerivationError(f"cannot read {image_workflow}")

    manifest_readable = _readable(_repo_path(repo, manifest))
    payload_rows: list[tuple[str, str]] = []
    if manifest_readable:
        payload_rows = parse_payload_rows(_repo_path(repo, manifest))

    has_extension = manifest_readable
    if has_extension:
        for file in (sysext_workflow, sysext_shared):
            if not _readable(_repo_path(repo, file)):
                raise DerivationError(f"cannot read {file}")

    boot_patterns: list[str] = [containerfile]
    for token in copy_sources(_repo_path(repo, containerfile)):
        for expanded in expand_source(token, repo):
            directory = token.endswith("/")
            source = expanded[:-1] if expanded.endswith("/") else expanded
            if directory or (repo / source).is_dir():
                boot_patterns.append(f"{source}/**")
            else:
                boot_patterns.append(source)

    boot_patterns.extend(
        (
            ".containerignore",
            "units/platform/state/pins.env",
            # Every host build consumes the shared python-base runtime layer.
            "units/python-base/**",
            # The build and boot-hash programs, and the shared derivation they
            # read: a fix to any of them must republish the host image.
            "units/tooling/src/homelab/tooling/images.py",
            "units/tooling/src/homelab/tooling/publish.py",
            "units/tooling/src/homelab/tooling/_publish.py",
            "units/tooling/src/homelab/tooling/_core.py",
            "units/tooling/src/homelab/tooling/cli.py",
            "units/tooling/src/homelab/tooling/render_ignition.py",
            ".github/workflows/publish-bootc.yml",
            ".github/actions/sign-image/**",
            image_definition,
        )
    )
    if _readable(_repo_path(repo, f"units/{host}/state/pins.env")):
        boot_patterns.append(f"units/{host}/state/pins.env")

    runtime_patterns: list[str] = []
    if has_extension:
        runtime_patterns.extend(
            (
                f"units/{host}/state/sysext/**",
                "infra/lib/sysext/*.sh",
                f"units/platform/state/hosts.d/{host}.env",
                sysext_shared,
                sysext_caller,
            )
        )
        runtime_patterns.extend(source for source, _dest in payload_rows)

    return PublishScope(
        host=host,
        repo=repo,
        image_workflow=image_workflow,
        sysext_workflow=sysext_workflow,
        has_extension=has_extension,
        boot_patterns=_dedupe(boot_patterns),
        runtime_patterns=tuple(runtime_patterns),
    )


def workflow_complaints(scope: PublishScope) -> list[str]:
    complaints: list[str] = []
    image_text = _repo_path(scope.repo, scope.image_workflow).read_text(encoding="utf-8")
    if "uses: ./.github/workflows/classify-push.yml" not in image_text:
        complaints.append(f"{scope.image_workflow} has no classifier")
    if "needs.classify.outputs.image == 'true'" not in image_text:
        complaints.append(f"{scope.image_workflow} does not gate its image job on the classifier")
    if scope.has_extension:
        sysext_text = _repo_path(scope.repo, scope.sysext_workflow).read_text(encoding="utf-8")
        if "uses: ./.github/workflows/classify-push.yml" not in sysext_text:
            complaints.append(f"{scope.sysext_workflow} has no classifier")
        if "needs.classify.outputs.sysext == 'true'" not in sysext_text:
            complaints.append(
                f"{scope.sysext_workflow} does not gate its sysext job on the classifier"
            )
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
            ":(exclude)units/user/**",
            ":(exclude)tests/**",
            ":(exclude,glob)**/tests/**",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return []
    return [line for line in proc.stdout.splitlines() if line]
