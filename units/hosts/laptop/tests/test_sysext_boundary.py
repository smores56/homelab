"""Behavior tests for the laptop sysext payload stager and image boundary."""

from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[4]
UNIT = REPO / "units" / "hosts" / "laptop"
SYSEXT = UNIT / "state" / "sysext"
STAGE = SYSEXT / "stage.sh"
BOUNDARY = SYSEXT / "check-boundary.sh"
MANIFEST = SYSEXT / "payload.tsv"
IMAGE = UNIT / "image" / "Containerfile"
CONFIG_SOURCE = "units/hosts/laptop/state/sysext/usr/share/umbriel/config.toml"


def _run(script: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(script), *args],
        cwd=REPO,
        text=True,
        capture_output=True,
        check=False,
    )


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_stager_refuses_manifest_row_without_source(tmp_path: Path) -> None:
    manifest = _write(
        tmp_path / "payload.tsv",
        "units/hosts/laptop/state/sysext/absent.service\t/usr/lib/systemd/user/absent.service\n",
    )

    proc = _run(STAGE, "--manifest", str(manifest), "--out", str(tmp_path / "out"))

    assert proc.returncode == 2
    assert "missing source" in proc.stderr


def test_stager_installs_row_at_named_path_and_mode(tmp_path: Path) -> None:
    source = tmp_path / "src"
    _write(source, "#!/bin/sh\n")
    source.chmod(0o755)
    manifest = _write(tmp_path / "payload.tsv", f"{source}\t/usr/libexec/\n")

    proc = _run(STAGE, "--manifest", str(manifest), "--out", str(tmp_path / "out"))

    assert proc.returncode == 0, proc.stderr
    installed = tmp_path / "out" / "usr" / "libexec" / "src"
    assert installed.is_file()
    assert stat.S_IMODE(installed.stat().st_mode) == 0o755


@pytest.mark.parametrize("destination", ["/opt/example/config.toml", "/etc/example.conf"])
def test_stager_refuses_row_outside_usr(tmp_path: Path, destination: str) -> None:
    manifest = _write(tmp_path / "payload.tsv", f"{CONFIG_SOURCE}\t{destination}\n")

    proc = _run(STAGE, "--manifest", str(manifest), "--out", str(tmp_path / "out"))

    assert proc.returncode == 2
    assert f"the payload holds /usr only: {destination}" in proc.stderr


def test_stager_overlays_row_and_keeps_staged_opt_tree(tmp_path: Path) -> None:
    out = tmp_path / "payload"
    _write(out / "usr/share/umbriel/config.toml", "upstream default\n")
    example = out / "opt/example/bin/example"
    _write(example, "#!/bin/sh\n")
    example.chmod(0o4755)
    (out / "opt/example/bin/example-link").symlink_to("example")
    authored = _write(tmp_path / "config.toml", "the repository fallback\n")
    manifest = _write(
        tmp_path / "payload.tsv",
        f"{authored}\t/usr/share/umbriel/config.toml\n",
    )

    proc = _run(STAGE, "--manifest", str(manifest), "--out", str(out))

    assert proc.returncode == 0, proc.stderr
    assert (out / "usr/share/umbriel/config.toml").read_text() == "the repository fallback\n"
    assert stat.S_IMODE(example.stat().st_mode) == 0o4755
    link = out / "opt/example/bin/example-link"
    assert link.is_symlink()
    assert os.readlink(link) == "example"


def test_laptop_manifest_stages_usr_tree_without_unit_lists(tmp_path: Path) -> None:
    out = tmp_path / "out"

    proc = _run(STAGE, "--host", "laptop", "--out", str(out))

    assert proc.returncode == 0, proc.stderr
    assert (out / "usr").is_dir()
    assert (out / "usr/share/umbriel/config.toml").is_file()
    assert not (out / "opt").exists()
    for name in (
        "sysext-units.txt",
        "sysext-quadlets.txt",
        "sysext-user-units.txt",
        "sysext-quadlet-digests.txt",
    ):
        assert not (out / "usr/share/homelab" / name).exists()


def test_server_and_edge_have_no_runtime_sysext_to_stage(tmp_path: Path) -> None:
    for host in ("server", "edge"):
        for name in ("payload.tsv", "packages.txt", "retire.list", "zellij.env"):
            assert not (REPO / "units" / "hosts" / host / "state" / "sysext" / name).exists()
        assert not (REPO / ".github/workflows" / f"publish-{host}-sysext.yml").exists()
        proc = _run(STAGE, "--host", host, "--out", str(tmp_path / host))
        assert proc.returncode == 2
        assert "no payload manifest" in proc.stderr
    gateway = REPO / "units/materia/state/components/gateway/MANIFEST.toml"
    assert gateway.stat().st_size > 0
    manifest = (REPO / "units/materia/state/MANIFEST.toml").read_text(encoding="utf-8")
    assert 'Components = ["gateway"]' in manifest


def test_boundary_refuses_name_the_image_also_installs(tmp_path: Path) -> None:
    source = _write(tmp_path / "user-password.service", "[Unit]\n")
    image = _write(
        tmp_path / "image",
        f"FROM scratch\nCOPY {source} /usr/lib/systemd/system/user-password.service\n",
    )
    manifest = _write(
        tmp_path / "payload.tsv",
        f"{CONFIG_SOURCE}\t/usr/lib/systemd/system/user-password.service\n",
    )

    proc = _run(BOUNDARY, "--manifest", str(manifest), "--image", str(image))

    assert proc.returncode == 1
    assert "is in the payload and in" in proc.stderr


def test_boundary_refuses_boot_contract_unit_in_payload(tmp_path: Path) -> None:
    boundary = _write(tmp_path / "boundary", "tailscaled.service\n")
    manifest = _write(
        tmp_path / "payload.tsv",
        f"{CONFIG_SOURCE}\t/usr/lib/systemd/system/tailscaled.service\n",
    )

    proc = _run(
        BOUNDARY,
        "--manifest",
        str(manifest),
        "--image",
        "/dev/null",
        "--boundary",
        str(boundary),
    )

    assert proc.returncode == 1
    assert "the boot path cannot ride the extension" in proc.stderr


def test_boundary_reads_trailing_slash_destination_by_basename(tmp_path: Path) -> None:
    source = _write(tmp_path / "moved.service", "[Unit]\nDescription=fixture\n")
    image = _write(
        tmp_path / "image",
        f"FROM scratch\nCOPY {source} /usr/lib/systemd/system/moved.service\n",
    )
    manifest = _write(tmp_path / "payload.tsv", f"{source}\t/usr/lib/systemd/system/\n")

    proc = _run(BOUNDARY, "--manifest", str(manifest), "--image", str(image))

    assert proc.returncode == 1
    assert "moved.service is in the payload and in" in proc.stderr


def test_boundary_ignores_image_comments(tmp_path: Path) -> None:
    image = _write(
        tmp_path / "image",
        "# the Caddyfile is the extension's now\nFROM scratch\n",
    )
    manifest = _write(tmp_path / "payload.tsv", f"{CONFIG_SOURCE}\t/usr/share/homelab/Caddyfile\n")

    proc = _run(BOUNDARY, "--manifest", str(manifest), "--image", str(image))

    assert proc.returncode == 0, proc.stderr


def test_boundary_accepts_name_in_neither_payload_nor_image(tmp_path: Path) -> None:
    image = _write(tmp_path / "image", "FROM scratch\n")
    manifest = _write(
        tmp_path / "payload.tsv",
        f"{CONFIG_SOURCE}\t/usr/lib/systemd/user/fresh.service\n",
    )

    proc = _run(BOUNDARY, "--manifest", str(manifest), "--image", str(image))

    assert proc.returncode == 0, proc.stderr


def test_laptop_manifest_holds_image_boundary() -> None:
    proc = _run(BOUNDARY, "--manifest", str(MANIFEST), "--image", str(IMAGE))

    assert proc.returncode == 0, proc.stderr


def test_boundary_refuses_image_quadlet_outside_boot_contract(tmp_path: Path) -> None:
    manifest = _write(tmp_path / "payload.tsv", "")
    image = _write(
        tmp_path / "image",
        "FROM scratch\n"
        "COPY units/materia/state/components/agent/agent-local.container "
        "/usr/share/containers/systemd/foo.container\n",
    )

    proc = _run(BOUNDARY, "--manifest", str(manifest), "--image", str(image))

    assert proc.returncode == 1
    assert "foo.service" in proc.stderr
    assert "move it to a payload row" in proc.stderr


def test_boundary_allows_image_quadlet_named_by_boot_contract(tmp_path: Path) -> None:
    manifest = _write(tmp_path / "payload.tsv", "")
    boundary = _write(tmp_path / "boundary", "foo.service\n")
    image = _write(
        tmp_path / "image",
        "FROM scratch\n"
        "COPY units/materia/state/components/agent/agent-local.container "
        "/usr/share/containers/systemd/foo.container\n",
    )

    proc = _run(
        BOUNDARY,
        "--manifest",
        str(manifest),
        "--image",
        str(image),
        "--boundary",
        str(boundary),
    )

    assert proc.returncode == 0, proc.stderr


def test_boundary_refuses_directory_copy_of_quadlets(tmp_path: Path) -> None:
    manifest = _write(tmp_path / "payload.tsv", "")
    image = _write(
        tmp_path / "image",
        "FROM scratch\nCOPY units/materia/state/components/agent/ /usr/share/containers/systemd/\n",
    )

    proc = _run(BOUNDARY, "--manifest", str(manifest), "--image", str(image))

    assert proc.returncode == 1
    assert "move it to a payload row" in proc.stderr


def test_boundary_refuses_quadlets_installed_from_rootfs(tmp_path: Path) -> None:
    manifest = _write(tmp_path / "payload.tsv", "")
    rootfs = tmp_path / "rootfs"
    _write(rootfs / "usr/share/containers/systemd/foo.container", "")
    _write(rootfs / "etc/containers/systemd/bar.network", "")
    image = _write(tmp_path / "image", f"FROM scratch\nCOPY {rootfs}/ /\n")

    proc = _run(BOUNDARY, "--manifest", str(manifest), "--image", str(image))

    assert proc.returncode == 1
    assert "foo.container" in proc.stderr
    assert "bar.network" in proc.stderr


def test_boundary_reads_quoted_quadlet_destination(tmp_path: Path) -> None:
    manifest = _write(tmp_path / "payload.tsv", "")
    image = _write(
        tmp_path / "image",
        "FROM scratch\n"
        "COPY units/materia/state/components/agent/agent-local.container "
        '"/usr/share/containers/systemd/foo.container"\n',
    )

    proc = _run(BOUNDARY, "--manifest", str(manifest), "--image", str(image))

    assert proc.returncode == 1
    assert "foo.service" in proc.stderr


def test_boundary_refuses_payload_quadlet_shadowing_image_unit(tmp_path: Path) -> None:
    manifest = _write(
        tmp_path / "payload.tsv",
        f"{CONFIG_SOURCE}\t/usr/share/containers/systemd/user-password.container\n",
    )
    units = tmp_path / "image-units"
    _write(units / "user-password.service", "[Unit]\n")
    image = _write(
        tmp_path / "image",
        f"FROM scratch\nCOPY {units}/ /usr/lib/systemd/system/\n",
    )

    proc = _run(BOUNDARY, "--manifest", str(manifest), "--image", str(image))

    assert proc.returncode == 1
    assert "user-password.service" in proc.stderr
