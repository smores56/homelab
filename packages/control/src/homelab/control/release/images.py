"""Host image build-input hash, build, unsigned digest verification, Quadlet catalog."""

from __future__ import annotations

import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import NoReturn

from homelab.control.inventory import _catalog, workspace
from homelab.control.inventory._core import die, load_shell_env, repo_root, run_command
from homelab.control.inventory._publish import (
    HOSTS,
    DerivationError,
    boot_input_files,
    containerfile_path,
    host_base_image,
    host_image_repo,
    host_pins,
)

# --- boot-inputs -------------------------------------------------------------


def _boot_inputs_help() -> str:
    return """Hash the committed inputs a host image is built from.

  homelab-control boot-inputs --host <host> [--base <digest>] [--arg NAME=VALUE]... [--list]

The boot set is derived from the committed Containerfile's final-stage COPY
sources and the authoritative pins; the discarded validation stage and the
workspace runtime/testing trees are not final image inputs. A resolved base
digest and every resolved build argument (--arg) change the image bytes without
changing a tracked file, so the label carries them.

--list prints the file list instead of the digest."""


def _boot_file_list(repo: Path, host: str) -> list[str]:
    if host not in HOSTS:
        raise DerivationError(f"unknown host: {host}")
    try:
        files = boot_input_files(repo, host)
    except DerivationError:
        raise
    if not files:
        raise DerivationError(f"no boot input files for {host}")
    return files


def _file_digest(path: Path) -> str:
    if path.is_symlink():
        data = os.fsencode(os.readlink(path))
    else:
        data = path.read_bytes()
    return hashlib.sha256(data).hexdigest()


def boot_inputs_digest(
    repo: Path,
    host: str,
    base: str = "",
    args: tuple[str, ...] = (),
) -> str:
    files = _boot_file_list(repo, host)
    chunks = [f"host={host}\n", f"base={base}\n"]
    chunks.extend(f"arg={arg}\n" for arg in args)
    for file in files:
        path = Path(file) if file.startswith("/") else repo / file
        try:
            digest = _file_digest(path)
        except OSError as exc:
            raise DerivationError(f"cannot hash {file}: {exc}") from exc
        chunks.append(f"{digest}\t{file}\n")
    return hashlib.sha256("".join(chunks).encode("utf-8")).hexdigest()


def _boot_inputs_impl(args: list[str]) -> int:
    host = "server"
    base = ""
    list_mode = False
    arg_values: list[str] = []
    index = 0
    while index < len(args):
        arg = args[index]
        if arg == "--host":
            host = args[index + 1] if index + 1 < len(args) else ""
            index += 2
        elif arg == "--base":
            base = args[index + 1] if index + 1 < len(args) else ""
            index += 2
        elif arg == "--arg":
            value = args[index + 1] if index + 1 < len(args) else ""
            if "=" not in value:
                die("boot-inputs", "--arg takes NAME=VALUE", 2)
            arg_values.append(value)
            index += 2
        elif arg == "--list":
            list_mode = True
            index += 1
        elif arg in ("-h", "--help"):
            print(_boot_inputs_help())
            return 0
        else:
            die("boot-inputs", f"unknown argument: {arg}", 2)
    if host not in HOSTS:
        die("boot-inputs", f"unknown host: {host}", 2)
    repo = repo_root()
    try:
        files = _boot_file_list(repo, host)
        if list_mode:
            for file in files:
                print(file)
            return 0
        print(boot_inputs_digest(repo, host, base, tuple(arg_values)))
    except DerivationError as exc:
        die("boot-inputs", str(exc), 2)
    return 0


def boot_inputs(args: list[str]) -> int:
    return run_command(_boot_inputs_impl, args)


# --- build-image -------------------------------------------------------------


@dataclass(frozen=True)
class BuildHost:
    host: str
    next_step: str


BUILD_HOSTS: dict[str, BuildHost] = {
    "server": BuildHost(
        host="server",
        next_step="the host tracks :latest; hosts/server/boot/ignition/operator/derived-image names that tag",
    ),
    "edge": BuildHost(
        host="edge",
        next_step="the host tracks :latest, so the edge install names that tag",
    ),
    "laptop": BuildHost(
        host="laptop",
        next_step="the laptop's bootc switch takes :latest, which the publish workflow moves",
    ),
}


def _build_help() -> str:
    return """Build a derived bootc image locally from its committed Containerfile.

  homelab-control build-image [server|edge|laptop] [--cache-repo REPO]   # server is the default

The committed Containerfile is used directly and only the final build context is
staged into a temporary directory. No pushes and no signing occur here.

--cache-repo REPO enables Buildah's layered remote cache and passes REPO to both
--cache-from and --cache-to."""


def _required_build_args(containerfile: Path) -> tuple[str, ...]:
    text = containerfile.read_text(encoding="utf-8")
    names: list[str] = []
    for line in text.splitlines():
        match = re.match(r"^\s*ARG\s+([A-Z][A-Z0-9_]*)\s*$", line)
        if match is not None:
            name = match.group(1)
            if name not in {"BASE_IMAGE", "BASE_DIGEST"} and name not in names:
                names.append(name)
    return tuple(names)


def _stage_context(repo: Path, destination: Path, dockerfile: str) -> None:
    for name in ("pyproject.toml", "uv.lock", ".containerignore", ".dockerignore"):
        source = repo / name
        if source.is_file():
            shutil.copy2(source, destination / name)
    candidates: list[tuple[Path, Path]] = []
    for token in workspace.build_context_sources(repo, dockerfile):
        clean = token.rstrip("/")
        if any(char in clean for char in "*?["):
            matches = [Path(match) for match in sorted(glob.glob(str(repo / clean)))]
        else:
            matches = [repo / clean]
        for source in matches:
            if source.exists() or source.is_symlink():
                candidates.append((source, source.relative_to(repo)))
    staged_dirs: list[Path] = []
    for source, relative in sorted(candidates, key=lambda item: (len(item[1].parts), str(item[1]))):
        if any(relative == parent or parent in relative.parents for parent in staged_dirs):
            continue
        target = destination / relative
        if source.is_dir() and not source.is_symlink():
            shutil.copytree(
                source,
                target,
                symlinks=True,
                dirs_exist_ok=True,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache"),
            )
            staged_dirs.append(relative)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists() or target.is_symlink():
                target.unlink()
            shutil.copy2(source, target, follow_symlinks=False)


def _build_image_impl(args: list[str]) -> int:
    host = ""
    cache_repo = ""
    index = 0
    while index < len(args):
        arg = args[index]
        if arg in ("-h", "--help"):
            print(_build_help())
            return 0
        if arg == "--cache-repo":
            if index + 1 >= len(args) or not args[index + 1]:
                die("build-image", "--cache-repo takes a repository", 2)
            cache_repo = args[index + 1]
            index += 2
            continue
        if not arg:
            index += 1
            continue
        if arg in BUILD_HOSTS and not host:
            host = arg
            index += 1
            continue
        if not host:
            die("build-image", f"unknown host {arg} (want server, edge or laptop)", 2)
        die("build-image", f"unknown argument: {arg}", 2)
    if not host:
        host = "server"
    config = BUILD_HOSTS[host]
    repo = repo_root()
    containerfile_rel = containerfile_path(host)
    containerfile = repo / containerfile_rel
    if not containerfile.is_file():
        die("build-image", f"missing committed Containerfile: {containerfile_rel}", 1)
    values = dict(os.environ)
    for relative in (
        "hosts/shared/pins.env",
        *([] if host != "laptop" else ["hosts/laptop/boot/pins.env"]),
    ):
        try:
            values = load_shell_env(repo / relative, values)
        except (OSError, ValueError) as exc:
            die("build-image", f"cannot read {relative}: {exc}", 1)
    try:
        base_image = host_base_image(repo, host)
    except DerivationError as exc:
        die("build-image", str(exc), 1)
    engine = values.get("ENGINE") or "podman"
    if shutil.which(engine) is None:
        die("build-image", f"{engine} is not installed; install it or set ENGINE", 1)
    if base_image.endswith(":latest"):
        die("build-image", f"BASE_IMAGE must be a stream tag, not :latest: {base_image}", 1)
    if "@sha256:" in base_image:
        die("build-image", f"BASE_IMAGE must be a stream tag, not a digest: {base_image}", 1)
    if ":" not in base_image:
        die("build-image", f"BASE_IMAGE is not a tagged reference: {base_image}", 1)
    if not re.fullmatch(r"ghcr\.io/ublue-os/ucore-minimal:[A-Za-z0-9._-]+", base_image):
        die(
            "build-image",
            f"BASE_IMAGE is not a ghcr.io/ublue-os/ucore-minimal stream tag: {base_image}",
            1,
        )
    if host != "server" and base_image.endswith("-nvidia"):
        die("build-image", f"{host} cannot use the server-only NVIDIA fallback", 1)
    base_digest = values.get("BASE_DIGEST", "")
    if not base_digest:
        if shutil.which("skopeo") is None:
            die("build-image", "skopeo is not installed; it resolves the base digest", 1)
        proc = subprocess.run(
            ["skopeo", "inspect", "--format", "{{.Digest}}", f"docker://{base_image}"],
            stdout=subprocess.PIPE,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            return proc.returncode
        base_digest = proc.stdout.strip()
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", base_digest):
        die(
            "build-image",
            f"cannot resolve the base digest of {base_image}: {base_digest or 'none'}",
            1,
        )
    try:
        boot_inputs_value = boot_inputs_digest(repo, host, base_digest)
    except DerivationError as exc:
        die("build-image", str(exc), 1)
    build_args: list[tuple[str, str]] = []
    try:
        pins = host_pins(repo, host)
    except DerivationError as exc:
        die("build-image", str(exc), 1)
    for variable in _required_build_args(containerfile):
        value = pins.get(variable, "")
        if not value:
            die("build-image", f"{variable} is unset in the host pins", 1)
        build_args.append((variable, value))
    revision_proc = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    revision = revision_proc.stdout.strip() if revision_proc.returncode == 0 else ""
    target_repo = values.get("IMAGE_REPO") or host_image_repo(host)
    image = f"{target_repo}:latest"
    command = [
        engine,
        "build",
        "--build-arg",
        f"BASE_IMAGE={base_image}",
        "--build-arg",
        f"BASE_DIGEST={base_digest}",
    ]
    for variable, value in build_args:
        command.extend(["--build-arg", f"{variable}={value}"])
    command.extend(
        [
            "--label",
            f"org.opencontainers.image.revision={revision}",
            "--label",
            f"org.smores.boot-inputs={boot_inputs_value}",
        ]
    )
    if cache_repo:
        command.extend(["--layers", "--cache-from", cache_repo, "--cache-to", cache_repo])
    temp_context = tempfile.TemporaryDirectory(prefix=f"homelab-build-{host}.")
    try:
        context_dir = Path(temp_context.name)
        try:
            _stage_context(repo, context_dir, containerfile_rel)
        except (OSError, DerivationError, workspace.WorkspaceError) as exc:
            die("build-image", f"cannot stage the build context: {exc}", 1)
        command.extend(["-f", str(containerfile), "-t", image, str(context_dir)])
        proc = subprocess.run(command, check=False)
        if proc.returncode != 0:
            return proc.returncode
    finally:
        temp_context.cleanup()
    print(f"built {image} on {base_image}@{base_digest}")
    github_output = values.get("GITHUB_OUTPUT", "")
    if github_output:
        with open(github_output, "a", encoding="utf-8") as handle:
            handle.write(f"boot-inputs={boot_inputs_value}\n")
            handle.write(f"image={image}\n")
    print(f"next: {engine} push {image}; {config.next_step}")
    return 0


def build_image(args: list[str]) -> int:
    return run_command(_build_image_impl, args)


# --- verify-image ------------------------------------------------------------


def _verify_image_impl(args: list[str]) -> int:
    ref = args[0] if args else ""
    if not ref:
        print(
            "usage: homelab-control verify-image <image>@sha256:<digest>",
            file=sys.stderr,
        )
        return 2
    match = re.fullmatch(r"(.+)@(sha256:[0-9a-f]{64})", ref)
    if match is None:
        print(f"verify-image: refusing a floating reference: {ref}", file=sys.stderr)
        return 1
    repo = repo_root()
    policy_path = repo / "hosts/shared/containers/policy.json"
    try:
        policy = json.loads(policy_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        print(
            "verify-image: hosts/shared/containers/policy.json is missing or invalid",
            file=sys.stderr,
        )
        return 1
    if policy != {"default": [{"type": "insecureAcceptAnything"}]}:
        print(
            "verify-image: container policy is not the minimal default-allow policy",
            file=sys.stderr,
        )
        return 1
    if shutil.which("skopeo") is None:
        print(
            f"verify-image: skopeo is not installed; install skopeo and re-run "
            f"homelab-control verify-image {ref}",
            file=sys.stderr,
        )
        return 1
    inspect_proc = subprocess.run(
        ["skopeo", "inspect", "--format", "{{.Digest}}", f"docker://{ref}"],
        stdout=subprocess.PIPE,
        text=True,
        check=False,
    )
    if inspect_proc.returncode != 0:
        return inspect_proc.returncode
    digest = inspect_proc.stdout.strip()
    expected = match.group(2)
    if digest != expected:
        print(
            f"verify-image: registry digest {digest} differs from {expected}",
            file=sys.stderr,
        )
        return 1
    print(f"verified {ref}")
    print(f"install/rollback: sudo bootc switch {ref} ; sudo bootc status ; sudo bootc rollback")
    return 0


def verify_image(args: list[str]) -> int:
    return run_command(_verify_image_impl, args)


# --- quadlet-images ----------------------------------------------------------


def _quadlet_usage() -> str:
    return (
        "usage: homelab-control quadlet-images "
        "<image-rows|app-images|app-image-names|image-names|app-repo|"
        "app-image-upstream <name>|app-image-ref <name>|app-image-built <name>|"
        "app-image-matches <ref>>"
    )


def _quadlet_error(message: str) -> NoReturn:
    die("quadlet-images", message, 2)


def _quadlet_images_impl(args: list[str]) -> int:
    if not args or args[0] == "image-rows":
        if len(args) > 1:
            _quadlet_error(f"unexpected argument: {args[1]}")
        for row in _catalog.image_rows():
            print(row)
        return 0
    command = args[0]
    rest = args[1:]
    if command in ("-h", "--help"):
        print(_quadlet_usage())
        return 0
    if command == "app-images":
        if rest:
            _quadlet_error(f"unexpected argument: {rest[0]}")
        for row in _catalog.APP_IMAGES:
            print(row)
        return 0
    if command == "app-image-names":
        if rest:
            _quadlet_error(f"unexpected argument: {rest[0]}")
        for name in _catalog.app_image_names():
            print(name)
        return 0
    if command == "image-names":
        if rest:
            _quadlet_error(f"unexpected argument: {rest[0]}")
        for name in _catalog.image_names():
            print(name)
        return 0
    if command == "app-repo":
        if rest:
            _quadlet_error(f"unexpected argument: {rest[0]}")
        print(_catalog.APP_REPO)
        return 0
    if command in ("app-image-upstream", "app-image-ref", "app-image-built"):
        if len(rest) != 1:
            die("quadlet-images", f"{command} takes one name", 2)
        name = rest[0]
        upstream = _catalog.app_image_upstream(name)
        if upstream is None:
            print(f"quadlet-images: unknown application image: {name}", file=sys.stderr)
            return 1
        if command == "app-image-upstream":
            print(upstream)
            return 0
        if command == "app-image-ref":
            reference = _catalog.app_image_ref(name)
            if reference is None:
                print(f"quadlet-images: unknown application image: {name}", file=sys.stderr)
                return 1
            print(reference)
            return 0
        built = _catalog.app_image_built(name)
        if built is None:
            return 1
        print(built)
        return 0
    if command == "app-image-matches":
        if len(rest) != 1:
            die("quadlet-images", "app-image-matches takes one reference", 2)
        return 0 if _catalog.app_image_matches(rest[0]) else 1
    _quadlet_error(f"unknown subcommand: {command}")


def quadlet_images(args: list[str]) -> int:
    return run_command(_quadlet_images_impl, args)


COMMANDS = {
    "boot-inputs": boot_inputs,
    "build-image": build_image,
    "verify-image": verify_image,
    "quadlet-images": quadlet_images,
}
