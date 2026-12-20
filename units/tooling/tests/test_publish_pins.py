"""refresh-pins resolves moving references and rewrites only the NymVPN pin."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
SRC = REPO / "units" / "tooling" / "src"
DIGEST = "sha256:" + "c" * 64
SHARED_PINS = """\
# shared pins
UCORE_TAG=stable
UCORE_IMAGE=ghcr.io/ublue-os/ucore:${UCORE_TAG}
EDGE_IMAGE=ghcr.io/ublue-os/ucore:stable
"""
LAPTOP_PINS = """\
# laptop pins
FEDORA_VERSION=45
BASE_IMAGE=quay.io/fedora/fedora-bootc:${{FEDORA_VERSION}}
NYM_VERSION=1.0.0
NYM_SHA256_AMD64={old_amd}
NYM_SHA256_ARM64={old_arm}
TAILSCALE_VERSION=1.0.0
"""
OLD_AMD = "0" * 64
OLD_ARM = "1" * 64
NEW_AMD = "a" * 64
NEW_ARM = "b" * 64


def write_executable(path: Path, body: str) -> None:
    path.write_text(body, encoding="utf-8")
    path.chmod(0o755)


def run_cli(
    args: list[str],
    *,
    cwd: Path,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    full_env = os.environ.copy()
    full_env.pop("GITHUB_OUTPUT", None)
    full_env["PYTHONPATH"] = str(SRC)
    if env:
        full_env.update(env)
    return subprocess.run(
        [sys.executable, "-m", "homelab.tooling.cli", *args],
        cwd=cwd,
        env=full_env,
        text=True,
        capture_output=True,
        check=False,
    )


def minimal_path(tmp_path: Path, extra: dict[str, str] | None = None) -> Path:
    bin_dir = tmp_path / "path-bin"
    bin_dir.mkdir(exist_ok=True)
    git = shutil.which("git")
    assert git
    link = bin_dir / "git"
    if not link.exists():
        link.symlink_to(git)
    for name, body in (extra or {}).items():
        write_executable(bin_dir / name, body)
    return bin_dir


@pytest.fixture()
def pins_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "units/platform/state").mkdir(parents=True)
    (repo / "units/hosts/laptop/state").mkdir(parents=True)
    (repo / "units/platform/state/pins.env").write_text(SHARED_PINS, encoding="utf-8")
    (repo / "units/hosts/laptop/state/pins.env").write_text(
        LAPTOP_PINS.format(old_amd=OLD_AMD, old_arm=OLD_ARM), encoding="utf-8"
    )
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    return repo


def fake_skopeo_body() -> str:
    return (
        "#!/bin/sh\n"
        'if [ "${SKOPEO_FAIL:-0}" = "1" ]; then exit 1; fi\n'
        'printf "%s\\n" "${SKOPEO_DIGEST:-' + DIGEST + '}"\n'
    )


def fake_curl_body() -> str:
    return (
        "#!/bin/sh\n"
        'printf "%s\\n" "$*" >> "$CURL_LOG"\n'
        'for arg in "$@"; do url=$arg; done\n'
        'case "$url" in\n'
        '  *"/releases?per_page=30")\n'
        '    while IFS= read -r line || [ -n "$line" ]; do printf "%s\\n" "$line"; done < "$FAKE_RELEASES" ;;\n'
        "  *checksums.txt)\n"
        '    while IFS= read -r line || [ -n "$line" ]; do printf "%s\\n" "$line"; done < "$FAKE_SUMS" ;;\n'
        "  *) exit 22 ;;\n"
        "esac\n"
    )


def write_laptop_release(
    tmp_path: Path,
    *,
    releases: list[dict[str, object]] | None = None,
    sums: str | None = None,
) -> tuple[Path, Path]:
    if releases is None:
        releases = [
            {
                "tag_name": "nym-vpn-v1.1.0",
                "draft": False,
                "prerelease": False,
                "published_at": "2026-12-01T00:00:00Z",
                "assets": [{"name": "nym-vpn-core-v1.1.0_linux_x86_64.tar.gz"}],
            },
            {
                "tag_name": "nym-vpn-v2.0.0",
                "draft": True,
                "prerelease": False,
                "published_at": "2026-12-09T00:00:00Z",
                "assets": [{"name": "nym-vpn-core-v2.0.0_linux_x86_64.tar.gz"}],
            },
            {
                "tag_name": "nym-vpn-v1.2.0",
                "draft": False,
                "prerelease": True,
                "published_at": "2026-12-08T00:00:00Z",
                "assets": [{"name": "nym-vpn-core-v1.2.0_linux_x86_64.tar.gz"}],
            },
            {
                "tag_name": "nym-vpn-v1.3.0",
                "draft": False,
                "prerelease": False,
                "published_at": "2026-12-10T00:00:00Z",
                "assets": [{"name": "only.apk"}],
            },
            {
                "tag_name": "nym-vpn-v1.0.5",
                "draft": False,
                "prerelease": False,
                "published_at": "2026-11-01T00:00:00Z",
                "assets": [{"name": "nym-vpn-core-v1.0.5_linux_x86_64.tar.gz"}],
            },
        ]
    if sums is None:
        sums = (
            f"{NEW_AMD}  nym-vpn-core-v1.1.0_linux_x86_64.tar.gz\n"
            f"{NEW_ARM}  nym-vpn-core-v1.1.0_linux_aarch64.tar.gz\n"
        )
    releases_file = tmp_path / "releases.json"
    sums_file = tmp_path / "checksums.txt"
    releases_file.write_text(json.dumps(releases), encoding="utf-8")
    sums_file.write_text(sums, encoding="utf-8")
    return releases_file, sums_file


def laptop_env(
    tmp_path: Path,
    releases_file: Path,
    sums_file: Path,
    *,
    path: Path,
) -> dict[str, str]:
    return {
        "PATH": str(path),
        "FAKE_RELEASES": str(releases_file),
        "FAKE_SUMS": str(sums_file),
        "CURL_LOG": str(tmp_path / "curl.log"),
        "SKOPEO_DIGEST": DIGEST,
    }


def test_help_usage_and_flag_conflicts(pins_repo: Path, tmp_path: Path) -> None:
    path = minimal_path(tmp_path)
    env = {"PATH": str(path)}
    help_proc = run_cli(["refresh-pins", "--help"], cwd=pins_repo, env=env)
    assert help_proc.returncode == 0
    assert "homelab-tooling refresh-pins [server|edge|laptop]" in help_proc.stdout
    assert "--check" in help_proc.stdout
    assert "--write" in help_proc.stdout
    for args, fragment in (
        (["refresh-pins", "nosuch"], "usage: homelab-tooling refresh-pins"),
        (["refresh-pins", "server", "laptop"], "one host at a time"),
        (["refresh-pins", "--check", "--write"], "--check and --write are one at a time"),
    ):
        proc = run_cli(args, cwd=pins_repo, env=env)
        assert proc.returncode == 2, args
        assert fragment in proc.stderr


def test_host_without_skopeo_prints_tag_and_never_writes(pins_repo: Path, tmp_path: Path) -> None:
    path = minimal_path(tmp_path)
    env = {"PATH": str(path)}
    printed = run_cli(["refresh-pins", "server"], cwd=pins_repo, env=env)
    assert printed.returncode == 0, printed.stderr
    assert printed.stdout.strip() == "ghcr.io/ublue-os/ucore:stable"
    assert "skopeo is not installed" in printed.stderr
    checked = run_cli(["refresh-pins", "server", "--check"], cwd=pins_repo, env=env)
    assert checked.returncode == 0
    assert "resolves to unresolved" in checked.stdout
    wrote = run_cli(["refresh-pins", "server", "--write"], cwd=pins_repo, env=env)
    assert wrote.returncode == 0
    assert "nothing to write" in wrote.stderr
    edge = run_cli(["refresh-pins", "edge", "--check"], cwd=pins_repo, env=env)
    assert edge.returncode == 0
    assert "base ghcr.io/ublue-os/ucore:stable resolves to unresolved" in edge.stdout


def test_host_with_skopeo_prints_resolved_digest(pins_repo: Path, tmp_path: Path) -> None:
    path = minimal_path(tmp_path, {"skopeo": fake_skopeo_body()})
    env = {"PATH": str(path), "SKOPEO_DIGEST": DIGEST}
    printed = run_cli(["refresh-pins", "server"], cwd=pins_repo, env=env)
    assert printed.returncode == 0, printed.stderr
    assert printed.stdout.strip() == f"ghcr.io/ublue-os/ucore:stable@{DIGEST}"
    checked = run_cli(["refresh-pins", "server", "--check"], cwd=pins_repo, env=env)
    assert checked.returncode == 0
    assert f"resolves to {DIGEST}" in checked.stdout

    fail = run_cli(["refresh-pins", "server"], cwd=pins_repo, env={**env, "SKOPEO_FAIL": "1"})
    assert fail.returncode == 2
    assert "cannot read ghcr.io/ublue-os/ucore:stable from the registry" in fail.stderr
    bad = run_cli(["refresh-pins", "server"], cwd=pins_repo, env={**env, "SKOPEO_DIGEST": "nope"})
    assert bad.returncode == 2
    assert "no usable digest" in bad.stderr


def test_base_tag_refusals(pins_repo: Path, tmp_path: Path) -> None:
    path = minimal_path(tmp_path, {"skopeo": fake_skopeo_body()})
    env = {"PATH": str(path), "SKOPEO_DIGEST": DIGEST}
    shared = pins_repo / "units/platform/state/pins.env"
    original = shared.read_text()
    try:
        for value, fragment in (
            ("ghcr.io/x/ucore:latest", "must be a stream tag, not :latest"),
            ("ghcr.io/x/ucore@sha256:abc", "must be a stream tag, not a digest"),
            ("ustream", "is not a tagged reference"),
        ):
            shared.write_text(original.replace("ghcr.io/ublue-os/ucore:${UCORE_TAG}", value))
            proc = run_cli(["refresh-pins", "server"], cwd=pins_repo, env=env)
            assert proc.returncode == 2, value
            assert fragment in proc.stderr
    finally:
        shared.write_text(original)

    laptop = pins_repo / "units/hosts/laptop/state/pins.env"
    laptop_original = laptop.read_text()
    try:
        laptop.write_text(
            laptop_original.replace(
                "quay.io/fedora/fedora-bootc:${FEDORA_VERSION}",
                "quay.io/fedora/fedora-bootc:44",
            )
        )
        proc = run_cli(["refresh-pins", "laptop"], cwd=pins_repo, env=env)
        assert proc.returncode == 2
        assert "BASE_IMAGE is not the fedora-bootc:45 release tag" in proc.stderr
    finally:
        laptop.write_text(laptop_original)


def test_laptop_print_check_and_write_move_only_nym_pins(pins_repo: Path, tmp_path: Path) -> None:
    releases_file, sums_file = write_laptop_release(tmp_path)
    path = minimal_path(
        tmp_path,
        {"skopeo": fake_skopeo_body(), "curl": fake_curl_body()},
    )
    env = laptop_env(tmp_path, releases_file, sums_file, path=path)
    laptop = pins_repo / "units/hosts/laptop/state/pins.env"
    original = laptop.read_text()

    printed = run_cli(["refresh-pins", "laptop"], cwd=pins_repo, env=env)
    assert printed.returncode == 0, printed.stderr
    assert printed.stdout.strip() == f"quay.io/fedora/fedora-bootc:45@{DIGEST}"
    curl_log = (tmp_path / "curl.log").read_text()
    assert "releases?per_page=30" in curl_log
    assert "checksums.txt" in curl_log

    checked = run_cli(["refresh-pins", "laptop", "--check"], cwd=pins_repo, env=env)
    assert checked.returncode == 1
    assert "newer NymVPN release available" in checked.stdout
    assert "pinned:  1.0.0" in checked.stdout
    assert "current: 1.1.0" in checked.stdout
    assert laptop.read_text() == original

    wrote = run_cli(["refresh-pins", "laptop", "--write"], cwd=pins_repo, env=env)
    assert wrote.returncode == 0, wrote.stderr
    assert wrote.stdout == "units/hosts/laptop/state/pins.env: NYM_VERSION=1.1.0\n"
    updated = laptop.read_text()
    assert "NYM_VERSION=1.1.0\n" in updated
    assert f"NYM_SHA256_AMD64={NEW_AMD}\n" in updated
    assert f"NYM_SHA256_ARM64={NEW_ARM}\n" in updated
    assert "FEDORA_VERSION=45\n" in updated
    assert "TAILSCALE_VERSION=1.0.0\n" in updated
    assert updated.startswith("# laptop pins\n")

    current = run_cli(["refresh-pins", "laptop", "--check"], cwd=pins_repo, env=env)
    assert current.returncode == 0
    assert "current (nym 1.1.0;" in current.stdout
    unchanged = run_cli(["refresh-pins", "laptop", "--write"], cwd=pins_repo, env=env)
    assert unchanged.returncode == 0
    assert "unchanged (nym 1.1.0)" in unchanged.stdout


def test_refresh_refuses_downgrade_bad_checksums_and_missing_lines(
    pins_repo: Path, tmp_path: Path
) -> None:
    releases_file, sums_file = write_laptop_release(tmp_path)
    path = minimal_path(
        tmp_path,
        {"skopeo": fake_skopeo_body(), "curl": fake_curl_body()},
    )
    env = laptop_env(tmp_path, releases_file, sums_file, path=path)
    laptop = pins_repo / "units/hosts/laptop/state/pins.env"
    original = laptop.read_text()

    laptop.write_text(original.replace("NYM_VERSION=1.0.0", "NYM_VERSION=2.0.0"))
    downgrade = run_cli(["refresh-pins", "laptop", "--check"], cwd=pins_repo, env=env)
    assert downgrade.returncode == 2
    assert "pinned 2.0.0 is newer than 1.1.0; not downgrading" in downgrade.stderr
    assert "checksums" not in (tmp_path / "curl.log").read_text()
    laptop.write_text(original)

    missing_line = original.replace(f"NYM_SHA256_ARM64={OLD_ARM}\n", "")
    laptop.write_text(missing_line)
    write_refused = run_cli(["refresh-pins", "laptop", "--write"], cwd=pins_repo, env=env)
    assert write_refused.returncode == 2
    assert "has no NYM_SHA256_ARM64 line" in write_refused.stderr
    assert laptop.read_text() == missing_line
    laptop.write_text(original)

    # Missing arm hash in the release's checksums.txt is refused before writing.
    sums_file.write_text(f"{NEW_AMD}  nym-vpn-core-v1.1.0_linux_x86_64.tar.gz\n")
    checksum_bad = run_cli(["refresh-pins", "laptop", "--write"], cwd=pins_repo, env=env)
    assert checksum_bad.returncode == 2
    assert "has no usable hash for a core tarball" in checksum_bad.stderr
    assert laptop.read_text() == original


def test_refresh_reports_no_candidate_and_curl_failure(pins_repo: Path, tmp_path: Path) -> None:
    releases_file, sums_file = write_laptop_release(tmp_path, releases=[])
    path = minimal_path(
        tmp_path,
        {"skopeo": fake_skopeo_body(), "curl": fake_curl_body()},
    )
    env = laptop_env(tmp_path, releases_file, sums_file, path=path)
    no_candidate = run_cli(["refresh-pins", "laptop", "--check"], cwd=pins_repo, env=env)
    assert no_candidate.returncode == 2
    assert "no stable nymtech/nym-vpn-client release carries a Linux tarball" in (
        no_candidate.stderr
    )

    write_executable(path / "curl", "#!/bin/sh\nexit 22\n")
    failed = run_cli(["refresh-pins", "laptop", "--check"], cwd=pins_repo, env=env)
    assert failed.returncode == 2
    assert "cannot list nymtech/nym-vpn-client releases" in failed.stderr
