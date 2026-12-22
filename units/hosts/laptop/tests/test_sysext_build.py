"""Behavior tests for the sysext labeler, DDI builder and payload inputs digest."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[4]
UNIT = REPO / "units" / "hosts" / "laptop"
SYSEXT = UNIT / "state" / "sysext"
BUILD = SYSEXT / "build.sh"
LABEL = SYSEXT / "label.sh"
INPUTS = SYSEXT / "payload-inputs.sh"
SHELL_DIR = REPO / "units" / "platform" / "state" / "shell"
LAYER = "laptop-session-apps"
ASSET = f"{LAYER}.sysext.raw"
EXTENSION_RELEASE = f"extension-release.{LAYER}"

FC = """\
/usr(/.*)?\tsystem_u:object_r:usr_t:s0
/usr/lib\tsystem_u:object_r:lib_t:s0
/usr/lib/systemd\tsystem_u:object_r:lib_t:s0
/usr/lib/systemd/system(/.*)?\tsystem_u:object_r:systemd_unit_file_t:s0
/usr/lib/systemd/user(/.*)?\tsystem_u:object_r:systemd_unit_file_t:s0
/usr/libexec(/.*)?\tsystem_u:object_r:bin_t:s0
/opt(/.*)?\tsystem_u:object_r:usr_t:s0
"""


def _run(
    script: Path,
    *args: str,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    full_env = os.environ.copy()
    if env is not None:
        full_env.update(env)
    return subprocess.run(
        [str(script), *args],
        cwd=REPO,
        env=full_env,
        text=True,
        capture_output=True,
        check=False,
    )


def _require(name: str) -> str:
    found = shutil.which(name)
    if found is None:
        pytest.skip(f"{name} is absent")
    return found


def _require_repart() -> str:
    found = shutil.which("systemd-repart")
    if found is not None:
        return found
    alternate = Path("/usr/lib/systemd/systemd-repart")
    if alternate.is_file() and os.access(alternate, os.X_OK):
        return str(alternate)
    pytest.skip("systemd-repart is absent")


def _can_label(directory: Path) -> None:
    probe = directory / ".label-capability-probe"
    probe.write_text("", encoding="utf-8")
    try:
        os.setxattr(probe, "security.selinux", b"system_u:object_r:usr_t:s0")
    except OSError:
        pytest.skip("the filesystem refuses security.selinux")
    finally:
        probe.unlink(missing_ok=True)


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _openssl_pair(directory: Path, name: str) -> tuple[Path, Path]:
    key = directory / f"{name}.key"
    cert = directory / f"{name}.pem"
    proc = subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-keyout",
            str(key),
            "-out",
            str(cert),
            "-days",
            "1",
            "-nodes",
            "-subj",
            f"/CN={name}",
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    return key, cert


def _label_payload(root: Path) -> None:
    for directory in (
        root / "usr/lib/systemd/system",
        root / "usr/lib/systemd/user",
        root / "usr/libexec",
        root / "usr/share/homelab",
        root / "opt/example",
    ):
        directory.mkdir(parents=True, exist_ok=True)
    for relative in (
        "usr/lib/systemd/system/work.service",
        "usr/lib/systemd/user/work.service",
        "usr/libexec/work",
        "usr/share/homelab/work.json",
        "opt/example/work",
    ):
        _write(root / relative, "x\n")


def _partition_start(raw: Path) -> int:
    proc = subprocess.run(
        ["sfdisk", "-d", str(raw)],
        text=True,
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    match = re.search(r"start=\s*(\d+)", proc.stdout)
    assert match is not None, proc.stdout
    return int(match.group(1))


def _sig_partition(raw: Path) -> tuple[int, int]:
    proc = subprocess.run(
        ["sfdisk", "-d", str(raw)],
        text=True,
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    line = next(line for line in proc.stdout.splitlines() if "verity-sig" in line)
    start = re.search(r"start=\s*(\d+)", line)
    size = re.search(r"size=\s*(\d+)", line)
    assert start is not None and size is not None, line
    return int(start.group(1)), int(size.group(1))


def test_labeler_refuses_root_that_is_not_usr_tree(tmp_path: Path) -> None:
    proc = _run(LABEL, "--root", str(tmp_path))

    assert proc.returncode == 2
    assert "must be a /usr tree" in proc.stderr


def test_labeler_refuses_specification_that_leaves_a_path_unlabeled(tmp_path: Path) -> None:
    _require("matchpathcon")
    _require("setfattr")
    _can_label(tmp_path)
    payload = tmp_path / "payload"
    _label_payload(payload)
    fc = _write(tmp_path / "fc", "/usr/libexec(/.*)?\tsystem_u:object_r:bin_t:s0\n")

    proc = _run(LABEL, "--root", str(payload), "--file-contexts", str(fc))

    assert proc.returncode == 2
    assert "leaves this path unlabeled" in proc.stderr


def test_labeler_takes_every_label_from_target_specification(tmp_path: Path) -> None:
    _require("matchpathcon")
    _require("setfattr")
    _can_label(tmp_path)
    fc = _write(tmp_path / "fc", FC)
    payload = tmp_path / "payload"
    _label_payload(payload)

    proc = _run(LABEL, "--root", str(payload), "--file-contexts", str(fc))

    assert proc.returncode == 0, proc.stderr
    expected = {
        "usr/lib/systemd/system/work.service": "system_u:object_r:systemd_unit_file_t:s0",
        "usr/lib/systemd/user/work.service": "system_u:object_r:systemd_unit_file_t:s0",
        "usr/libexec/work": "system_u:object_r:bin_t:s0",
        "usr/share/homelab/work.json": "system_u:object_r:usr_t:s0",
        "opt/example/work": "system_u:object_r:usr_t:s0",
        "usr/lib": "system_u:object_r:lib_t:s0",
        "usr/lib/systemd": "system_u:object_r:lib_t:s0",
        "opt": "system_u:object_r:usr_t:s0",
    }
    for relative, label in expected.items():
        value = os.getxattr(payload / relative, "security.selinux").decode().rstrip("\x00")
        assert value == label, relative


def test_build_refuses_unknown_host(tmp_path: Path) -> None:
    proc = _run(
        BUILD,
        "--host",
        "nope",
        "--source",
        str(REPO),
        "--out",
        str(tmp_path),
        "--key",
        "/dev/null",
        "--cert",
        "/dev/null",
        "--release-image",
        "quay.io/fedora/fedora-bootc:45",
    )

    assert proc.returncode == 2
    assert "unknown host" in proc.stderr


def test_build_refuses_source_that_is_not_usr_tree(tmp_path: Path) -> None:
    proc = _run(
        BUILD,
        "--host",
        "laptop",
        "--layer",
        LAYER,
        "--source",
        str(tmp_path),
        "--out",
        str(tmp_path),
        "--key",
        "/dev/null",
        "--cert",
        "/dev/null",
        "--release-image",
        "quay.io/fedora/fedora-bootc:45",
    )

    assert proc.returncode == 2
    assert "not a /usr tree" in proc.stderr


def test_build_refuses_release_image_without_numeric_tag(tmp_path: Path) -> None:
    (tmp_path / "src/usr").mkdir(parents=True)
    _write(tmp_path / "pair/key.pem", "x\n")
    _write(tmp_path / "pair/cert.pem", "x\n")

    proc = _run(
        BUILD,
        "--host",
        "laptop",
        "--layer",
        LAYER,
        "--source",
        str(tmp_path / "src"),
        "--out",
        str(tmp_path),
        "--key",
        str(tmp_path / "pair/key.pem"),
        "--cert",
        str(tmp_path / "pair/cert.pem"),
        "--release-image",
        "quay.io/fedora/fedora-bootc:latest",
    )

    assert proc.returncode == 2
    assert "no numeric release tag" in proc.stderr


def test_build_requires_release_image(tmp_path: Path) -> None:
    proc = _run(
        BUILD,
        "--host",
        "laptop",
        "--layer",
        LAYER,
        "--source",
        str(tmp_path),
        "--out",
        str(tmp_path),
        "--key",
        "/dev/null",
        "--cert",
        "/dev/null",
    )

    assert proc.returncode == 2
    assert "usage:" in proc.stderr


def test_build_produces_signed_sysext_for_laptop(tmp_path: Path) -> None:
    _require("mkfs.erofs")
    _require_repart()
    _require("sfdisk")
    _require("dump.erofs")
    _require("openssl")
    src = tmp_path / "src"
    _write(
        src / "usr/lib/systemd/system/sysext-test.service",
        """\
[Unit]
Description=sysext recipe test

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/bin/true

[Install]
WantedBy=multi-user.target
""",
    )
    key, cert = _openssl_pair(tmp_path, "sysext-test")

    proc = _run(
        BUILD,
        "--host",
        "laptop",
        "--layer",
        LAYER,
        "--source",
        str(src),
        "--out",
        str(tmp_path / "out"),
        "--key",
        str(key),
        "--cert",
        str(cert),
        "--release-image",
        "quay.io/fedora/fedora-bootc:45",
    )

    assert proc.returncode == 0, proc.stderr
    raw = tmp_path / "out" / ASSET
    assert raw.is_file() and raw.stat().st_size > 0
    listing = subprocess.run(
        ["sfdisk", "-d", str(raw)],
        text=True,
        capture_output=True,
        check=False,
    )
    assert listing.returncode == 0, listing.stderr
    assert "verity-sig" in listing.stdout
    start = _partition_start(raw)
    dumped = subprocess.run(
        [
            "dump.erofs",
            f"--offset={start * 512}",
            f"--path=/usr/lib/extension-release.d/{EXTENSION_RELEASE}",
            str(raw),
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    assert dumped.returncode == 0, dumped.stderr
    assert "ID=fedora" in dumped.stdout
    assert "VERSION_ID=45" in dumped.stdout


def test_built_extension_signature_answers_systemd_userspace_check(tmp_path: Path) -> None:
    _require("mkfs.erofs")
    _require_repart()
    _require("sfdisk")
    _require("openssl")
    src = tmp_path / "src"
    _write(
        src / "usr/lib/systemd/system/sysext-test.service",
        "[Unit]\nDescription=sysext signature test\n\n"
        "[Service]\nType=oneshot\nExecStart=/bin/true\n\n"
        "[Install]\nWantedBy=multi-user.target\n",
    )
    key, cert = _openssl_pair(tmp_path, "sysext-signature-test")
    _, other = _openssl_pair(tmp_path, "another-key")

    proc = _run(
        BUILD,
        "--host",
        "laptop",
        "--layer",
        LAYER,
        "--source",
        str(src),
        "--out",
        str(tmp_path / "out"),
        "--key",
        str(key),
        "--cert",
        str(cert),
        "--release-image",
        "quay.io/fedora/fedora-bootc:45",
    )
    assert proc.returncode == 0, proc.stderr
    raw = tmp_path / "out" / ASSET

    start, size = _sig_partition(raw)
    with raw.open("rb") as handle:
        handle.seek(start * 512)
        blob = handle.read(size * 512)
    doc = json.loads(blob.rstrip(b"\x00").decode())
    sig_der = tmp_path / "sig.der"
    sig_der.write_bytes(base64.b64decode(doc["signature"]))
    root_hash = _write(tmp_path / "root.hex", doc["rootHash"])

    der = subprocess.run(
        ["openssl", "x509", "-in", str(cert), "-outform", "der"],
        capture_output=True,
        check=False,
    )
    assert der.returncode == 0, der.stderr
    assert hashlib.sha256(der.stdout).hexdigest() == doc["certificateFingerprint"]

    def verify(anchor: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                "openssl",
                "cms",
                "-verify",
                "-inform",
                "DER",
                "-in",
                str(sig_der),
                "-content",
                str(root_hash),
                "-binary",
                "-nointern",
                "-certfile",
                str(anchor),
                "-noverify",
                "-out",
                "/dev/null",
            ],
            text=True,
            capture_output=True,
            check=False,
        )

    assert verify(cert).returncode == 0
    assert verify(other).returncode != 0


def test_build_stores_payload_labels_in_ddi(tmp_path: Path) -> None:
    _require("mkfs.erofs")
    _require_repart()
    _require("sfdisk")
    _require("dump.erofs")
    _require("matchpathcon")
    _require("setfattr")
    _require("openssl")
    _can_label(tmp_path)
    fc = _write(tmp_path / "fc", FC)
    src = tmp_path / "src"
    _label_payload(src)
    key, cert = _openssl_pair(tmp_path, "sysext-label")

    proc = _run(
        BUILD,
        "--host",
        "laptop",
        "--layer",
        LAYER,
        "--source",
        str(src),
        "--out",
        str(tmp_path / "out"),
        "--file-contexts",
        str(fc),
        "--key",
        str(key),
        "--cert",
        str(cert),
        "--release-image",
        "quay.io/fedora/fedora-bootc:45",
    )

    assert proc.returncode == 0, proc.stderr
    raw = tmp_path / "out" / ASSET
    start = _partition_start(raw)
    for path in (
        "/usr/lib/systemd/system/work.service",
        "/opt/example/work",
    ):
        dumped = subprocess.run(
            [
                "dump.erofs",
                f"--offset={start * 512}",
                f"--path={path}",
                str(raw),
            ],
            text=True,
            capture_output=True,
            check=False,
        )
        assert dumped.returncode == 0, dumped.stderr
        assert "Xattr size: 0" not in dumped.stdout, path


def test_payload_inputs_digest_is_stable_and_laptop_only() -> None:
    layers = (
        "laptop-desktop-runtime",
        "laptop-session-apps",
        "laptop-credential-apps",
        "laptop-network",
    )
    digests: dict[str, str] = {}
    for layer in layers:
        first = _run(INPUTS, "--host", "laptop", "--layer", layer)
        assert first.returncode == 0, first.stderr
        assert re.fullmatch(r"[0-9a-f]{64}", first.stdout.strip())
        second = _run(INPUTS, "--host", "laptop", "--layer", layer)
        assert second.returncode == 0, second.stderr
        assert second.stdout == first.stdout
        digests[layer] = first.stdout.strip()
    assert len(set(digests.values())) == len(layers)

    missing_layer = _run(INPUTS, "--host", "laptop")
    assert missing_layer.returncode == 2
    assert "--layer is required" in missing_layer.stderr
    for host in ("server", "edge", "tang"):
        proc = _run(INPUTS, "--host", host)
        assert proc.returncode == 2
        assert "no sysext layers are defined" in proc.stderr


def _expected_digest(repo: Path, relative_paths: list[str]) -> str:
    lines = []
    for relative in sorted(set(relative_paths)):
        digest = hashlib.sha256((repo / relative).read_bytes()).hexdigest()
        lines.append(f"{digest}  {relative}\n")
    return hashlib.sha256("".join(lines).encode()).hexdigest()


def _payload_inputs_fixture(tmp_path: Path) -> tuple[Path, list[str], Path]:
    repo = tmp_path / "repo"
    sysext = repo / "units/hosts/laptop/state/sysext"
    sysext.mkdir(parents=True)
    for source in SHELL_DIR.glob("*.bash"):
        destination = repo / "units/platform/state/shell" / source.name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
    platform_sysext = repo / "units/platform/state/sysext"
    shutil.copytree(REPO / "units/platform/state/sysext", platform_sysext)
    shutil.copy2(INPUTS, sysext / "payload-inputs.sh")
    _write(repo / "units/platform/state/hosts.d/laptop.env", "SYSEXT_ID=fedora\n")
    _write(repo / ".github/workflows/publish-sysext.yml", "")
    _write(repo / ".github/workflows/publish.yml", "")
    external = _write(repo / "units/hosts/laptop/state/extra.container", "# a\n")
    in_tree = _write(sysext / "in-tree.container", "# in tree\n")
    _write(
        sysext / "payload.tsv",
        "units/hosts/laptop/state/extra.container\t/usr/share/containers/systemd/extra.container\n"
        "units/hosts/laptop/state/sysext/in-tree.container\t/usr/share/containers/systemd/in-tree.container\n"
        "units/hosts/laptop/state/sysext/in-tree.container\t/usr/share/containers/systemd/in-tree.container\n",
    )
    discovered = sorted(
        path.relative_to(repo).as_posix() for path in sysext.rglob("*") if path.is_file()
    )
    platform = sorted(
        path.relative_to(repo).as_posix() for path in platform_sysext.rglob("*") if path.is_file()
    )
    inputs = [
        *discovered,
        *platform,
        "units/platform/state/hosts.d/laptop.env",
        ".github/workflows/publish-sysext.yml",
        ".github/workflows/publish.yml",
        external.relative_to(repo).as_posix(),
        in_tree.relative_to(repo).as_posix(),
    ]
    return repo, inputs, external


def test_payload_inputs_digest_covers_manifest_rows_and_dedupes_paths(tmp_path: Path) -> None:
    repo, inputs, external = _payload_inputs_fixture(tmp_path)
    script = repo / "units/hosts/laptop/state/sysext/payload-inputs.sh"

    first = _run(script, "--host", "laptop")
    assert first.returncode == 0, first.stderr
    assert first.stdout.strip() == _expected_digest(repo, inputs)
    assert _run(script, "--host", "laptop").stdout == first.stdout

    _write(external, "# b\n")
    changed = _run(script, "--host", "laptop")
    assert changed.returncode == 0, changed.stderr
    assert changed.stdout != first.stdout
    assert changed.stdout.strip() == _expected_digest(repo, inputs)


def test_payload_inputs_refuses_missing_row_source(tmp_path: Path) -> None:
    repo, _inputs, external = _payload_inputs_fixture(tmp_path)
    script = repo / "units/hosts/laptop/state/sysext/payload-inputs.sh"
    external.unlink()

    proc = _run(script, "--host", "laptop")

    assert proc.returncode != 0
    assert "No such file or directory" in proc.stderr
