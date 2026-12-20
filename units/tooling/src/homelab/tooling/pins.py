"""`refresh-pins`: resolve the moving references behind one host's pins file."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from homelab.tooling._core import die, load_shell_env, repo_root, run_command

NYM_REPO = "nymtech/nym-vpn-client"
WRITABLE_PIN_KEYS = ("NYM_VERSION", "NYM_SHA256_AMD64", "NYM_SHA256_ARM64")

# Bounded HTTPS fetches: ftp/registry stalls are capped so a watcher fails
# instead of spending its whole timeout on a dead connection.
curl_opts = [
    "--fail",
    "--silent",
    "--show-error",
    "--location",
    "--proto",
    "=https",
    "--retry",
    "3",
    "--connect-timeout",
    "10",
    "--max-time",
    "300",
]


def _help() -> str:
    return """Resolve the moving upstream references behind one host's pins file.

  homelab-tooling refresh-pins [server|edge|laptop]            # print <tag>@<digest>
  homelab-tooling refresh-pins [server|edge|laptop] --check    # report drift: 0 current, 1 drift, 2 error
  homelab-tooling refresh-pins [server|edge|laptop] --write    # move the pins that may move"""


def _usage() -> str:
    return "usage: homelab-tooling refresh-pins [server|edge|laptop] [--check|--write]"


def _version_key(version: str) -> tuple[tuple[int, str], ...]:
    parts: list[tuple[int, str]] = []
    for piece in re.findall(r"[0-9]+|[A-Za-z]+", version):
        if piece.isdigit():
            parts.append((0, f"{int(piece):020d}"))
        else:
            parts.append((1, piece))
    return tuple(parts)


def _curl(
    arguments: list[str],
    failure: str,
) -> str:
    proc = subprocess.run(
        ["curl", *arguments],
        stdout=subprocess.PIPE,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        die("refresh-pins", failure, 2)
    return proc.stdout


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


def _nym_latest(pins: dict[str, str]) -> str:
    if shutil.which("curl") is None:
        die("refresh-pins", "curl is not installed", 2)
    api_headers = ["-H", "Accept: application/vnd.github+json"]
    token = pins.get("GITHUB_TOKEN", "")
    if token:
        api_headers += ["-H", f"Authorization: Bearer {token}"]
    releases_text = _curl(
        [
            *curl_opts,
            *api_headers,
            f"https://api.github.com/repos/{NYM_REPO}/releases?per_page=30",
        ],
        f"cannot list {NYM_REPO} releases",
    )
    try:
        releases = json.loads(releases_text)
    except json.JSONDecodeError:
        die("refresh-pins", f"cannot list {NYM_REPO} releases", 2)
    candidates: list[tuple[str, str]] = []
    for release in releases if isinstance(releases, list) else []:
        if not isinstance(release, dict):
            continue
        if release.get("draft") or release.get("prerelease"):
            continue
        tag = str(release.get("tag_name", ""))
        if not re.fullmatch(r"nym-vpn-v[0-9]+\.[0-9]+\.[0-9]+", tag):
            continue
        assets = release.get("assets") or []
        has_linux = any(
            re.search(r"_linux_x86_64\.tar\.gz$", str(asset.get("name", "")))
            for asset in assets
            if isinstance(asset, dict)
        )
        if not has_linux:
            continue
        candidates.append((tag, str(release.get("published_at", ""))))
    if not candidates:
        die("refresh-pins", f"no stable {NYM_REPO} release carries a Linux tarball", 2)
    candidates.sort(key=lambda item: item[1], reverse=True)
    nym_tag = candidates[0][0]
    if not re.fullmatch(r"nym-vpn-v[0-9]+\.[0-9]+\.[0-9]+", nym_tag):
        die("refresh-pins", f"no stable {NYM_REPO} release carries a Linux tarball", 2)
    nym_latest = nym_tag.removeprefix("nym-vpn-v")

    pinned = pins.get("NYM_VERSION", "")
    if pinned != nym_latest and _version_key(pinned) >= _version_key(nym_latest):
        die(
            "refresh-pins",
            f"pinned {pinned} is newer than {nym_latest}; not downgrading",
            2,
        )

    sums_text = _curl(
        [
            *curl_opts,
            f"https://github.com/{NYM_REPO}/releases/download/{nym_tag}/checksums.txt",
        ],
        f"cannot read {nym_tag} checksums.txt",
    )
    checksums: list[tuple[str, str]] = []
    for line in sums_text.splitlines():
        fields = line.split()
        if len(fields) >= 2:
            checksums.append((fields[0], fields[1]))

    def hash_of(name: str) -> str:
        matches = [digest for digest, filename in checksums if filename == name]
        if len(matches) != 1 or not re.fullmatch(r"[0-9a-f]{64}", matches[0]):
            die(
                "refresh-pins",
                f"{nym_tag} checksums.txt has no usable hash for a core tarball",
                2,
            )
        return matches[0]

    hash_of(f"nym-vpn-core-v{nym_latest}_linux_x86_64.tar.gz")
    hash_of(f"nym-vpn-core-v{nym_latest}_linux_aarch64.tar.gz")
    pins["_NYM_LATEST"] = nym_latest
    pins["_NYM_TAG"] = nym_tag
    pins["_NYM_AMD64"] = hash_of(f"nym-vpn-core-v{nym_latest}_linux_x86_64.tar.gz")
    pins["_NYM_ARM64"] = hash_of(f"nym-vpn-core-v{nym_latest}_linux_aarch64.tar.gz")
    return nym_latest


def _find_pins_file(repo: Path, host: str) -> Path:
    if host in ("server", "edge"):
        return repo / "units/platform/state/pins.env"
    return repo / "units/hosts/laptop/state/pins.env"


def _rewrite_pins(path: Path, updates: dict[str, str]) -> None:
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    output: list[str] = []
    for line in lines:
        if line.endswith("\r\n"):
            newline = "\r\n"
            content = line[:-2]
        elif line.endswith("\n"):
            newline = "\n"
            content = line[:-1]
        else:
            newline = "\n"
            content = line
        replaced = False
        for key, value in updates.items():
            if content.startswith(f"{key}="):
                output.append(f"{key}={value}{newline}")
                replaced = True
                break
        if not replaced:
            output.append(line)
    path.write_text("".join(output), encoding="utf-8")


def _refresh_pins_impl(args: list[str]) -> int:
    host = ""
    mode = "print"
    for arg in args:
        if arg in ("--check", "--write"):
            if mode != "print":
                die("refresh-pins", "--check and --write are one at a time", 2)
            mode = arg.removeprefix("--")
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
        fedora_version = pins.get("FEDORA_VERSION", "")
        if base != f"quay.io/fedora/fedora-bootc:{fedora_version}":
            die(
                "refresh-pins",
                f"BASE_IMAGE is not the fedora-bootc:{fedora_version} release tag: {base}",
                2,
            )

    digest = _check_skopeo(repo, base, "refresh-pins")
    nym_latest = ""
    if host == "laptop":
        nym_latest = _nym_latest(pins)
    nym_version = pins.get("NYM_VERSION", "")
    drift = host == "laptop" and nym_version != nym_latest

    if mode == "print":
        if not digest:
            print(base)
        else:
            print(f"{base}@{digest}")
    elif mode == "check":
        if host != "laptop":
            print(f"{pins_name}: current (base {base} resolves to {digest or 'unresolved'})")
            return 0
        if not drift:
            print(
                f"{pins_name}: current (nym {nym_version}; base {base} resolves to "
                f"{digest or 'unresolved'})"
            )
            return 0
        print(f"{pins_name}: newer NymVPN release available")
        print(f"  pinned:  {nym_version}")
        print(f"  current: {nym_latest}")
        return 1
    else:
        if host != "laptop":
            print(
                f"refresh-pins: {pins_name} tracks the tag; nothing to write",
                file=sys.stderr,
            )
            return 0
        if not drift:
            print(f"{pins_name}: unchanged (nym {nym_version})")
            return 0
        text = pins_file.read_text(encoding="utf-8")
        for key in WRITABLE_PIN_KEYS:
            if not re.search(rf"^{re.escape(key)}=", text, re.MULTILINE):
                die("refresh-pins", f"{pins_name} has no {key} line", 2)
        updates = {
            "NYM_VERSION": pins["_NYM_LATEST"],
            "NYM_SHA256_AMD64": pins["_NYM_AMD64"],
            "NYM_SHA256_ARM64": pins["_NYM_ARM64"],
        }
        _rewrite_pins(pins_file, updates)
        print(f"{pins_name}: NYM_VERSION={pins['_NYM_LATEST']}")
    return 0


def refresh_pins(args: list[str]) -> int:
    return run_command(_refresh_pins_impl, args)


COMMANDS = {"refresh-pins": refresh_pins}
