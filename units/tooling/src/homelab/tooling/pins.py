"""`refresh-pins`: resolve the moving tag behind one host's pins file."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from homelab.tooling._core import die, load_shell_env, repo_root, run_command


def _help() -> str:
    return """Resolve the moving base tag behind one host's pins file.

  homelab-tooling refresh-pins [server|edge|laptop]            # print <tag>@<digest>
  homelab-tooling refresh-pins [server|edge|laptop] --check    # report status: 0 current, 2 error"""


def _usage() -> str:
    return "usage: homelab-tooling refresh-pins [server|edge|laptop] [--check]"


def _check_skopeo(repo: Path, base: str, prefix: str) -> str:
    del repo
    if shutil.which("skopeo") is None:
        print(
            f"{prefix}: skopeo is not installed; install skopeo to read {base}'s digest",
            file=sys.stderr,
        )
        print(
            f"{prefix}: the base is a tag ({base}); no pin needs refreshing",
            file=sys.stderr,
        )
        return ""
    proc = subprocess.run(
        ["skopeo", "inspect", "--format", "{{.Digest}}", f"docker://{base}"],
        stdout=subprocess.PIPE,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        die("refresh-pins", f"cannot read {base} from the registry; a build would fail here too", 2)
    digest = proc.stdout.strip()
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        die(
            "refresh-pins",
            f"the registry returned no usable digest for {base}: {digest}",
            2,
        )
    return digest


def _find_pins_file(repo: Path, host: str) -> Path:
    if host in ("server", "edge"):
        return repo / "units/platform/state/pins.env"
    return repo / "units/hosts/laptop/state/pins.env"


def _refresh_pins_impl(args: list[str]) -> int:
    host = ""
    check = False
    for arg in args:
        if arg == "--check":
            if check:
                die("refresh-pins", "--check is given once", 2)
            check = True
        elif arg in ("server", "edge", "laptop"):
            if host:
                die("refresh-pins", f"one host at a time (already {host})", 2)
            host = arg
        elif arg in ("-h", "--help"):
            print(_help())
            return 0
        else:
            print(_usage(), file=sys.stderr)
            return 2
    host = host or "server"
    repo = repo_root()
    pins_file = _find_pins_file(repo, host)
    try:
        pins_name = pins_file.relative_to(repo).as_posix()
    except ValueError:
        pins_name = str(pins_file)
    try:
        pins = load_shell_env(pins_file, os.environ)
    except (OSError, ValueError) as exc:
        die("refresh-pins", f"cannot read {pins_name}: {exc}", 2)

    base_var = (
        "UCORE_IMAGE" if host == "server" else "EDGE_IMAGE" if host == "edge" else "BASE_IMAGE"
    )
    base = pins.get(base_var, "")
    if base.endswith(":latest"):
        die("refresh-pins", f"{base_var} must be a stream tag, not :latest: {base}", 2)
    if "@sha256:" in base:
        die("refresh-pins", f"{base_var} must be a stream tag, not a digest: {base}", 2)
    if ":" not in base:
        die("refresh-pins", f"{base_var} is not a tagged reference: {base}", 2)
    if host == "laptop":
        shared_file = repo / "units/platform/state/pins.env"
        try:
            shared = load_shell_env(shared_file, os.environ)
        except (OSError, ValueError) as exc:
            die("refresh-pins", f"cannot read units/platform/state/pins.env: {exc}", 2)
        expected = shared.get("UCORE_IMAGE", "")
        if base != expected:
            die(
                "refresh-pins",
                f"BASE_IMAGE must match the shared uCore stream {expected}: {base}",
                2,
            )

    digest = _check_skopeo(repo, base, "refresh-pins")
    if check:
        print(f"{pins_name}: current (base {base} resolves to {digest or 'unresolved'})")
    elif not digest:
        print(base)
    else:
        print(f"{base}@{digest}")
    return 0


def refresh_pins(args: list[str]) -> int:
    return run_command(_refresh_pins_impl, args)


COMMANDS = {"refresh-pins": refresh_pins}
