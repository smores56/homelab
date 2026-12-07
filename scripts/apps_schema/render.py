"""Render Quadlets and plan.json from validated definitions."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

from .plan import (
    DATA_ROOT,
    INTERNAL_NETWORK,
    MARKER,
    mcs_levels,
    project_ids,
    quadlet_network,
    render_plan,
    stable_ports,
)
from .validate import scan
from .verify import owned

APPS_POLICY = "/usr/share/homelab/apps-policy.json"
#: Resource limits are properties of each rendered app unit. They used to live in
#: a drop-in on `user-<uid>.slice`, which stopped applying the moment sysusers
#: allocated a different id; per app they cannot. MemoryHigh is the ceiling the
#: kernel reclaims against and MemoryMax the hard one, so the tenant's total is
#: bounded by what it runs rather than by a slice nobody could name.
MEMORY_HIGH = "768M"
MEMORY_MAX = "1G"
TASKS_MAX = 256
CPU_QUOTA = "200%"
TIMEOUT_START = 120


def render_unit(name: str, data: dict[str, Any], loopback: int, level: tuple[int, int]) -> str:
    first, second = level
    lines = [
        f"# Rendered from apps/{name}/app.toml by scripts/apps-schema.py. Do not edit:",
        "# the deploy renders this again from the fetched commit and rejects drift.",
        "[Unit]",
        f"Description=apps tenant app: {name}",
        # Not a Condition: a missing mount must fail the unit loudly, not skip it.
        f"AssertPathIsMountPoint={DATA_ROOT}",
        "",
        "[Container]",
        f"Image={data['image']}",
        # Every tag floats: podman pulls a moved tag and restarts only this
        # container, and `podman auto-update --rollback` puts the previous image
        # back when the new one does not start.
        "AutoUpdate=registry",
        f"ContainerName=app-{name}",
        f"Network={quadlet_network(data['egress'])}",
        f"Volume={DATA_ROOT}/{name}:/data:Z",
        "ReadOnly=true",
        # The tenant may run any tagged image; the schema refuses digests.
        # The policy is root-owned and named here, so the tenant cannot widen
        # or narrow it by editing its own home.
        f"PodmanArgs=--signature-policy={APPS_POLICY}",
        "NoNewPrivileges=true",
        "DropCapability=ALL",
        # Around Linux 5.7 an unprivileged user may bind 1024 and up in its
        # own namespace; the drop above takes CAP_NET_BIND_SERVICE away, and
        # rootless podman is still subject to the initial netns sysctl, so
        # an image listening on a low port would exit with EACCES.
        # Lowering the threshold for this container's namespace keeps every
        # capability dropped and still makes any declared port legal.
        "Sysctl=net.ipv4.ip_unprivileged_port_start=0",
        f"SecurityLabelLevel=s0:c{first},c{second}",
    ]
    for key in sorted(data.get("env", {})):
        lines.append(f"Environment={key}={data['env'][key]}")
    if data.get("secrets"):
        # crun 1.31 stopped creating a mounted secret's mount point on a
        # read-only rootfs, so the directory the secret lands in is a tmpfs
        # (podman #30301).
        lines.append("Tmpfs=/run/secrets:rw,nosuid,nodev,mode=0755")
    for secret in sorted(data.get("secrets", [])):
        lines.append(f"Secret=app-{name}-{secret},type=mount,target=/run/secrets/{secret}")
    lines += [
        "",
        "[Service]",
        "Restart=on-failure",
        f"TimeoutStartSec={TIMEOUT_START}",
        f"MemoryHigh={MEMORY_HIGH}",
        f"MemoryMax={MEMORY_MAX}",
        f"TasksMax={TASKS_MAX}",
        f"CPUQuota={CPU_QUOTA}",
        "",
        "[Install]",
        "WantedBy=default.target",
    ]
    return "\n".join(lines) + "\n"


def render_network() -> str:
    return (
        f'{MARKER} The tenant internal network for egress = "none". Do not edit.\n'
        "[Unit]\n"
        "Description=apps tenant internal network\n"
        "\n"
        "[Network]\n"
        # The unit stem would otherwise become `systemd-apps`, while every
        # consumer names the network `apps`.
        f"NetworkName={INTERNAL_NETWORK}\n"
        # No route out of the namespace; the app still listens for the ingress
        # proxy, which reaches it from inside this namespace.
        "Internal=true\n"
    )


def render_files(definitions: list[tuple[str, dict[str, Any]]]) -> dict[str, str]:
    names = [name for name, _ in definitions]
    ports = stable_ports(names)
    levels = mcs_levels(names)
    projects = project_ids(names)
    files: dict[str, str] = {}
    plan: dict[str, Any] = {}
    for name, data in definitions:
        files[f"{name}.container"] = render_unit(name, data, ports[name], levels[name])
        plan[name] = render_plan(name, data, ports[name], levels[name], projects[name])
    if any(data["egress"] == "none" for _, data in definitions):
        files[f"{INTERNAL_NETWORK}.network"] = render_network()
    files["plan.json"] = json.dumps({"version": 1, "apps": plan}, indent=2, sort_keys=True) + "\n"
    return files


def render(
    root: Path, out: Path, secrets: Path | None, check: bool, allow_empty: bool = False
) -> int:
    problems, definitions = scan(root, secrets)
    if problems:
        # A rejected tree renders nothing: a partial tenant is worse than none.
        for problem in problems:
            print(problem)
        return 1
    if not definitions and not allow_empty:
        # The default stays: an empty `apps/` is far more often a mistyped root
        # or a half-extracted tree than an operator emptying the tenant, and the
        # caller that really means it says so with --allow-empty.
        print(
            f"{root}/apps: no app definitions; refusing to render an empty tenant "
            "(pass --allow-empty to empty it)",
            file=sys.stderr,
        )
        return 1

    files = render_files(definitions)

    # The deploy writes as root into a directory the tenant owns; a symlink
    # there could redirect the write into the rootful generator's directory.
    if out.is_symlink():
        print(f"{out}: --out must not be a symlink", file=sys.stderr)
        return 1
    if out.exists() and not out.is_dir():
        print(f"{out}: --out must be a directory", file=sys.stderr)
        return 1

    if check:
        drifted = []
        for filename, content in sorted(files.items()):
            target = out / filename
            if not target.is_file():
                drifted.append(f"{filename}: missing")
            elif target.read_text(encoding="utf-8") != content:
                drifted.append(f"{filename}: differs")
        if out.is_dir():
            for extra in sorted(p for p in out.iterdir() if p.suffix in {".container", ".network"}):
                if extra.name not in files:
                    drifted.append(f"{extra.name}: no longer defined")
        for line in drifted:
            print(f"drift: {line}")
        return 1 if drifted else 0

    # Preflight before touching anything: a managed name that is not a regular
    # file, or a unit in the target directory this renderer did not write, is an
    # error rather than something to overwrite or delete.
    for filename in files:
        target = out / filename
        if target.exists() and not target.is_file():
            print(f"{target}: exists and is not a regular file", file=sys.stderr)
            return 1
    stale: list[Path] = []
    if out.is_dir():
        for entry in sorted(out.iterdir()):
            if entry.suffix not in {".container", ".network"} or entry.name in files:
                continue
            if not owned(entry):
                print(
                    f"{entry}: not rendered by this tool; refusing to manage {out}", file=sys.stderr
                )
                return 1
            stale.append(entry)

    out.mkdir(parents=True, exist_ok=True)
    for filename, content in sorted(files.items()):
        target = out / filename
        handle = tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=out, prefix=f".{filename}.", delete=False
        )
        try:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        finally:
            handle.close()
        os.replace(handle.name, target)
    for entry in stale:
        entry.unlink()
    return 0
