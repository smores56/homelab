"""`install-ci-tools`: install the pinned CI binaries with SHA-256 checks.

Versions and digests are explicit: a retagged or replaced upstream asset fails
the checksum instead of running. The installer the action invokes must work on
a fresh runner before mise/uv is installed, so this module uses only the
standard library plus curl.
"""

from __future__ import annotations

import bz2
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

from homelab.tooling._core import ToolError, die, load_shell_env, repo_root, run_command

TOFU_VERSION = "1.13.9"
TOFU_SHA256 = "bc44eb6b06446ba83bd4072114891987f590f66cca712737a7f1147c50c539ce"

# The legacy suites' test runner and the job queue `bats --jobs` shells out to.
BATS_VERSION = "1.14.0"
BATS_SHA256 = "bb537b70b15b732f6d8827dd6578e3d8ce166636ce1f18ea9a074184fcce9177"
PARALLEL_VERSION = "20261122"
PARALLEL_SHA256 = "95d3f68a482561c68fbc1a136b7e10098b7068493451b53380b322388403aa6f"
BATS_SUPPORT_VERSION = "0.3.0"
BATS_SUPPORT_SHA256 = "7815237aafeb42ddcc1b8c698fc5808026d33317d8701d5ec2396e9634e2918f"
BATS_ASSERT_VERSION = "2.2.4"
BATS_ASSERT_SHA256 = "e305df20c4c36cba4570e10f1cd824efb1ae71d88b5ef474550781ebee04192f"

# The Python tool environment's runner: ruff, ty and pytest are pinned in
# uv.lock and installed from it, so this is the only Python binary fetched.
UV_VERSION = "0.13.8"
UV_SHA256 = "5acfd9177cfecf0bf87578f059728215ccc884388988f55f7a65041b57387d91"

SHFMT_VERSION = "3.14.1"
SHFMT_SHA256 = "76e77641faa025814b77f153b29796b8e6fa2fca03e0c76a691608b86c7ea7bf"

ACTIONLINT_VERSION = "1.7.12"
ACTIONLINT_SHA256 = "8aca8db96f1b94770f1b0d72b6dddcb1ebb8123cb3712530b08cc387b349a3d8"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _extract_tar(archive: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive, "r:*") as handle:
        try:
            handle.extractall(destination, filter="data")
        except TypeError:
            handle.extractall(destination)


def _extract_zip(archive: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as handle:
        for name in handle.namelist():
            target = (destination / name).resolve()
            if not target.is_relative_to(destination.resolve()):
                raise ToolError(f"install-ci-tools: unsafe archive member {name}", 1)
        handle.extractall(destination)


def _install_file(source: Path, destination: Path) -> None:
    shutil.copyfile(source, destination)
    destination.chmod(0o755)


def _need_pin(pins: dict[str, str], name: str) -> str:
    value = pins.get(name, "")
    if not value:
        die(
            "install-ci-tools",
            f"{name} is unset in units/platform/state/pins.env",
            2,
        )
    return value


def _install_ci_tools_impl(args: list[str]) -> int:
    if not args or not args[0]:
        die("install-ci-tools", "usage: homelab-tooling install-ci-tools DEST_BIN", 2)
    dest_arg = args[0]
    dest = dest_arg[:-1] if dest_arg.endswith("/") else dest_arg
    if os.path.basename(dest) != "bin":
        print(
            f"install-ci-tools: dest must be a directory named bin, got {dest}",
            file=sys.stderr,
        )
        return 2
    dest_path = Path(dest)
    dest_path.mkdir(parents=True, exist_ok=True)
    repo = repo_root()
    try:
        pins = load_shell_env(repo / "units/platform/state/pins.env", os.environ)
    except (OSError, ValueError) as exc:
        die("install-ci-tools", f"cannot read units/platform/state/pins.env: {exc}", 2)

    xdg = os.environ.get("XDG_DATA_HOME") or str(dest_path.parent / "share")
    bats_lib_dest = Path(os.environ.get("BATS_LIB_DEST") or f"{xdg}/bats")
    tool_set = os.environ.get("INSTALL_TOOLS") or "all"
    if tool_set not in ("all", "cosign"):
        die("install-ci-tools", f"unknown tool set {tool_set}", 2)
    if shutil.which("curl") is None:
        die("install-ci-tools", "curl is not installed", 1)

    tmp_path = Path(tempfile.mkdtemp(prefix="install-ci-tools-"))

    def fetch(url: str, filename: str, expected: str) -> Path:
        target = tmp_path / filename
        proc = subprocess.run(
            [
                "curl",
                "-sSfL",
                "--connect-timeout",
                "15",
                "--max-time",
                "300",
                "--retry",
                "3",
                "--retry-delay",
                "2",
                "--retry-all-errors",
                "-o",
                str(target),
                url,
            ],
            check=False,
        )
        if proc.returncode != 0:
            raise ToolError("", proc.returncode if proc.returncode > 0 else 1)
        actual = _sha256(target)
        if actual != expected:
            raise ToolError(
                f"install-ci-tools: checksum mismatch for {filename}: "
                f"expected {expected}, got {actual}",
                1,
            )
        return target

    def install_cosign() -> None:
        try:
            machine = subprocess.run(
                ["uname", "-m"],
                capture_output=True,
                text=True,
                check=False,
            )
            arch = machine.stdout.strip() if machine.returncode == 0 else ""
        except OSError:
            arch = ""
        if not arch:
            arch = platform.machine()
        if arch == "x86_64":
            url = (
                "https://github.com/sigstore/cosign/releases/download/"
                f"v{_need_pin(pins, 'COSIGN_VERSION')}/cosign-linux-amd64"
            )
            sha256 = _need_pin(pins, "COSIGN_SHA256")
        elif arch in ("aarch64", "arm64"):
            url = (
                "https://github.com/sigstore/cosign/releases/download/"
                f"v{_need_pin(pins, 'COSIGN_VERSION')}/cosign-linux-arm64"
            )
            sha256 = _need_pin(pins, "COSIGN_ARM64_SHA256")
        else:
            die("install-ci-tools", f"no cosign asset for {arch}", 2)
        archive = fetch(url, "cosign", sha256)
        _install_file(archive, dest_path / "cosign")

    def install_lib(name: str, version: str, sha256: str) -> None:
        installed = bats_lib_dest / name
        version_file = installed / ".version"
        if (installed / "load.bash").is_file() and version_file.is_file():
            current = version_file.read_text(encoding="utf-8").rstrip("\n")
            if current == version:
                return
        archive = fetch(
            f"https://github.com/bats-core/{name}/archive/refs/tags/v{version}.tar.gz",
            f"{name}.tar.gz",
            sha256,
        )
        work = tmp_path / name
        work.mkdir(parents=True, exist_ok=True)
        _extract_tar(archive, work)
        new_dir = bats_lib_dest / f"{name}.new"
        if new_dir.exists():
            shutil.rmtree(new_dir)
        bats_lib_dest.mkdir(parents=True, exist_ok=True)
        shutil.move(str(work / f"{name}-{version}"), new_dir)
        (new_dir / ".version").write_text(f"{version}\n", encoding="utf-8")
        if installed.exists():
            shutil.rmtree(installed)
        shutil.move(str(new_dir), installed)

    try:
        if tool_set == "cosign":
            install_cosign()
            return subprocess.run([str(dest_path / "cosign"), "version"], check=False).returncode

        tofu = fetch(
            "https://github.com/opentofu/opentofu/releases/download/"
            f"v{TOFU_VERSION}/tofu_{TOFU_VERSION}_linux_amd64.zip",
            "tofu.zip",
            TOFU_SHA256,
        )
        _extract_zip(tofu, tmp_path / "tofu")
        _install_file(tmp_path / "tofu" / "tofu", dest_path / "tofu")

        sops = fetch(
            "https://github.com/getsops/sops/releases/download/"
            f"v{_need_pin(pins, 'SOPS_VERSION')}/sops-v{_need_pin(pins, 'SOPS_VERSION')}.linux.amd64",
            "sops",
            _need_pin(pins, "SOPS_SHA256"),
        )
        _install_file(sops, dest_path / "sops")

        age = fetch(
            "https://github.com/FiloSottile/age/releases/download/"
            f"v{_need_pin(pins, 'AGE_VERSION')}/age-v{_need_pin(pins, 'AGE_VERSION')}-linux-amd64.tar.gz",
            "age.tar.gz",
            _need_pin(pins, "AGE_SHA256"),
        )
        _extract_tar(age, tmp_path)
        _install_file(tmp_path / "age" / "age", dest_path / "age")
        _install_file(tmp_path / "age" / "age-keygen", dest_path / "age-keygen")

        install_cosign()

        restic = fetch(
            "https://github.com/restic/restic/releases/download/"
            f"v{_need_pin(pins, 'RESTIC_VERSION')}/restic_{_need_pin(pins, 'RESTIC_VERSION')}_linux_amd64.bz2",
            "restic.bz2",
            _need_pin(pins, "RESTIC_SHA256"),
        )
        with bz2.open(restic, "rb") as source, (tmp_path / "restic").open("wb") as target:
            shutil.copyfileobj(source, target)
        _install_file(tmp_path / "restic", dest_path / "restic")

        uv = fetch(
            f"https://github.com/astral-sh/uv/releases/download/{UV_VERSION}/"
            "uv-x86_64-unknown-linux-gnu.tar.gz",
            "uv.tar.gz",
            UV_SHA256,
        )
        _extract_tar(uv, tmp_path)
        _install_file(
            tmp_path / "uv-x86_64-unknown-linux-gnu" / "uv",
            dest_path / "uv",
        )
        _install_file(
            tmp_path / "uv-x86_64-unknown-linux-gnu" / "uvx",
            dest_path / "uvx",
        )

        shfmt = fetch(
            f"https://github.com/mvdan/sh/releases/download/v{SHFMT_VERSION}/"
            f"shfmt_v{SHFMT_VERSION}_linux_amd64",
            "shfmt",
            SHFMT_SHA256,
        )
        _install_file(shfmt, dest_path / "shfmt")

        actionlint = fetch(
            f"https://github.com/rhysd/actionlint/releases/download/v{ACTIONLINT_VERSION}/"
            f"actionlint_{ACTIONLINT_VERSION}_linux_amd64.tar.gz",
            "actionlint.tar.gz",
            ACTIONLINT_SHA256,
        )
        _extract_tar(actionlint, tmp_path)
        _install_file(tmp_path / "actionlint", dest_path / "actionlint")

        resticprofile = fetch(
            "https://github.com/creativeprojects/resticprofile/releases/download/"
            f"v{_need_pin(pins, 'RESTICPROFILE_VERSION')}/"
            f"resticprofile_{_need_pin(pins, 'RESTICPROFILE_VERSION')}_linux_amd64.tar.gz",
            "resticprofile.tar.gz",
            _need_pin(pins, "RESTICPROFILE_SHA256"),
        )
        _extract_tar(resticprofile, tmp_path)
        _install_file(tmp_path / "resticprofile", dest_path / "resticprofile")

        bats = fetch(
            f"https://github.com/bats-core/bats-core/archive/refs/tags/v{BATS_VERSION}.tar.gz",
            "bats.tar.gz",
            BATS_SHA256,
        )
        _extract_tar(bats, tmp_path)
        install_script = tmp_path / f"bats-core-{BATS_VERSION}" / "install.sh"
        proc = subprocess.run(
            ["bash", str(install_script), os.path.dirname(dest) or "."],
            stdout=subprocess.DEVNULL,
            check=False,
        )
        if proc.returncode != 0:
            return proc.returncode

        parallel = fetch(
            f"https://ftp.gnu.org/gnu/parallel/parallel-{PARALLEL_VERSION}.tar.bz2",
            "parallel.tar.bz2",
            PARALLEL_SHA256,
        )
        _extract_tar(parallel, tmp_path)
        _install_file(
            tmp_path / f"parallel-{PARALLEL_VERSION}" / "src" / "parallel",
            dest_path / "parallel",
        )

        install_lib("bats-support", BATS_SUPPORT_VERSION, BATS_SUPPORT_SHA256)
        install_lib("bats-assert", BATS_ASSERT_VERSION, BATS_ASSERT_SHA256)

        for tool, version_args in (
            ("tofu", ["version"]),
            ("sops", ["--version"]),
            ("age", ["--version"]),
            ("cosign", ["version"]),
            ("restic", ["version"]),
            ("bats", ["--version"]),
            ("uv", ["--version"]),
            ("shfmt", ["--version"]),
            ("actionlint", ["--version"]),
            ("resticprofile", ["version"]),
        ):
            proc = subprocess.run(
                [str(dest_path / tool), *version_args],
                check=False,
            )
            if proc.returncode != 0:
                return proc.returncode
        parallel_proc = subprocess.run(
            [str(dest_path / "parallel"), "--version"],
            stdout=subprocess.PIPE,
            text=True,
            check=False,
        )
        if parallel_proc.returncode != 0:
            return parallel_proc.returncode
        if parallel_proc.stdout:
            print(parallel_proc.stdout.splitlines()[0])
        return 0
    finally:
        shutil.rmtree(tmp_path, ignore_errors=True)


def install_ci_tools(args: list[str]) -> int:
    return run_command(_install_ci_tools_impl, args)


COMMANDS = {"install-ci-tools": install_ci_tools}
