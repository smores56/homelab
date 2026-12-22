"""Hold the rendered boot plane to its references."""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

from homelab.tooling._checks import Checker, resolve_repo

SECRET_PATH = re.compile(r'/run/homelab/secrets/[^ "\n\r]+|/etc/homelab/[^ "\n\r]+')
EXEC_HELPER = re.compile(r"/usr/libexec/[^ \"']+")
EXCLUDED_INSTALL = re.compile(r":[ \t]*(?:test|!|\[|grep)")


def _containerfile_of(host: str) -> str:
    if host in ("server", "edge"):
        return f"units/hosts/{host}/image/Containerfile"
    raise ValueError(host)


def _containerfile_text(repo: Path, host: str) -> str:
    try:
        from homelab.tooling.modules import render_host_text

        return render_host_text(repo, host)
    except Exception:
        return _read_text(repo / _containerfile_of(host))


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
        try:
            lines = manifest.read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError:
            return False
        return any((line.split() or [None])[0] == name for line in lines)
    if host != "edge":
        return False
    runbook = repo / "units/hosts/edge/runbook.md"
    try:
        text = runbook.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return False
    return path in text


def _installed(repo: Path, containerfile: str, binary: str) -> bool:
    name = binary.rsplit("/", 1)[-1]
    if containerfile.startswith("units/hosts/"):
        host = containerfile.split("/")[2]
        text = _containerfile_text(repo, host)
    else:
        text = _read_text(repo / containerfile)
    if not text:
        return False
    lines = text.splitlines()
    for lineno, line in enumerate(lines, 1):
        if binary not in line:
            continue
        numbered = f"{lineno}:{line}"
        if EXCLUDED_INSTALL.search(numbered) is None:
            return True
    # Only the server's libexec loop derives the installed name from a source
    # script's basename; the edge and laptop name every destination explicitly.
    if containerfile != "units/hosts/server/image/Containerfile":
        return False
    if f"scripts/{name}.sh" in text:
        return True
    if '/usr/libexec/$command"' not in text:
        return False
    shims: list[str] = []
    for line in lines:
        match = re.match(r"^\s*for command in (.*); do", line)
        if match is not None:
            shims.extend(match.group(1).split())
    return name in shims


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""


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
    render = repo / "units/platform/src/homelab/platform/render_units.py"
    templates = repo / "units/platform/state/systemd/units"
    checker = Checker()

    for host in ("server", "edge"):
        facts = repo / "units/platform/state/hosts.d" / f"{host}.env"
        containerfile = _containerfile_of(host)
        facts_text = _read_text(facts) if facts.is_file() else ""
        if "PLANE=1" not in facts_text.split("\n"):
            checker.fail(
                f"{host} runs a plane",
                f"units/platform/state/hosts.d/{host}.env declares none",
            )
            continue

        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            try:
                rendered = subprocess.run(
                    [
                        sys.executable,
                        str(render),
                        "--facts",
                        str(facts),
                        "--templates",
                        str(templates),
                        "--out",
                        str(out),
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                )
            except OSError:
                rendered = None
            if rendered is None or rendered.returncode != 0:
                try:
                    relative = facts.relative_to(repo).as_posix()
                except ValueError:
                    relative = str(facts)
                checker.fail(f"{host}'s plane renders", f"the renderer refused {relative}")
                continue

            units = sorted(out.iterdir(), key=lambda item: item.name)

            for unit in units:
                unit_name = unit.name
                for line in _read_text(unit).split("\n"):
                    if not line.startswith("OnFailure="):
                        continue
                    target = line[len("OnFailure=") :]
                    shipped = _resolve_target(target, unit_name)
                    if (out / shipped).is_file():
                        checker.ok(f"{unit_name} fails into {shipped}")
                    else:
                        checker.fail(
                            f"{unit_name} fails into {shipped}",
                            f"OnFailure={target} resolves to a unit this image does not ship",
                        )

            update = out / "image-update.service"
            if update.is_file() and any(
                line.startswith("OnFailure=") for line in _read_text(update).split("\n")
            ):
                checker.ok(f"the daily switch on {host} pages on failure")
            else:
                checker.fail(
                    f"the daily switch on {host} pages on failure",
                    "image-update.service carries no OnFailure=",
                )

            for unit in units:
                unit_name = unit.name
                binaries: set[str] = set()
                for line in _read_text(unit).split("\n"):
                    if not line.startswith("ExecStart="):
                        continue
                    binaries.update(EXEC_HELPER.findall(line[len("ExecStart=") :]))
                for binary in sorted(binaries):
                    if _installed(repo, containerfile, binary):
                        checker.ok(f"{unit_name} runs the installed {binary}")
                    else:
                        checker.fail(
                            f"{unit_name} runs the installed {binary}",
                            f"{containerfile} installs no such helper",
                        )

            container_text = _containerfile_text(repo, host)
            for unit in sorted(out.glob("*.timer"), key=lambda item: item.name):
                if not unit.is_file():
                    continue
                name = unit.name
                pattern = re.compile(rf"^[ \t]+{re.escape(name)}(?:[ \t]|\\$)", re.MULTILINE)
                if pattern.search(container_text) is not None:
                    checker.ok(f"{name} is enabled")
                else:
                    checker.fail(f"{name} is enabled", f"{containerfile} never enables it")

            secret_paths: set[str] = set()
            for path in sorted(out.rglob("*")):
                if path.is_file():
                    secret_paths.update(SECRET_PATH.findall(_read_text(path)))
            for secret_path in sorted(secret_paths):
                if _secret_has_producer(repo, host, secret_path):
                    checker.ok(f"{host}: {secret_path} has a producer")
                else:
                    checker.fail(
                        f"{host}: {secret_path} has a producer",
                        "no manifest entry, path row or runbook step makes it",
                    )

    return checker.summary()


COMMANDS: dict[str, Callable[[list[str]], int]] = {"check-plane-graph": _command}
