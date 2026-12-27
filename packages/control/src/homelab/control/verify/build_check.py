"""Static build checks for the committed host Containerfiles and boot contracts.

The module imports the repository's authoritative pins, storage layout, image
catalog and committed layer manifests instead of restating their values.  It is
run from CI/pre-push and from each host Containerfile's discarded validation
stage; the final image carries neither this module nor the tooling tree.
"""

from __future__ import annotations

import glob
import json
import posixpath
import re
import shlex
import sys
import tomllib
from pathlib import Path

from homelab.boot import storage
from homelab.control.inventory import _publish
from homelab.control.inventory._core import ToolError, repo_root, run_command
from homelab.control.inventory.change_impact import (
    EXPECTED_LAPTOP_LAYERS,
    ChangeImpactError,
    layer_findings,
    load_layer_manifests,
)

IMAGE_HOSTS = _publish.HOSTS
HOSTS = (*IMAGE_HOSTS, "tang")
POLICY_REL = "hosts/shared/containers/policy.json"
EXPECTED_POLICY = {"default": [{"type": "insecureAcceptAnything"}]}
FORBIDDEN_ARTIFACTS = (
    "hosts/shared/modules",
    "hosts/shared/hosts.d",
    "hosts/shared/systemd/units",
    "hosts/shared/modules/Containerfile.in",
    "hosts/shared/containers/cosign.pub",
    "hosts/shared/containers/sysext-verity.pem",
    "hosts/shared/containers/policy.d",
    "hosts/shared/containers/registries.d",
    "hosts/shared/containers/render-policy.sh",
    "hosts/shared/containers/10-signed.conf",
    "images/python-base/Containerfile",
    "images/agent-runtime/Containerfile",
    "images/assistant/Containerfile",
    "images/agent-jmap/Containerfile",
    "images/agent-egress/Containerfile",
    "images/browser/Containerfile",
    "hosts/tang/image",
)
SIGNING_TOKENS = ("sigstoreSigned", "signedBy", "keyPath")
COPY_RE = re.compile(r"^(COPY|ADD)\s+(.*)$", re.IGNORECASE)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _instructions(text: str) -> list[str]:
    lines: list[str] = []
    buffer = ""
    for raw in text.splitlines():
        line = raw.rstrip()
        if not buffer and line.lstrip().startswith("#"):
            continue
        if line.endswith("\\"):
            buffer += line[:-1] + " "
            continue
        line = buffer + line
        buffer = ""
        if line.strip():
            lines.append(line.strip())
    if buffer.strip():
        lines.append(buffer.strip())
    return lines


def _stages(text: str) -> list[tuple[str, list[str]]]:
    stages: list[tuple[str, list[str]]] = []
    current = ""
    body: list[str] = []
    for instruction in _instructions(text):
        if re.match(r"^FROM(?:\s|$)", instruction, re.IGNORECASE):
            if current:
                stages.append((current, body))
            current = instruction
            body = []
        elif current:
            body.append(instruction)
    if current:
        stages.append((current, body))
    return stages


def _arg_defaults(text: str) -> dict[str, str]:
    defaults: dict[str, str] = {}
    for instruction in _instructions(text):
        match = re.match(r"^ARG\s+([A-Z0-9_]+)=(.*)$", instruction)
        if match is None:
            continue
        defaults.setdefault(match.group(1), match.group(2).strip().strip('"').strip("'"))
    return defaults


def _copy_tokens(
    text: str, *, include_validation: bool = False
) -> list[tuple[str, list[str], str]]:
    stages = _stages(text)
    results: list[tuple[str, list[str], str]] = []
    for index, (header, body) in enumerate(stages):
        if not include_validation and index == len(stages) - 1 and header.endswith("image"):
            # The final FROM image stage is empty; validation is discarded.
            continue
        if "AS validate" in header:
            continue
        for instruction in body:
            match = COPY_RE.match(instruction)
            if match is None:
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
            results.append((header, values[:-1], values[-1]))
    return results


def _expand_source(repo: Path, token: str) -> list[Path]:
    clean = token.rstrip("/")
    if any(char in clean for char in "*?["):
        return [Path(match) for match in sorted(glob.glob(str(repo / clean)))]
    path = repo / clean
    return [path] if path.exists() else []


def _pins(repo: Path, host: str) -> dict[str, str]:
    try:
        return _publish.host_pins(repo, host)
    except _publish.DerivationError as exc:
        raise ValueError(str(exc)) from exc


def _check_global(repo: Path) -> list[str]:
    problems: list[str] = []
    for relative in FORBIDDEN_ARTIFACTS:
        if (repo / relative).exists():
            problems.append(f"renderer/signing artifact must be absent: {relative}")
    for path in sorted((repo / "hosts/shared").rglob("*.in")):
        if path.is_file():
            problems.append(f"unit template must be absent: {path.relative_to(repo).as_posix()}")
    for host in HOSTS:
        for name in ("modules.txt", "boot-allowlist.toml"):
            rel = f"hosts/{host}/image/{name}"
            if (repo / rel).exists():
                problems.append(f"host selection artifact must be absent: {rel}")
        if (repo / f"hosts/{host}/image/fragments").exists():
            problems.append(f"host fragments must be absent: hosts/{host}/image/fragments")
    policy_path = repo / POLICY_REL
    if not policy_path.is_file():
        problems.append(f"{POLICY_REL} is missing")
    else:
        try:
            policy = json.loads(_read(policy_path))
        except (OSError, json.JSONDecodeError) as exc:
            problems.append(f"{POLICY_REL} is not valid JSON: {exc}")
        else:
            if policy != EXPECTED_POLICY:
                problems.append(f"{POLICY_REL} is not the minimal default-allow policy")
    containers = repo / "hosts/shared/containers"
    if containers.is_dir():
        for path in sorted(containers.rglob("*")):
            if not path.is_file():
                continue
            text = _read(path)
            for token in SIGNING_TOKENS:
                if token in text:
                    rel = path.relative_to(repo).as_posix()
                    problems.append(f"{rel} carries signing policy token {token}")
    build_sh = repo / "hosts/shared/sysext/build.sh"
    if build_sh.is_file():
        text = _read(build_sh)
        for token in ("--key", "--cert", "--private-key", "--certificate", "hosts.d"):
            if token in text:
                problems.append(f"unsigned sysext build script names {token}")
    payload_inputs = repo / "hosts/shared/sysext/payload-inputs.sh"
    if payload_inputs.is_file():
        text = _read(payload_inputs)
        if "hosts.d" in text or "state/modules" in text:
            problems.append("sysext payload inputs still depend on removed renderer artifacts")
    update = repo / "packages/boot/src/homelab/boot/sysext_update.py"
    if update.is_file() and "root=signed" in _read(update):
        problems.append("sysext updater still forces a signed image policy")
    return problems


def _check_containerfile(repo: Path, host: str, pins: dict[str, str]) -> list[str]:
    problems: list[str] = []
    relative = _publish.containerfile_path(host)
    path = repo / relative
    if not path.is_file():
        return [f"{relative} is missing"]
    text = _read(path)
    defaults = _arg_defaults(text)
    base_var = _publish.host_base_var(host)
    expected_base = pins.get(base_var, "")
    if host == "laptop" and pins.get("BASE_IMAGE") != pins.get("EDGE_IMAGE"):
        problems.append("laptop BASE_IMAGE does not match the shared uCore stream")
    expected_args = {
        "BASE_IMAGE": expected_base,
        "UV_IMAGE": pins.get("UV_IMAGE", ""),
        "DEBIAN_IMAGE": pins.get("DEBIAN_IMAGE", ""),
        "PYTHON_VERSION": pins.get("PYTHON_VERSION", ""),
    }
    for name, expected in expected_args.items():
        actual = defaults.get(name)
        if actual is None:
            problems.append(f"{relative} has no ARG {name}= default")
        elif actual != expected:
            problems.append(
                f"{relative} ARG {name} default {actual!r} does not match pins {expected!r}"
            )
    if pins.get("UV_VERSION") and f":{pins['UV_VERSION']}@" not in pins.get("UV_IMAGE", ""):
        problems.append("shared UV_IMAGE does not carry UV_VERSION")
    base = defaults.get("BASE_IMAGE", "")
    if host == "server":
        server_base = pins.get("UCORE_IMAGE", "")
        fallback = server_base if server_base.endswith("-nvidia") else f"{server_base}-nvidia"
        if fallback not in text:
            problems.append(
                "server Containerfile must document the server-only stable-nvidia fallback"
            )
    elif base.endswith("-nvidia"):
        problems.append(f"{host} must not use the server-only stable-nvidia fallback")
    if "ucore-minimal:stable" not in base:
        problems.append(f"{host} base {base!r} is not the uCore minimal stable stream")
    if ":latest" in base or "@sha256:" in base:
        problems.append(f"{host} base must be a stream tag, not :latest or a digest: {base}")

    stages = _stages(text)
    if "bootc container lint" not in text:
        problems.append(f"{relative} is missing bootc container lint")
    validate_headers = [header for header, _body in stages if header.endswith(" AS validate")]
    if len(validate_headers) != 1:
        problems.append(f"{relative} must have one discarded validation stage")
    else:
        validate_index = next(
            index for index, (header, _body) in enumerate(stages) if header.endswith(" AS validate")
        )
        validate_body = "\n".join(stages[validate_index][1])
        if f"build-check {host}" not in validate_body:
            problems.append(f"{relative} validation stage does not run build-check {host}")
        if "PYTHONPATH=/repo/packages/boot/src:/repo/packages/control/src" not in validate_body:
            problems.append(f"{relative} validation stage does not use the repository tooling path")
        if "COPY pyproject.toml uv.lock /repo/" not in validate_body:
            problems.append(f"{relative} validation stage does not copy the workspace manifests")
        for needed in (
            "COPY packages/ /repo/packages/",
            "COPY hosts/ /repo/hosts/",
            "COPY images/ /repo/images/",
            "COPY components/ /repo/components/",
        ):
            if needed not in validate_body:
                problems.append(f"{relative} validation stage is missing {needed}")
        if validate_index != len(stages) - 2 or stages[-1][0] != "FROM image":
            problems.append(f"{relative} final image stage must be FROM image after validation")
    if text.rstrip().splitlines()[-1].strip() != "FROM image":
        problems.append(f"{relative} must end with the final FROM image stage")

    active_copy = _copy_tokens(text)
    for _header, sources, _dest in active_copy:
        for token in sources:
            if token.startswith("/") or "$" in token:
                continue
            if not _expand_source(repo, token):
                problems.append(f"{relative} COPY source does not exist: {token}")
    for header, sources, _dest in active_copy:
        if "AS validate" in header:
            continue
        for source in sources:
            if re.match(
                r"packages/(?:control|proxy|testing|sdlc)(?:/|$)|"
                r"images/(?:recovery|ffsclient|github-capture)(?:/|$)|"
                r"components/(?:/|$)|dotfiles/(?:/|$)",
                source,
            ):
                problems.append(
                    f"{relative} copies a removed image or workspace tooling tree: {source}"
                )
    if "uv sync" in text:
        for line in _instructions(text):
            if "uv sync" in line and "--package homelab-boot" not in line:
                problems.append(f"{relative} syncs more than the homelab-boot package: {line[:80]}")
    if "homelab.control.cli" in text:
        outside = text.replace("homelab.control.cli build-check", "")
        if "homelab.control.cli" in outside:
            # It may appear in the validation command only; the final image RUN
            # assertions must not import the tooling package.
            final_stage = "\n".join(
                "\n".join(body) for header, body in stages if header.endswith(" AS image")
            )
            if "homelab.control.cli" in final_stage:
                problems.append(f"{relative} final image runs homelab.control.cli")

    installed = _installed_paths(repo, text, active_copy)
    copied_files: set[Path] = set()
    for _header, sources, _dest in active_copy:
        for token in sources:
            for source_path in _expand_source(repo, token):
                if source_path.is_dir():
                    copied_files.update(
                        path.resolve() for path in source_path.rglob("*") if path.is_file()
                    )
                elif source_path.is_file():
                    copied_files.add(source_path.resolve())
    unit_files = sorted(
        (
            path
            for path in copied_files
            if path.suffix in {".service", ".timer", ".socket", ".target", ".path", ".mount"}
            and ("systemd" in path.parts or path.suffix in {".service", ".socket", ".timer"})
        ),
        key=lambda item: item.as_posix(),
    )
    shipped_names = {item.name for item in unit_files if item.is_file()}
    for unit in unit_files:
        if not unit.is_file() or unit.suffix not in {
            ".service",
            ".timer",
            ".socket",
            ".target",
            ".path",
            ".mount",
        }:
            continue
        unit_text = _read(unit)
        for match in re.finditer(r"^OnFailure=(.+)$", unit_text, re.MULTILINE):
            target = match.group(1).strip()
            resolved = (
                target.replace("%n", unit.name).split("@", 1)[0] + "@.service"
                if "@" in target
                else target
            )
            if resolved not in shipped_names:
                problems.append(
                    f"{unit.relative_to(repo).as_posix()} fails into missing unit {target}"
                )
        for match in re.finditer(r"^ExecStart=(?:[-@:+!]*)(/[^ \t\r\n]+)", unit_text, re.MULTILINE):
            binary = match.group(1)
            if binary.startswith("/usr/libexec/") and binary not in installed:
                if posixpath.basename(binary) not in text:
                    problems.append(
                        f"{unit.relative_to(repo).as_posix()} runs uninstalled helper {binary}"
                    )
        rel = unit.relative_to(repo).as_posix()
        if (
            unit.suffix == ".timer"
            and (
                rel.startswith("hosts/shared/systemd/")
                or rel.startswith(f"hosts/{host}/boot/systemd/")
            )
            and unit.name not in text
        ):
            problems.append(f"{rel} is not enabled or referenced by {relative}")
    _check_tmpfiles(repo, host, problems)
    return problems


def _installed_paths(
    repo: Path, text: str, active_copy: list[tuple[str, list[str], str]]
) -> set[str]:
    installed: set[str] = set()
    for _header, sources, dest in active_copy:
        if not dest.startswith("/"):
            continue
        if dest.endswith("/"):
            for source in sources:
                for path in _expand_source(repo, source):
                    if path.is_dir():
                        root = path
                        for child in root.rglob("*"):
                            if child.is_file():
                                installed.add(
                                    posixpath.join(dest, child.relative_to(root).as_posix())
                                )
                    else:
                        installed.add(posixpath.join(dest, path.name))
        else:
            installed.add(dest)
    return installed


def _check_tmpfiles(repo: Path, host: str, problems: list[str]) -> None:
    rootfs = repo / f"hosts/{host}/boot/rootfs"
    if not rootfs.is_dir():
        return
    allowed = set(storage.DATASET_MOUNT.values()) | set(storage.STATE_PLAIN_DIRS)
    allowed.update(storage.LIFECYCLE_MOUNT.values())
    allowed.update(storage.HOST_WRITE_ROOTS)
    for path in sorted(rootfs.rglob("*.conf")):
        if "tmpfiles.d" not in path.parts:
            continue
        for line in _read(path).splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            fields = stripped.split()
            if len(fields) < 2 or fields[0] not in {"d", "D", "f", "F", "L", "C", "Z"}:
                continue
            target = fields[1]
            if target.startswith(("/var/lib/state/", "/var/srv/")):
                if target not in allowed and not any(
                    target.startswith(parent.rstrip("/") + "/") for parent in allowed
                ):
                    problems.append(
                        f"{path.relative_to(repo).as_posix()} creates unknown layout path {target}"
                    )


def _check_tang(repo: Path) -> list[str]:
    problems: list[str] = []
    if (repo / "hosts/tang/image").exists():
        problems.append("Tang must not have a bootc image directory")
    for workflow in sorted((repo / ".github/workflows").glob("publish*.yml")):
        text = _read(workflow)
        if re.search(r"\btang\b", text):
            problems.append(
                f"{workflow.relative_to(repo).as_posix()} still references the Tang image pipeline"
            )
    for host in ("server", "edge"):
        if (repo / f"hosts/{host}/layers").exists():
            problems.append(f"{host} must not carry sysext support")
    return problems


def _check_layers(repo: Path) -> list[str]:
    problems: list[str] = []
    layers_root = repo / "hosts/laptop/layers"
    if not layers_root.is_dir():
        return ["laptop sysext layers directory is missing"]
    directories = sorted(path.name for path in layers_root.iterdir() if path.is_dir())
    if tuple(directories) != tuple(sorted(EXPECTED_LAPTOP_LAYERS)):
        problems.append(
            f"laptop layers must be exactly {list(EXPECTED_LAPTOP_LAYERS)}, found {directories}"
        )
    try:
        manifests = load_layer_manifests(repo)
    except ChangeImpactError as exc:
        problems.append(f"layer manifests do not parse: {exc}")
        manifests = []
    laptop_manifests = [manifest for manifest in manifests if manifest.host == "laptop"]
    if sorted(manifest.name for manifest in laptop_manifests) != sorted(EXPECTED_LAPTOP_LAYERS):
        problems.append("laptop layer manifests must match the three committed layers")
    for manifest in laptop_manifests:
        layer_dir = repo / "hosts/laptop/layers" / manifest.name
        if not (layer_dir / "packages.txt").is_file():
            problems.append(f"laptop layer {manifest.name} is missing packages.txt")
        manifest_path = repo / manifest.path
        try:
            data = tomllib.loads(_read(manifest_path))
        except (OSError, tomllib.TOMLDecodeError) as exc:
            problems.append(f"{manifest.path} is malformed: {exc}")
            continue
        requires = data.get("requires", [])
        if not isinstance(requires, list) or any(
            dependency not in {item.name for item in laptop_manifests} for dependency in requires
        ):
            problems.append(f"laptop layer {manifest.name} requires an unknown layer")
    closures = [
        manifest.name
        for manifest in laptop_manifests
        if tomllib.loads((repo / manifest.path).read_text(encoding="utf-8")).get("closure") is True
    ]
    if closures != ["laptop-desktop-runtime"]:
        problems.append("laptop-desktop-runtime must be the single closure layer")
    layers_toml = repo / "hosts/laptop/layers/layers.toml"
    if not layers_toml.is_file():
        problems.append("hosts/laptop/layers/layers.toml is missing")
    else:
        try:
            config = tomllib.loads(_read(layers_toml))
        except tomllib.TOMLDecodeError as exc:
            problems.append(f"laptop layers.toml is malformed: {exc}")
        else:
            if not isinstance(config, dict) or config.get("host") != "laptop":
                problems.append("laptop layers.toml must name host = laptop")
            else:
                configured = {
                    entry.get("name")
                    for entry in config.get("layers", [])
                    if isinstance(entry, dict)
                }
                if configured != set(EXPECTED_LAPTOP_LAYERS):
                    problems.append("laptop layers.toml does not declare exactly the three layers")
    for finding in layer_findings(repo):
        if finding.rule in {"layer-manifest", "layer-etc", "wrong-plane", "layer-collision"}:
            problems.append(finding.message)
    if (layers_root / "laptop-network").exists():
        problems.append("laptop-network layer must be absent")
    return problems


def _check_image_root(host: str, image_root: Path, problems: list[str]) -> None:
    policy = image_root / "etc/containers/policy.json"
    if not policy.is_file():
        problems.append("image root is missing /etc/containers/policy.json")
    else:
        try:
            document = json.loads(_read(policy))
        except json.JSONDecodeError as exc:
            problems.append(f"image root policy.json is invalid: {exc}")
        else:
            if document != EXPECTED_POLICY:
                problems.append("image root policy.json is not the minimal default-allow policy")
    venv = image_root / "usr/libexec/homelab/venv"
    python_bin = venv / "bin/python"
    if not python_bin.is_file() and not python_bin.is_symlink():
        problems.append("image root has no homelab-boot venv python")
    site = list(venv.glob("lib/python*/site-packages/homelab"))
    for directory in site:
        for forbidden in (
            "control",
            "proxy",
            "testing",
            "sdlc",
            "dotfiles",
            "recovery",
            "server",
            "edge",
            "laptop",
            "tooling",
            "platform",
        ):
            if (directory / forbidden).exists():
                problems.append(f"image root venv contains homelab.{forbidden}")
    if venv.exists():
        for check in sorted(venv.rglob("check*.py")):
            problems.append(f"image root venv contains check module {check.name}")
    if (venv / "bin/homelab-control").exists():
        problems.append("image root venv carries the homelab-control entry point")
    homelab_site = list(venv.glob("lib/python*/site-packages/homelab"))
    for directory in homelab_site:
        for check in sorted(directory.rglob("check*.py")):
            problems.append(f"image root homelab package ships check code {check.name}")
    if host == "laptop":
        if not (image_root / "usr/share/homelab/sysext/layers.toml").is_file():
            problems.append("laptop image root lacks /usr/share/homelab/sysext/layers.toml")
        if not (image_root / "usr/libexec/sysext-update").is_file():
            problems.append("laptop image root lacks /usr/libexec/sysext-update")


def check_host(repo: Path, host: str, image_root: Path | None = None) -> list[str]:
    """Return every build-check finding for one host (empty means green)."""
    if host not in HOSTS:
        raise ValueError(f"unknown host: {host}")
    repo = repo.resolve()
    problems = _check_global(repo)
    if host == "tang":
        problems.extend(_check_tang(repo))
    else:
        try:
            pins = _pins(repo, host)
        except ValueError as exc:
            return [*problems, str(exc)]
        for key in (_publish.host_base_var(host), "UV_IMAGE", "DEBIAN_IMAGE", "PYTHON_VERSION"):
            if not pins.get(key):
                problems.append(f"pins.env does not declare {key}")
        if host == "laptop" and not re.fullmatch(r"[0-9]+", pins.get("FEDORA_VERSION", "")):
            problems.append("laptop pins.env does not declare a numeric FEDORA_VERSION")
        problems.extend(_check_containerfile(repo, host, pins))
        if host in ("server", "edge"):
            if (repo / f"hosts/{host}/layers").exists():
                problems.append(f"{host} must not carry sysext support")
        if host == "laptop":
            problems.extend(_check_layers(repo))
        if image_root is not None:
            _check_image_root(host, image_root, problems)
    return problems


def _usage() -> str:
    return (
        "usage: homelab-control build-check <server|edge|laptop|tang> "
        "[--repo DIR] [--image-root DIR]"
    )


def _build_check_impl(args: list[str]) -> int:
    host = ""
    repo_value = ""
    image_root_value = ""
    index = 0
    while index < len(args):
        arg = args[index]
        if arg in ("-h", "--help"):
            print(_usage())
            return 0
        if arg == "--repo":
            if index + 1 >= len(args) or not args[index + 1]:
                raise ToolError("build-check: --repo needs a directory", 2)
            repo_value = args[index + 1]
            index += 2
            continue
        if arg == "--image-root":
            if index + 1 >= len(args) or not args[index + 1]:
                raise ToolError("build-check: --image-root needs a directory", 2)
            image_root_value = args[index + 1]
            index += 2
            continue
        if arg.startswith("-"):
            raise ToolError(f"build-check: unknown argument: {arg}", 2)
        if host:
            raise ToolError(f"build-check: unexpected argument: {arg}", 2)
        host = arg
        index += 1
    if not host:
        raise ToolError(_usage(), 2)
    if host not in HOSTS:
        raise ToolError(f"build-check: unknown host: {host}", 2)
    repo = Path(repo_value).resolve() if repo_value else repo_root()
    if not (repo / "hosts").is_dir():
        raise ToolError(f"build-check: {repo} is not a repository root", 2)
    image_root = Path(image_root_value).resolve() if image_root_value else None
    if image_root is not None and not image_root.is_dir():
        raise ToolError(f"build-check: image root {image_root} is not a directory", 2)
    problems = check_host(repo, host, image_root)
    if problems:
        for problem in problems:
            print(f"build-check: {host}: {problem}", file=sys.stderr)
        return 1
    print(
        f"build-check: {host}: passed ({len(IMAGE_HOSTS) if host != 'tang' else 1} host contract)"
    )
    return 0


def build_check(args: list[str]) -> int:
    return run_command(_build_check_impl, args)


COMMANDS = {"build-check": build_check}
