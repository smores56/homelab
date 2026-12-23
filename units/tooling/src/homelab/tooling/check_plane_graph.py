"""Hold the committed static boot plane to its unit references."""

from __future__ import annotations

import re
import sys
from collections.abc import Callable
from pathlib import Path

from homelab.tooling._checks import Checker, resolve_repo

SECRET_PATH = re.compile(r'/run/homelab/secrets/[^ "\n\r]+|/etc/homelab/[^ "\n\r]+')
EXEC_HELPER = re.compile(r"/(?:usr/libexec|usr/bin)/[^ \"'\n\r]+")
UNIT_SUFFIXES = (".service", ".timer", ".socket", ".target", ".path", ".mount")


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""


def _containerfile(repo: Path, host: str) -> Path:
    return repo / f"units/hosts/{host}/image/Containerfile"


def _copy_sources(text: str) -> list[str]:
    sources: list[str] = []
    stage = ""
    lines = text.splitlines()
    index = 0
    while index < len(lines):
        line = lines[index].strip()
        index += 1
        if line.startswith("#"):
            continue
        while line.endswith("\\") and index < len(lines):
            line = line[:-1] + " " + lines[index].strip()
            index += 1
        if re.match(r"^FROM\s", line, re.IGNORECASE):
            stage = line
            continue
        if "AS validate" in stage:
            continue
        match = re.match(r"^(?:COPY|ADD)\s+(.*)$", line, re.IGNORECASE)
        if match is None:
            continue
        tokens = [token.strip('"') for token in match.group(1).split()]
        if any(token.startswith("--from") for token in tokens):
            continue
        values = [token for token in tokens if not token.startswith("--")]
        if len(values) < 2:
            continue
        for token in values[:-1]:
            if not token.startswith("/"):
                sources.append(token)
    return sources


def _units_for(repo: Path, host: str) -> list[Path]:
    containerfile = repo / f"units/hosts/{host}/image/Containerfile"
    copied: set[Path] = set()
    for source in _copy_sources(_read_text(containerfile)):
        clean = source.rstrip("/")
        path = repo / clean
        if path.is_dir():
            for child in path.rglob("*"):
                if child.is_file():
                    copied.add(child.resolve())
        elif path.is_file():
            copied.add(path.resolve())
    return sorted(
        (
            path
            for path in copied
            if path.name.endswith(UNIT_SUFFIXES)
            and ("systemd" in path.parts or path.suffix in UNIT_SUFFIXES)
        ),
        key=lambda item: item.as_posix(),
    )


def _resolve_target(target: str, unit: str) -> str:
    resolved = target.replace("%n", unit)
    stem = unit.rsplit(".", 1)[0] if "." in unit else unit
    resolved = resolved.replace("%N", stem)
    if "@" in resolved:
        return resolved.split("@", 1)[0] + "@.service"
    return resolved


def _secret_has_producer(repo: Path, host: str, path: str) -> bool:
    if path.startswith("/run/homelab/secrets/"):
        name = path.rsplit("/", 1)[-1]
        manifest = repo / "units/hosts/server/state/rootfs/usr/share/homelab/secrets.manifest"
        for line in _read_text(manifest).splitlines():
            fields = line.split()
            if fields and fields[0] == name:
                return True
        return False
    if path.startswith("/etc/homelab/"):
        runbook = repo / f"units/hosts/{host}/runbook.md"
        return path in _read_text(runbook)
    return False


def _command(args: list[str]) -> int:
    repo = Path.cwd().resolve()
    index = 0
    while index < len(args):
        argument = args[index]
        if argument == "--repo":
            if index + 1 >= len(args):
                print("--repo needs a directory", file=sys.stderr)
                return 2
            candidate = Path(args[index + 1])
            if not candidate.is_dir():
                print(f"{candidate}: no such directory", file=sys.stderr)
                return 2
            repo = candidate.resolve()
            index += 2
        else:
            index += 1
    if "--repo" not in args and not (repo / "units").is_dir():
        repo = resolve_repo()
    checker = Checker()
    for host in ("server", "edge", "laptop"):
        containerfile = _containerfile(repo, host)
        if not containerfile.is_file():
            checker.fail(f"{host} has a committed Containerfile", "missing")
            continue
        container_text = _read_text(containerfile)
        units = _units_for(repo, host)
        shipped_names = {unit.name for unit in units}
        unit_texts = {unit: _read_text(unit) for unit in units}
        for unit, text in unit_texts.items():
            for line in text.splitlines():
                if not line.startswith("OnFailure="):
                    continue
                target = line[len("OnFailure=") :].strip()
                shipped = _resolve_target(target, unit.name)
                if shipped in shipped_names:
                    checker.ok(f"{host}: {unit.name} fails into {shipped}")
                else:
                    checker.fail(
                        f"{host}: {unit.name} fails into {shipped}",
                        "OnFailure target is not shipped by this image",
                    )
            for line in text.splitlines():
                if not line.startswith("ExecStart="):
                    continue
                command = line[len("ExecStart=") :].lstrip("-@:+!")
                match = EXEC_HELPER.search(command)
                if match is None:
                    continue
                binary = match.group(0)
                if binary.startswith("/usr/libexec/"):
                    base = binary.rsplit("/", 1)[-1]
                    if base in container_text:
                        checker.ok(f"{host}: {unit.name} runs installed {binary}")
                    else:
                        checker.fail(
                            f"{host}: {unit.name} runs installed {binary}",
                            f"{containerfile.relative_to(repo)} installs no such helper",
                        )
        state_systemd = (
            (repo / "units/platform/state/systemd").resolve(),
            (repo / f"units/hosts/{host}/state/systemd").resolve(),
        )
        for unit, _text in unit_texts.items():
            if not unit.name.endswith(".timer"):
                continue
            if not any(unit.resolve().is_relative_to(root) for root in state_systemd):
                continue
            if re.search(rf"(?<![A-Za-z0-9_.-]){re.escape(unit.name)}", container_text):
                checker.ok(f"{host}: {unit.name} is enabled")
            else:
                checker.fail(
                    f"{host}: {unit.name} is enabled",
                    f"{containerfile.relative_to(repo)} never enables it",
                )
        secret_paths: set[str] = set()
        for text in unit_texts.values():
            secret_paths.update(SECRET_PATH.findall(text))
        for secret_path in sorted(secret_paths):
            if _secret_has_producer(repo, host, secret_path):
                checker.ok(f"{host}: {secret_path} has a producer")
            else:
                checker.fail(
                    f"{host}: {secret_path} has a producer",
                    "no manifest entry or runbook step makes it",
                )
    return checker.summary()


COMMANDS: dict[str, Callable[[list[str]], int]] = {"check-plane-graph": _command}
