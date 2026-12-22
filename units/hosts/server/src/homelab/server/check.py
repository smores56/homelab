"""Static checks for the server image, its Ignition template and its units.

The shell driver used to live beside the host tree. This module is the Python
replacement: every assertion is a small predicate over the working tree, so the
checks run on a CI runner's system python3 with no registry, cosign key or
operator secret. It prints one ``ok   <name>`` / ``FAIL <name>`` row per check
and returns 0 only when every row passed.

    python3 -m homelab.server.check [--root DIR]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
VAR_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}|\$([A-Za-z_][A-Za-z0-9_]*)")


class CheckError(RuntimeError):
    """A required input could not be read or a helper invocation failed."""


@dataclass
class Report:
    checks: int = 0
    failures: int = 0

    def ok(self, name: str) -> None:
        self.checks += 1
        print(f"ok   {name}")

    def fail(self, name: str, detail: str = "") -> None:
        self.checks += 1
        self.failures += 1
        print(f"FAIL {name}")
        if detail:
            print(f"     {detail}", file=sys.stderr)

    def check(self, name: str, condition: Callable[[], Any] | Any, detail: str = "") -> bool:
        try:
            passed = condition() if callable(condition) else bool(condition)
        except Exception as error:  # noqa: BLE001 - a broken predicate is a failed check
            self.fail(name, detail or str(error))
            return False
        if passed:
            self.ok(name)
            return True
        self.fail(name, detail)
        return False

    def probe(self, name: str, condition: Callable[[], Any] | list[str], **kwargs: Any) -> bool:
        if callable(condition):
            return self.check(name, condition)
        try:
            completed = subprocess.run(
                condition,
                check=False,
                capture_output=True,
                text=True,
                **kwargs,
            )
        except OSError as error:
            self.fail(name, str(error))
            return False
        if completed.returncode == 0:
            self.ok(name)
            return True
        output = (completed.stdout + completed.stderr).strip()
        self.fail(name, output)
        return False


def _expand(value: str, env: dict[str, str]) -> str:
    def replace(match: re.Match[str]) -> str:
        key = match.group(1) or match.group(2)
        return env.get(key, "")

    for _ in range(8):
        updated = VAR_RE.sub(replace, value)
        if updated == value:
            break
        value = updated
    return value


def load_shell_env(path: Path, base: dict[str, str] | None = None) -> dict[str, str]:
    """Read a strict KEY=VALUE shell facts file, expanding ${VAR} references."""

    env = dict(base or {})
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        raise CheckError(f"cannot read {path}: {error}") from error
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        line = re.sub(r"^export\s+", "", line)
        key, sep, value = line.partition("=")
        key = key.strip()
        if not sep or not KEY_RE.fullmatch(key):
            raise CheckError(f"{path}: not a KEY=VALUE line: {raw!r}")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        env[key] = _expand(value, env)
    return env


def _read_text(path: Path) -> str:
    try:
        if path.is_dir():
            chunks: list[str] = []
            for child in sorted(path.rglob("*")):
                if child.is_file():
                    try:
                        chunks.append(child.read_text(encoding="utf-8"))
                    except (OSError, UnicodeDecodeError):
                        continue
            return "\n".join(chunks)
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


@dataclass
class Context:
    root: Path
    _plane_dir: Path | None = field(default=None, init=False)
    _tmpdir: tempfile.TemporaryDirectory[str] | None = field(default=None, init=False)
    _cache: dict[str, Any] = field(default_factory=dict, init=False)

    def __post_init__(self) -> None:
        self.root = Path(self.root).resolve()
        self.unit = self.root / "units/hosts/server"
        self.state = self.unit / "state"
        self.rootfs = self.state / "rootfs"
        self.systemd = self.state / "systemd"
        self.scripts = self.state / "scripts"
        self.containerfile = self.unit / "image/Containerfile"
        self.materia = self.root / "units/materia/state"
        self.materia_components = self.materia / "components"
        self.platform = self.root / "units/platform"
        self.tooling_dir = self.root / "units/tooling"
        self.pins_path = self.platform / "state/pins.env"
        self.host_env_path = self.platform / "state/hosts.d/server.env"
        self.pins = load_shell_env(self.pins_path) if self.pins_path.is_file() else {}
        self.host_env: dict[str, str] = {}
        if self.host_env_path.is_file():
            self.host_env = load_shell_env(self.host_env_path, self.pins)
        self._module_root = self._find_module_root()

    @staticmethod
    def _find_module_root() -> Path:
        candidate = Path(__file__).resolve()
        for parent in candidate.parents:
            if (parent / "units/hosts/server/pyproject.toml").is_file():
                return parent
        return candidate.parents[6] if len(candidate.parents) > 6 else candidate.parent

    def close(self) -> None:
        if self._tmpdir is not None:
            self._tmpdir.cleanup()
            self._tmpdir = None
            self._plane_dir = None

    def __enter__(self) -> Context:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    # -- tree access ------------------------------------------------------
    def path(self, relative: str | Path, *, base: Path | None = None) -> Path:
        candidate = Path(relative)
        if candidate.is_absolute():
            return candidate
        return (self.root if base is None else base) / candidate

    def rel(self, relative: str) -> Path:
        return self.root / relative

    def text(self, relative: str | Path, *, base: Path | None = None) -> str:
        target = self.path(relative, base=base)
        if not target.exists():
            try:
                parts = target.relative_to(self.root).parts
            except ValueError:
                parts = ()
            if (
                len(parts) == 5
                and parts[:2] == ("units", "hosts")
                and parts[3:] == ("image", "Containerfile")
            ):
                try:
                    from homelab.tooling.modules import ModuleError, render_host_text

                    try:
                        return render_host_text(self.root, parts[2])
                    except ModuleError:
                        return ""
                except ImportError:
                    return ""
        return _read_text(target)

    def lines(self, relative: str | Path, *, base: Path | None = None) -> list[str]:
        return self.text(relative, base=base).splitlines()

    def exists(self, relative: str | Path, *, base: Path | None = None) -> bool:
        return self.path(relative, base=base).exists()

    def is_file(self, relative: str | Path, *, base: Path | None = None) -> bool:
        return self.path(relative, base=base).is_file()

    def nonempty(self, relative: str | Path, *, base: Path | None = None) -> bool:
        target = self.path(relative, base=base)
        return target.is_file() and target.stat().st_size > 0

    def executable(self, relative: str | Path, *, base: Path | None = None) -> bool:
        target = self.path(relative, base=base)
        return target.is_file() and os.access(target, os.X_OK)

    def has(self, needle: str, relative: str | Path, *, base: Path | None = None) -> bool:
        return needle in self.text(relative, base=base)

    def lacks(self, needle: str, relative: str | Path, *, base: Path | None = None) -> bool:
        return not self.has(needle, relative, base=base)

    def has_line(self, needle: str, relative: str | Path, *, base: Path | None = None) -> bool:
        return any(line == needle for line in self.lines(relative, base=base))

    def lacks_line(self, needle: str, relative: str | Path, *, base: Path | None = None) -> bool:
        return not self.has_line(needle, relative, base=base)

    def has_re(
        self,
        relative: str | Path,
        pattern: str,
        *,
        flags: int = 0,
        base: Path | None = None,
    ) -> bool:
        return re.search(pattern, self.text(relative, base=base), flags) is not None

    def lacks_re(
        self,
        relative: str | Path,
        pattern: str,
        *,
        flags: int = 0,
        base: Path | None = None,
    ) -> bool:
        return not self.has_re(relative, pattern, flags=flags, base=base)

    def has_line_re(
        self,
        relative: str | Path,
        pattern: str,
        *,
        flags: int = 0,
        base: Path | None = None,
    ) -> bool:
        regex = re.compile(pattern, flags)
        return any(regex.search(line) for line in self.lines(relative, base=base))

    def count_lines(self, needle: str, relative: str | Path, *, base: Path | None = None) -> int:
        return sum(1 for line in self.lines(relative, base=base) if needle in line)

    def search(self, relative: str | Path, *, base: Path | None = None) -> str:
        return self.text(relative, base=base)

    def glob(self, pattern: str, *, base: Path | None = None) -> list[Path]:
        root = self.root if base is None else base
        return sorted(root.glob(pattern))

    def glob_rel(self, pattern: str, *, base: Path | None = None) -> list[str]:
        candidates = [path for path in self.glob(pattern, base=base) if path.exists()]
        result: list[str] = []
        for path in candidates:
            try:
                result.append(path.relative_to(self.root).as_posix())
            except ValueError:
                result.append(path.as_posix())
        return result

    def has_non_comment_line(self, needle: str, relative: str) -> bool:
        return any(
            needle in line and not line.lstrip().startswith("#") for line in self.lines(relative)
        )

    def directive_text(self, relative: str) -> str:
        return "\n".join(line for line in self.lines(relative) if not line.lstrip().startswith("#"))

    def iter_files(self, relative: str | Path, *, base: Path | None = None) -> Iterable[Path]:
        target = self.path(relative, base=base)
        if target.is_file():
            yield target
        elif target.is_dir():
            for child in sorted(target.rglob("*")):
                if child.is_file():
                    yield child

    # -- external tools ---------------------------------------------------
    def _repo_tooling_src(self) -> Path:
        for root in (self.root, self._module_root):
            candidate = root / "units/tooling/src"
            if candidate.is_dir():
                return candidate
        return self.root / "units/tooling/src"

    def _repo_platform_src(self) -> Path:
        for root in (self.root, self._module_root):
            candidate = root / "units/platform/src"
            if candidate.is_dir():
                return candidate
        return self.root / "units/platform/src"

    def _repo_boot_helper_src(self) -> Path:
        for root in (self.root, self._module_root):
            candidate = root / "units/boot-helper/src"
            if candidate.is_dir():
                return candidate
        return self.root / "units/boot-helper/src"

    def _env_with_paths(self) -> dict[str, str]:
        env = dict(os.environ)
        paths = [
            str(self._repo_tooling_src()),
            str(self._repo_platform_src()),
            str(self._repo_boot_helper_src()),
        ]
        existing = env.get("PYTHONPATH")
        if existing:
            paths.append(existing)
        env["PYTHONPATH"] = os.pathsep.join(dict.fromkeys(paths))
        return env

    def tooling(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-m", "homelab.tooling.cli", *args],
            cwd=self.root,
            env=self._env_with_paths(),
            capture_output=True,
            text=True,
            check=False,
        )

    def tooling_ok(self, *args: str) -> bool:
        try:
            return self.tooling(*args).returncode == 0
        except OSError:
            return False

    def storage_layout(self, *args: str) -> str:
        completed = self.tooling("storage-layout", *args)
        if completed.returncode != 0:
            raise CheckError(
                f"storage-layout {' '.join(args)} failed: "
                f"{(completed.stdout + completed.stderr).strip()}"
            )
        return completed.stdout.rstrip("\n")

    def storage_lines(self, *args: str) -> list[str]:
        output = self.storage_layout(*args)
        return [line for line in output.splitlines() if line]

    def git(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", "-C", str(self.root), *args],
            capture_output=True,
            text=True,
            check=False,
        )

    def tracked(self, pathspecs: list[str] | None = None) -> list[str]:
        cache_key = f"tracked:{tuple(pathspecs or ())}"
        if cache_key not in self._cache:
            args = ["ls-files", "--", *(pathspecs or ["."])]
            completed = self.git(*args)
            self._cache[cache_key] = (
                completed.stdout.splitlines() if completed.returncode == 0 else []
            )
        return list(self._cache[cache_key])

    def tracked_mode(self, relative: str) -> str:
        completed = self.git("ls-files", "-s", "--", relative)
        if completed.returncode != 0 or not completed.stdout.strip():
            return ""
        return completed.stdout.split(None, 1)[0]

    def git_grep_exists(
        self,
        patterns: list[str],
        *,
        fixed: bool = True,
        excludes: list[str] | None = None,
    ) -> bool:
        args = ["grep", "-q"]
        if fixed:
            args.append("-F")
        for pattern in patterns:
            args.extend(["-e", pattern])
        args.extend(["--", "."])
        for exclude in excludes or []:
            args.append(f":(exclude){exclude}")
        completed = self.git(*args)
        if completed.returncode == 0:
            return True
        if completed.returncode == 1:
            return False
        raise CheckError(f"git grep failed: {completed.stderr.strip()}")

    def git_grep_lists(
        self,
        patterns: list[str],
        *,
        fixed: bool = True,
        excludes: list[str] | None = None,
    ) -> list[str]:
        args = ["grep", "-l"]
        if fixed:
            args.append("-F")
        for pattern in patterns:
            args.extend(["-e", pattern])
        args.extend(["--", "."])
        for exclude in excludes or []:
            args.append(f":(exclude){exclude}")
        completed = self.git(*args)
        if completed.returncode == 0:
            return completed.stdout.splitlines()
        if completed.returncode == 1:
            return []
        raise CheckError(f"git grep failed: {completed.stderr.strip()}")

    @property
    def plane_dir(self) -> Path:
        if self._plane_dir is None:
            if self._tmpdir is None:
                self._tmpdir = tempfile.TemporaryDirectory(prefix="server-check-plane-")
            self._plane_dir = Path(self._tmpdir.name)
            renderer = self._pick("units/platform/src/homelab/platform/render_units.py")
            facts = self._pick("units/platform/state/hosts.d/server.env")
            templates = self._pick("units/platform/state/systemd/units")
            completed = subprocess.run(
                [
                    sys.executable,
                    str(renderer),
                    "--facts",
                    str(facts),
                    "--templates",
                    str(templates),
                    "--out",
                    str(self._plane_dir),
                ],
                cwd=self.root,
                env=self._env_with_paths(),
                capture_output=True,
                text=True,
                check=False,
            )
            if completed.returncode != 0:
                raise CheckError(
                    f"render_units failed: {(completed.stdout + completed.stderr).strip()}"
                )
        return self._plane_dir

    def _pick(self, relative: str) -> Path:
        candidate = self.root / relative
        if candidate.exists():
            return candidate
        fallback = self._module_root / relative
        if fallback.exists():
            return fallback
        return candidate

    def plane_text(self, name: str) -> str:
        return _read_text(self.plane_dir / name)

    def plane_has(self, name: str, needle: str) -> bool:
        return needle in self.plane_text(name)

    def plane_line(self, name: str, needle: str) -> bool:
        return any(line == needle for line in self.plane_text(name).splitlines())

    # -- Containerfile parsing -------------------------------------------
    def containerfile_text(self) -> str:
        return self.text(self.containerfile)

    def copy_sources(self) -> list[str]:
        sources: list[str] = []
        raw_lines = self.containerfile_text().splitlines()
        index = 0
        while index < len(raw_lines):
            line = raw_lines[index]
            index += 1
            while line.rstrip().endswith("\\"):
                line = line.rstrip()[:-1]
                if index >= len(raw_lines):
                    break
                line += " " + raw_lines[index]
                index += 1
            stripped = line.strip()
            if not re.match(r"^(COPY|ADD)\s", stripped):
                continue
            if "--from=" in stripped:
                continue
            try:
                tokens = shlex.split(stripped)[1:]
            except ValueError:
                tokens = stripped.split()[1:]
            positional: list[str] = []
            skip_next = False
            for token in tokens:
                if skip_next:
                    skip_next = False
                    continue
                if token.startswith("--"):
                    if token in {"--chown", "--chmod", "--from", "--exclude", "--parents"}:
                        skip_next = True
                    continue
                positional.append(token)
            for token in positional[:-1]:
                if token.startswith("$") or token.startswith("/"):
                    continue
                sources.append(token)
        return sources

    def copy_source_exists(self, source: str) -> bool:
        if source.startswith(".rendered/"):
            if source.rstrip("/") == ".rendered/systemd":
                return (
                    self.path("units/platform/src/homelab/platform/render_units.py").is_file()
                    and self.path("units/platform/state/hosts.d/server.env").is_file()
                    and self.path("units/platform/state/systemd/units").is_dir()
                )
            if source == ".rendered/containers/policy.json":
                return (
                    self.path("units/platform/state/containers/render-policy.sh").is_file()
                    and self.path("units/platform/state/containers/policy.json").is_file()
                    and self.path("units/platform/state/containers/policy.d/server.json").is_file()
                )
            if source == ".rendered/sysext/layers.toml":
                return (
                    self.path("units/platform/state/sysext/layer.py").is_file()
                    and self.path("units/hosts/server/state/sysext/layers").is_dir()
                )
            return False
        if any(char in source for char in "*?["):
            return bool(list(self.root.glob(source)))
        return (self.root / source).exists()

    def image_enabled_units(self) -> set[str]:
        if "enabled" in self._cache:
            return set(self._cache["enabled"])
        enabled: set[str] = set()
        buffer = ""
        for raw in self.containerfile_text().splitlines():
            line = raw.split("#", 1)[0].replace("&&", ";")
            if line.rstrip().endswith("\\"):
                buffer += line.rstrip()[:-1] + " "
                continue
            buffer += line
            while buffer:
                if ";" in buffer:
                    segment, buffer = buffer.split(";", 1)
                else:
                    segment, buffer = buffer, ""
                try:
                    words = shlex.split(segment)
                except ValueError:
                    words = segment.split()
                if len(words) < 2:
                    continue
                word_index = 0
                while word_index < len(words) and words[word_index] in {"RUN", "sudo", "exec"}:
                    word_index += 1
                if word_index >= len(words) or words[word_index] != "systemctl":
                    continue
                word_index += 1
                while word_index < len(words) and words[word_index].startswith("-"):
                    word_index += 1
                if word_index >= len(words) or words[word_index] != "enable":
                    continue
                for word in words[word_index + 1 :]:
                    cleaned = word.strip("\"'")
                    if cleaned:
                        enabled.add(cleaned)
        self._cache["enabled"] = enabled
        return enabled

    def render_policy(self) -> dict[str, Any]:
        if "policy" in self._cache:
            return self._cache["policy"]
        renderer = self._pick("units/platform/state/containers/render-policy.sh")
        if not renderer.is_file():
            raise CheckError(f"missing policy renderer: {renderer}")
        completed = subprocess.run(
            ["bash", str(renderer), "server"],
            cwd=self.root,
            capture_output=True,
            text=True,
            check=False,
        )
        if completed.returncode != 0:
            raise CheckError(f"render-policy failed: {completed.stderr.strip()}")
        policy = json.loads(completed.stdout)
        self._cache["policy"] = policy
        return policy


def _load_sections() -> tuple[Callable[[Context, Report], None], ...]:
    from . import (
        check_access,
        check_agent_egress,
        check_agent_opencode,
        check_assistant_image,
        check_assistant_server,
        check_deploy,
        check_home_state,
        check_image,
        check_registry,
        check_secrets,
    )

    return (
        check_image.run,
        check_access.run,
        check_home_state.run,
        check_secrets.run,
        check_deploy.run,
        check_registry.run,
        check_agent_egress.run,
        check_agent_opencode.run,
        check_assistant_image.run,
        check_assistant_server.run,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="homelab.server.check",
        description="Static checks for the smortress server image and host state.",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=None,
        help="repository root (defaults to the checkout containing this module)",
    )
    args = parser.parse_args(argv)
    default_unit = Path(__file__).resolve().parents[3]
    root = args.root.resolve() if args.root is not None else default_unit.parents[2]
    report = Report()
    try:
        with Context(root) as context:
            for section in _load_sections():
                section(context, report)
    except CheckError as error:
        report.fail("server check driver", str(error))
    if report.failures:
        print("server image static checks failed", file=sys.stderr)
        return 1
    print("server image static checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
