"""The laptop's runtime-extension updater fetches, verifies and merges safely."""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SOURCE = REPO / "packages/boot/src/homelab/boot/sysext_update.py"


def write_executable(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


def host_release() -> dict[str, str]:
    values: dict[str, str] = {}
    for line in Path("/etc/os-release").read_text(encoding="utf-8").splitlines():
        if "=" not in line or line.lstrip().startswith("#"):
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        values[key.strip()] = value
    return values


def release_doc(identifier: str | None = None, version: str | None = None) -> str:
    host = host_release()
    return f"ID={identifier or host.get('ID', '')}\nVERSION_ID={version or host.get('VERSION_ID', '')}\n"


class Harness:
    def __init__(self, tmp_path: Path) -> None:
        self.tmp = tmp_path
        self.stub = tmp_path / "stub"
        self.ext = tmp_path / "ext"
        self.release = tmp_path / "release"
        self.shadow = tmp_path / "shadow"
        self.plane = tmp_path / "plane"
        self.log = tmp_path / "calls"
        self.tmpdir = tmp_path / "tmp"
        for directory in (
            self.stub,
            self.ext,
            self.release,
            self.shadow,
            self.plane / "usr/lib/extension-release.d",
            self.tmpdir,
        ):
            directory.mkdir(parents=True, exist_ok=True)
        self.log.write_text("", encoding="utf-8")
        self.plane_release = self.plane / "usr/lib/extension-release.d/extension-release.laptop"
        self.host_release_file = tmp_path / "host-release"
        self.host_release_file.write_text(release_doc(), encoding="utf-8")
        self.plane_release.write_text(release_doc(), encoding="utf-8")
        write_executable(
            self.stub / "curl",
            """#!/usr/bin/env bash
printf 'curl %s\\n' "${*}" >>"$STUB_LOG"
out='' url=''
while (($#)); do
    case $1 in
        -o)
            out=$2
            shift 2
            ;;
        -*)
            shift
            ;;
        *)
            url=$1
            shift
            ;;
    esac
done
file=${url##*/}
[[ -f $STUB_RELEASE/$file ]] || exit 22
cp "$STUB_RELEASE/$file" "$out"
""",
        )
        write_executable(
            self.stub / "systemd-sysext",
            """#!/usr/bin/env bash
printf 'systemd-sysext %s\\n' "${*}" >>"$STUB_LOG"
exit "${STUB_MERGE_RC:-0}"
""",
        )
        write_executable(
            self.stub / "systemd-dissect",
            """#!/usr/bin/env bash
printf 'systemd-dissect %s\\n' "${*}" >>"$STUB_LOG"
[[ ${STUB_DISSECT_RC:-0} == 0 ]] || exit "${STUB_DISSECT_RC}"
dir=${@: -1}
install -d "$dir/usr/lib/extension-release.d"
cp -- "$STUB_DISSECT_RELEASE" \\
    "$dir/usr/lib/extension-release.d/extension-release.${SYSEXT_NAME:-laptop}"
""",
        )
        write_executable(
            self.stub / "umount",
            """#!/usr/bin/env bash
printf 'umount %s\\n' "${*}" >>"$STUB_LOG"
[[ -d ${1:-} ]] && find "$1" -mindepth 1 -delete
exit 0
""",
        )
        self.base_env = {
            "PATH": f"{self.stub}:{os.environ['PATH']}",
            "PYTHONPATH": str(REPO / "packages/boot/src"),
            "STUB_LOG": str(self.log),
            "STUB_RELEASE": str(self.release),
            "SYSEXT_NAME": "laptop",
            "SYSEXT_REPO": "smores56/homelab",
            "SYSEXT_DIR": str(self.ext),
            "SYSEXT_SHADOW_DIRS": str(self.shadow),
            "SYSEXT_PLANE_ROOT": str(self.plane),
            "STUB_DISSECT_RELEASE": str(self.host_release_file),
            "SYSEXT_SYSTEMD_RUN": str(tmp_path / "absent-systemd-run"),
            "TMPDIR": str(self.tmpdir),
            # Ignore an image-shipped /usr/share/homelab/sysext/layers.toml on
            # the machine running the tests; this harness exercises the legacy
            # single-layer SYSEXT_NAME path.
            "SYSEXT_CONFIG": str(self.tmp / "absent-layers.toml"),
        }

    def run(self, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        merged = {**os.environ, **self.base_env, **env}
        return subprocess.run(
            [sys.executable, "-m", "homelab.boot.cli", "sysext-update", *args],
            cwd=REPO,
            env=merged,
            capture_output=True,
            text=True,
            check=False,
        )

    def publish(self, label: str | None = None, *, asset: bytes | None = None) -> tuple[str, str]:
        raw = asset if asset is not None else f"extension {label}\n".encode()
        name = "laptop.sysext.raw"
        (self.release / name).write_bytes(raw)
        digest = hashlib.sha256(raw).hexdigest()
        (self.release / f"{name}.sha256").write_text(f"{digest}  {name}\n", encoding="utf-8")
        return digest, raw.decode(errors="replace")

    def log_text(self) -> str:
        return self.log.read_text(encoding="utf-8")


def test_host_already_at_published_digest_merges_nothing(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.publish("one")
    installed = h.ext / "laptop.sysext.raw"
    installed.write_bytes((h.release / "laptop.sysext.raw").read_bytes())
    proc = h.run()
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "already at" in proc.stdout
    assert "systemd-sysext" not in h.log_text()


def test_every_merge_is_forced_without_a_signature_policy(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.publish("one")
    proc = h.run()
    assert proc.returncode == 0, proc.stdout + proc.stderr
    log = h.log_text().splitlines()
    assert "systemd-sysext refresh" in log
    assert "--always-refresh" not in log


def test_shadow_copy_in_search_directory_is_refused_before_fetching(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.publish("one")
    (h.shadow / "laptop.sysext.raw").write_text("stale", encoding="utf-8")
    proc = h.run()
    assert proc.returncode != 0
    assert "shadows" in proc.stdout + proc.stderr
    assert "curl" not in h.log_text()


def test_published_extension_is_installed_and_merged(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    sha, body = h.publish("two")
    proc = h.run()
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert (h.ext / "laptop.sysext.raw").read_text(encoding="utf-8") == body
    assert f"merged {sha}" in proc.stdout
    log = h.log_text()
    assert "releases/download/sysext-laptop-latest/laptop.sysext.raw" in log
    assert "systemd-sysext refresh" in log.splitlines()


def test_previous_extension_is_kept_beside_the_new_one(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.publish("one")
    (h.ext / "laptop.sysext.raw").write_bytes((h.release / "laptop.sysext.raw").read_bytes())
    _sha, body = h.publish("two")
    proc = h.run()
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert (h.ext / "laptop.sysext.raw").read_text(encoding="utf-8") == body
    assert (h.ext / "laptop.sysext.raw.prev").read_text(encoding="utf-8").strip() == "extension one"


def test_checksum_mismatch_installs_nothing(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.publish("three")
    (h.release / "laptop.sysext.raw.sha256").write_text(
        "0" * 64 + "  laptop.sysext.raw\n",
        encoding="utf-8",
    )
    proc = h.run()
    assert proc.returncode != 0
    assert not (h.ext / "laptop.sysext.raw").exists()
    assert "systemd-sysext" not in h.log_text()


def test_merge_failure_leaves_the_installed_image_for_the_operator(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    _sha, body = h.publish("four")
    proc = h.run(STUB_MERGE_RC="1")
    assert proc.returncode != 0
    assert (h.ext / "laptop.sysext.raw").read_text(encoding="utf-8") == body


def test_unpublished_release_fails_without_touching_extension_directory(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    proc = h.run()
    assert proc.returncode != 0
    assert list(h.ext.iterdir()) == []


def test_updater_starts_only_declared_enabled_units_and_runs_no_apply_hook() -> None:
    source = SOURCE.read_text(encoding="utf-8")
    for forbidden in (
        "systemctl enable",
        "systemctl disable",
        "systemctl restart",
        "SYSEXT_APPLY",
        "SYSEXT_BASELINE",
        "SYSEXT_RETIRE",
    ):
        assert forbidden not in source
    assert "def _activate_enabled_units" in source
    assert 'run(["systemctl", "daemon-reload"]' in source
    assert '"start", "--no-block"' in source


def test_release_built_for_another_stream_is_refused_before_prev_moves(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.publish("one")
    (h.ext / "laptop.sysext.raw").write_text("old\n", encoding="utf-8")
    other = tmp_path / "other-release"
    other.write_text("ID=fedora\nVERSION_ID=99\n", encoding="utf-8")
    proc = h.run(STUB_DISSECT_RELEASE=str(other))
    assert proc.returncode != 0
    assert "release-moved" in proc.stdout + proc.stderr
    assert (h.ext / "laptop.sysext.raw").read_text(encoding="utf-8") == "old\n"
    assert not (h.ext / "laptop.sysext.raw.prev").exists()


def test_merge_that_lands_no_release_file_fails_the_run(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.publish("one")
    (h.ext / "laptop.sysext.raw").write_text("old\n", encoding="utf-8")
    h.plane_release.unlink()
    proc = h.run()
    assert proc.returncode != 0
    assert "the merge did not land" in proc.stdout + proc.stderr
    assert (h.ext / "laptop.sysext.raw.prev").exists()


def test_merge_that_leaves_another_version_fails_the_run(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.publish("one")
    (h.ext / "laptop.sysext.raw").write_text("old\n", encoding="utf-8")
    h.plane_release.write_text(
        f"ID={host_release().get('ID', '')}\nVERSION_ID=44\n",
        encoding="utf-8",
    )
    proc = h.run()
    assert proc.returncode != 0
    assert "the merged plane is version '44'" in proc.stdout + proc.stderr


def test_boot_path_refreshes_what_is_on_disk_and_downloads_nothing(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    installed = h.ext / "laptop.sysext.raw"
    installed.write_text("installed\n", encoding="utf-8")
    proc = h.run("--boot")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert f"boot: refreshed {installed}" in proc.stdout
    log = h.log_text()
    assert "curl" not in log
    assert "systemd-sysext --no-reload refresh" in log.splitlines()
    assert installed.read_text(encoding="utf-8") == "installed\n"


def test_boot_path_with_nothing_to_merge_does_not_probe_a_plane(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.plane_release.unlink()
    proc = h.run("--boot")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "boot: refreshed" in proc.stdout
    assert "systemd-sysext --no-reload refresh" in h.log_text().splitlines()


def test_unknown_mode_fails_before_applying_anything(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    proc = h.run("--nope")
    assert proc.returncode == 2
    assert "usage:" in proc.stdout + proc.stderr
    assert "curl" not in h.log_text()
    assert "systemd-sysext" not in h.log_text()
