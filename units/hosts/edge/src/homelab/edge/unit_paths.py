"""Hold the edge's unit-paths.tsv table and its systemd units to each other.

Every path a unit writes, reads or watches is one row of
units/hosts/edge/state/unit-paths.tsv, with what creates it. The table is the single
answer to "who makes this directory": a path a unit names with no row, a row no
unit names, and a creator that is not in the tree all fail before a boot does.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from pathlib import Path

PATH_KEYS = (
    "ReadWritePaths",
    "ReadOnlyPaths",
    "RuntimeDirectory",
    "StateDirectory",
    "CacheDirectory",
    "LogsDirectory",
    "ConfigurationDirectory",
    "LoadCredential",
    "EnvironmentFile",
    "WorkingDirectory",
    "DirectoryNotEmpty",
)
PATH_KEYS_RE = re.compile(r"^(" + "|".join(PATH_KEYS) + r")=(.*)$")
RELATIVE_ROOTS = {
    "RuntimeDirectory": "/run/",
    "CacheDirectory": "/var/cache/",
    "StateDirectory": "/var/lib/",
    "LogsDirectory": "/var/log/",
    "ConfigurationDirectory": "/etc/",
}
FILE_SUFFIXES = {
    ".service",
    ".path",
    ".timer",
    ".socket",
    ".mount",
    ".target",
    ".conf",
    ".container",
}
TMPFILES_CREATE_TYPES = re.compile(r"^[dDvqQpLcbC]$")


def _strip_trailing_slash(path: str) -> str:
    if len(path) > 1 and path.endswith("/"):
        return path[:-1]
    return path


def unit_paths(directories: Iterable[Path]) -> list[str]:
    """Every path named by the systemd units and drop-ins in directories."""
    found: set[str] = set()
    for directory in directories:
        if not directory.is_dir():
            continue
        for unit_file in sorted(directory.rglob("*")):
            if not unit_file.is_file() or unit_file.suffix not in FILE_SUFFIXES:
                continue
            try:
                lines = unit_file.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                continue
            for line in lines:
                if line.startswith("Volume=") and unit_file.suffix == ".container":
                    source = line.removeprefix("Volume=").split(":", 1)[0]
                    if source.startswith("/"):
                        found.add(_strip_trailing_slash(source))
                    continue
                match = PATH_KEYS_RE.match(line)
                if match is None:
                    continue
                key, value = match.group(1), match.group(2)
                for word in value.split():
                    if key == "LoadCredential" and ":" in word:
                        word = word.split(":", 1)[1]
                    if word.startswith("-"):
                        word = word[1:]
                    if not word.startswith("/"):
                        root = RELATIVE_ROOTS.get(key)
                        if root is None:
                            continue
                        word = root + word
                    found.add(_strip_trailing_slash(word))
    return sorted(found)


def tmpfiles_creates(rootfs: Path, path: str) -> bool:
    fragments: list[Path] = []
    for directory in (rootfs / "etc/tmpfiles.d", rootfs / "usr/lib/tmpfiles.d"):
        if directory.is_dir():
            fragments.extend(sorted(directory.glob("*.conf")))
    for fragment in fragments:
        try:
            lines = fragment.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for line in lines:
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            fields = stripped.split()
            if len(fields) >= 2 and TMPFILES_CREATE_TYPES.match(fields[0]) and fields[1] == path:
                return True
    return False


def bootstrap_dirs(bootstrap: Path) -> set[str]:
    """The directories edge-bootstrap creates, resolved through its variables."""
    try:
        lines = bootstrap.read_text(encoding="utf-8").splitlines()
    except OSError:
        return set()
    assign_re = re.compile(
        r'^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*env_default\("[A-Za-z0-9_]+",\s*"([^"]+)"\)'
    )
    creator_re = re.compile(r"^\s*(?:ensure_dir|Path)\(([A-Za-z_][A-Za-z0-9_]*)[,)]")
    mkdir_re = re.compile(r"^\s*Path\(([A-Za-z_][A-Za-z0-9_]*)\)\.mkdir\(")
    assigned: dict[str, str] = {}
    for line in lines:
        match = assign_re.match(line)
        if match is not None:
            assigned[match.group(1)] = match.group(2)
    created: set[str] = set()
    for line in lines:
        match = creator_re.match(line)
        if match is None:
            match = mkdir_re.match(line)
        if match is None:
            continue
        directory = assigned.get(match.group(1), "")
        if directory.startswith("/"):
            created.add(_strip_trailing_slash(directory))
    return created


def doc_anchor_exists(steps: Path, anchor: str) -> bool:
    try:
        lines = steps.read_text(encoding="utf-8").splitlines()
    except OSError:
        return False
    for line in lines:
        match = re.match(r"^#+\s+(.*)$", line)
        if match is None:
            continue
        slug = match.group(1).lower()
        slug = re.sub(r"[^a-z0-9 ]", "", slug)
        slug = slug.replace(" ", "-")
        if slug == anchor:
            return True
    return False


def unit_paths_check(
    repo: Path,
    plane_render: Path | None = None,
    emit: Callable[[str], None] = print,
) -> bool:
    rootfs = repo / "units/hosts/edge/state/rootfs"
    units = rootfs / "usr/lib/systemd/system"
    tsv = repo / "units/hosts/edge/state/unit-paths.tsv"
    bootstrap = repo / "units/tooling/src/homelab/tooling/edge_bootstrap.py"
    steps = repo / "units/hosts/edge/runbook.md"
    for required in (units, tsv, bootstrap, steps):
        if not required.exists():
            emit(f"FAIL {required.relative_to(repo)}: no such path")
            return False

    problems = 0
    claims: dict[str, tuple[str, str]] = {}

    def fail(path: str, why: str) -> None:
        nonlocal problems
        problems += 1
        emit(f"FAIL {path}: {why}")

    try:
        lines = tsv.read_text(encoding="utf-8").splitlines()
    except OSError:
        emit(f"FAIL {tsv.relative_to(repo)}: no such path")
        return False
    for lineno, raw in enumerate(lines, 1):
        line = raw.removesuffix("\r")
        if not line or line.startswith("#"):
            continue
        fields = line.split("\t")
        path = fields[0] if fields else ""
        if not path:
            continue
        if path in claims:
            fail(path, f"two rows, the second at line {lineno}")
            continue
        claim = fields[1] if len(fields) > 1 else ""
        reason = fields[2] if len(fields) > 2 else ""
        extra = "\t".join(fields[3:]) if len(fields) > 3 else ""
        claims[path] = (claim, reason)
        if extra:
            fail(path, f"line {lineno} has a fourth field: a reason holds no tabs")

    directories = [units]
    if plane_render is not None:
        directories.append(plane_render)
    for extra_dir in (
        repo / "units/hosts/edge/state/systemd",
        repo / "units/materia/state/components/gateway",
    ):
        if extra_dir.is_dir():
            directories.append(extra_dir)
    named = unit_paths(directories)
    created_dirs = bootstrap_dirs(bootstrap)

    for path in named:
        if path not in claims:
            fail(path, "no row in units/hosts/edge/state/unit-paths.tsv")
            continue
        claim, reason = claims[path]
        if not reason:
            fail(path, "the row has no reason")
            continue
        denied = _claim_denied(
            rootfs,
            steps,
            path,
            claim,
            reason,
            created_dirs,
        )
        if denied:
            fail(path, denied)
        else:
            emit(f"ok   {path} ({claim})")

    for path in sorted(claims):
        if path not in named:
            fail(path, "the row is unused: no unit names the path")

    return problems == 0


def _claim_denied(
    rootfs: Path,
    steps: Path,
    path: str,
    claim: str,
    reason: str,
    created_dirs: set[str],
) -> str:
    if claim == "image-dir":
        if (rootfs / path.lstrip("/")).is_dir():
            return ""
        return f"units/hosts/edge/state/rootfs{path} is not a directory"
    if claim == "tmpfiles":
        if tmpfiles_creates(rootfs, path):
            return ""
        return "no tmpfiles.d fragment creates it"
    if claim == "bootstrap":
        if path in created_dirs:
            return ""
        return "units/tooling/src/homelab/tooling/edge_bootstrap.py installs no directory there"
    if claim == "operator":
        match = re.search(r"runbook\.md#([a-z0-9-]+)", reason)
        if match is not None:
            if doc_anchor_exists(steps, match.group(1)):
                return ""
            return f"units/hosts/edge/runbook.md has no heading for #{match.group(1)}"
        return "an operator row names its step as units/hosts/edge/runbook.md#<anchor>"
    if claim == "system":
        return ""
    return f"created_by={claim} is not image-dir, tmpfiles, bootstrap, operator or system"
