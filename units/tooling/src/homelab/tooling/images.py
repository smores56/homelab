"""Host image build/hash/verification commands and the Quadlet image table CLI."""

from __future__ import annotations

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

from homelab.tooling import _catalog
from homelab.tooling._core import die, load_shell_env, repo_root, run_command
from homelab.tooling._publish import HOSTS, DerivationError
from homelab.tooling.modules import (
    ModuleError,
    boot_input_files,
    render_host_text,
    stage_build_context,
)

# --- boot-inputs -------------------------------------------------------------


def _boot_inputs_help() -> str:
    return """Hash the inputs a host image is built from.

  homelab-tooling boot-inputs --host <host> [--base <digest>] [--arg NAME=VALUE]... [--list]

The boot set is derived from the host's boot-contract allowlist (or the
selected modules' declarations when a minimal tree has no allowlist yet): the
shared Containerfile template, selected module trees, host image fragments,
pins and declared host/module inputs. Unselected modules, workspace source,
docs, check code and runtime-only trees are not hashed. A resolved base digest
and every resolved build argument (--arg) change the image's bytes without
changing a tracked file, so the label carries them.

--list prints the file list instead of the digest, for the tests and a human."""


def _boot_file_list(repo: Path, host: str) -> list[str]:
    try:
        files = boot_input_files(repo, host)
    except ModuleError as exc:
        raise DerivationError(str(exc)) from exc
    workflow = ".github/workflows/publish.yml"
    if (repo / workflow).is_file() and workflow not in files:
        files.append(workflow)
        files.sort(key=os.fsencode)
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
    base_var: str
    pins_files: tuple[str, ...]
    pins_name: str
    pins: tuple[str, ...]
    next_step: str
    platform: str = ""


BUILD_HOSTS: dict[str, BuildHost] = {
    "server": BuildHost(
        host="server",
        base_var="UCORE_IMAGE",
        pins_files=("units/platform/state/pins.env",),
        pins_name="units/platform/state/pins.env",
        pins=(
            "SOPS_VERSION",
            "SOPS_SHA256",
            "AGE_VERSION",
            "AGE_SHA256",
            "RESTIC_VERSION",
            "RESTIC_SHA256",
            "PAM_RSSH_VERSION",
            "PAM_RSSH_COMMIT",
        ),
        next_step="the host tracks :latest; units/hosts/server/state/ignition/operator/derived-image names that tag",
    ),
    "edge": BuildHost(
        host="edge",
        base_var="EDGE_IMAGE",
        pins_files=("units/platform/state/pins.env",),
        pins_name="units/platform/state/pins.env",
        pins=("RESTIC_VERSION", "RESTIC_SHA256"),
        next_step="the host tracks :latest, so the edge install names that tag",
    ),
    "laptop": BuildHost(
        host="laptop",
        base_var="BASE_IMAGE",
        # The shared pins are sourced first and the laptop's file second so the
        # laptop wins for its own variables.
        pins_files=("units/platform/state/pins.env", "units/hosts/laptop/state/pins.env"),
        pins_name="units/platform/state/pins.env and units/hosts/laptop/state/pins.env",
        pins=(),
        next_step="the laptop's bootc switch takes :latest, which the publish workflow moves",
    ),
    "tang": BuildHost(
        host="tang",
        base_var="BASE_IMAGE",
        pins_files=("units/hosts/tang/state/pins.env",),
        pins_name="units/hosts/tang/state/pins.env",
        pins=("TAILSCALE_VERSION", "TAILSCALE_SHA256_ARM64"),
        platform="linux/arm64",
        next_step="the runbook stages the update and a person reboots the Pi",
    ),
}


def _build_help() -> str:
    return """Build a derived bootc image locally. Never pushes and never signs.

  homelab-tooling build-image [server|edge|laptop|tang] [--cache-repo REPO]   # server is the default

One program builds every artifact and the host argument selects which. At build
time it renders the host Containerfile from the shared module template, the
host's modules.txt selection and host fragments, stages only the selected inputs
into a temporary build context, and points the engine at that context. No
rendered Containerfile is committed to the repository.

--cache-repo REPO enables Buildah's layered remote cache and passes REPO to both
--cache-from and --cache-to. It is for an authenticated CI build (or local
Podman/Buildah build); without it only the engine's local layer cache is used."""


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
            die("build-image", f"unknown host {arg} (want server, edge, laptop or tang)", 2)
        die("build-image", f"unknown argument: {arg}", 2)
    if not host:
        host = "server"
    config = BUILD_HOSTS[host]
    repo = repo_root()
    try:
        rendered = render_host_text(repo, host)
    except ModuleError as exc:
        die("build-image", str(exc), 2)
    values = dict(os.environ)
    for rel in config.pins_files:
        try:
            values = load_shell_env(repo / rel, values)
        except (OSError, ValueError) as exc:
            die("build-image", f"cannot read {rel}: {exc}", 1)
    facts = repo / "units/platform/state/hosts.d" / f"{host}.env"
    if facts.is_file() and os.access(facts, os.R_OK):
        try:
            values = load_shell_env(facts, values)
        except (OSError, ValueError) as exc:
            die("build-image", f"cannot read {facts.relative_to(repo)}: {exc}", 1)
    target_repo = values.get("IMAGE_REPO", "")
    if not target_repo:
        die(
            "build-image",
            "units/platform/state/pins.env or the host facts must name IMAGE_REPO",
            1,
        )
    base_image = values.get(config.base_var, "")
    engine = values.get("ENGINE") or "podman"
    if shutil.which(engine) is None:
        die("build-image", f"{engine} is not installed; install it or set ENGINE", 1)

    if base_image.endswith(":latest"):
        die(
            "build-image",
            f"{config.base_var} must be a stream tag, not :latest: {base_image}",
            1,
        )
    if "@sha256:" in base_image:
        die(
            "build-image",
            f"{config.base_var} must be a stream tag, not a digest: {base_image}",
            1,
        )
    if ":" not in base_image:
        die(
            "build-image",
            f"{config.base_var} is not a tagged reference: {base_image}",
            1,
        )
    if host == "laptop" and not re.fullmatch(r"quay\.io/fedora/fedora-bootc:[0-9]+", base_image):
        die("build-image", f"BASE_IMAGE is not a fedora-bootc release tag: {base_image}", 1)
    if host == "tang" and not re.fullmatch(
        r"quay\.io/fedora/fedora-iot:[0-9]+-aarch64", base_image
    ):
        die(
            "build-image",
            f"BASE_IMAGE is not a fedora-iot aarch64 release tag: {base_image}",
            1,
        )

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

    cosign_pub = repo / "units/platform/state/containers/cosign.pub"
    if not cosign_pub.is_file() or cosign_pub.stat().st_size == 0:
        die(
            "build-image",
            "units/platform/state/containers/cosign.pub is missing. "
            'Run units/hosts/server/runbook.md, "Sign and publish the image".',
            1,
        )
    try:
        public_key = cosign_pub.read_text(encoding="utf-8")
    except OSError:
        public_key = ""
    if "BEGIN PUBLIC KEY" not in public_key:
        die(
            "build-image",
            "units/platform/state/containers/cosign.pub is not a PEM public key",
            1,
        )

    for variable in config.pins:
        if not values.get(variable):
            die("build-image", f"{variable} is unset in {config.pins_name}", 1)

    revision_proc = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    revision = revision_proc.stdout.strip() if revision_proc.returncode == 0 else ""

    tag = "latest"
    image = f"{target_repo}:{tag}"
    command = [engine, "build"]
    if config.platform:
        command.extend(["--platform", config.platform])
    command.extend(
        ["--build-arg", f"BASE_IMAGE={base_image}", "--build-arg", f"BASE_DIGEST={base_digest}"]
    )
    for variable in config.pins:
        command.extend(["--build-arg", f"{variable}={values[variable]}"])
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
    try:
        temp_context = tempfile.TemporaryDirectory(prefix=f"homelab-build-{host}.")
    except OSError as exc:
        die("build-image", f"cannot create the temporary build context: {exc}", 1)
    try:
        context_dir = Path(temp_context.name)
        try:
            containerfile = stage_build_context(repo, host, rendered, context_dir)
        except ModuleError as exc:
            die("build-image", str(exc), 1)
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
    print(f"next: {engine} push {image}; sign the pushed digest; {config.next_step}")
    return 0


def build_image(args: list[str]) -> int:
    return run_command(_build_image_impl, args)


# --- verify-image ------------------------------------------------------------


def _verify_image_impl(args: list[str]) -> int:
    ref = args[0] if args else ""
    if not ref:
        print(
            "usage: homelab-tooling verify-image <image>@sha256:<digest>",
            file=sys.stderr,
        )
        return 2
    if not re.search(r"@sha256:[0-9a-f]{64}$", ref):
        print(f"verify-image: refusing a floating reference: {ref}", file=sys.stderr)
        return 1
    repo = repo_root()
    public_key = repo / "units/platform/state/containers/cosign.pub"
    if not public_key.is_file() or public_key.stat().st_size == 0:
        print(
            "verify-image: units/platform/state/containers/cosign.pub is missing",
            file=sys.stderr,
        )
        return 1
    for tool in ("cosign", "skopeo"):
        if shutil.which(tool) is None:
            print(
                f"verify-image: {tool} is not installed; install {tool} and re-run "
                f"homelab-tooling verify-image {ref}",
                file=sys.stderr,
            )
            return 1
    proc = subprocess.run(
        ["cosign", "verify", "--key", str(public_key), ref],
        check=False,
    )
    if proc.returncode != 0:
        return proc.returncode
    inspect_proc = subprocess.run(
        ["skopeo", "inspect", "--format", "{{.Digest}}", f"docker://{ref}"],
        stdout=subprocess.PIPE,
        text=True,
        check=False,
    )
    if inspect_proc.returncode != 0:
        return inspect_proc.returncode
    digest = inspect_proc.stdout.strip()
    expected = ref.rsplit("@", 1)[1]
    if digest != expected:
        print(
            f"verify-image: registry digest {digest} differs from {ref}",
            file=sys.stderr,
        )
        return 1
    sig_digest = digest.replace(":", "-", 1)
    sig_ref = f"{ref.rsplit('@', 1)[0]}:{sig_digest}.sig"
    lookaside = subprocess.run(
        ["skopeo", "inspect", "--raw", f"docker://{sig_ref}"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    if lookaside.returncode != 0:
        print(
            f"verify-image: no legacy .sig lookaside for {digest}; bootc cannot verify this image",
            file=sys.stderr,
        )
        return 1
    renderer = repo / "units/platform/state/containers/render-policy.sh"
    policy_proc = subprocess.run(
        [str(renderer), "server"],
        stdout=subprocess.PIPE,
        text=True,
        check=False,
    )
    if policy_proc.returncode != 0:
        return policy_proc.returncode
    try:
        policy = json.loads(policy_proc.stdout)
    except json.JSONDecodeError:
        return 1
    if not isinstance(policy, dict):
        return 1
    default = policy.get("default")
    transports = policy.get("transports")
    if not isinstance(default, list) or not default or not isinstance(default[0], dict):
        return 1
    if default[0].get("type") != "reject":
        return 1
    if not isinstance(transports, dict) or not all(
        isinstance(value, dict) for value in transports.values()
    ):
        return 1
    print(f"verified {ref}")
    print(
        f"install/rollback: sudo bootc switch --enforce-container-sigpolicy {ref} ; "
        "sudo bootc status ; sudo bootc rollback"
    )
    return 0


def verify_image(args: list[str]) -> int:
    return run_command(_verify_image_impl, args)


# --- quadlet-images ----------------------------------------------------------


def _quadlet_usage() -> str:
    return (
        "usage: homelab-tooling quadlet-images "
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
