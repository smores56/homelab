"""Behavior tests for the laptop sysext payload stager and image boundary."""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest
from homelab.control.render import state

REPO = Path(__file__).resolve().parents[3]
UNIT = REPO / "hosts" / "laptop"
SYSEXT = UNIT / "layers"
STAGE = SYSEXT / "stage.sh"
BOUNDARY = SYSEXT / "check-boundary.sh"
IMAGE = UNIT / "image" / "Containerfile"
CONFIG_SOURCE = "hosts/laptop/layers/laptop-session-apps/usr/share/umbriel/config.toml"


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
        "hosts/laptop/layers/absent.service\t/usr/lib/systemd/user/absent.service\n",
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


@pytest.mark.parametrize("destination", ["/etc/example.conf", "/var/lib/example"])
def test_stager_refuses_row_outside_usr_and_opt(tmp_path: Path, destination: str) -> None:
    manifest = _write(tmp_path / "payload.tsv", f"{CONFIG_SOURCE}\t{destination}\n")

    proc = _run(STAGE, "--manifest", str(manifest), "--out", str(tmp_path / "out"))

    assert proc.returncode == 2
    assert "the payload" in proc.stderr and destination in proc.stderr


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


def test_stager_compiles_glib_schemas_in_the_payload(tmp_path: Path) -> None:
    if shutil.which("glib-compile-schemas") is None:
        pytest.skip("glib-compile-schemas is absent")
    if shutil.which("gsettings") is None:
        pytest.skip("gsettings is absent")
    out = tmp_path / "out"
    _write(
        out / "usr/share/glib-2.0/schemas/org.example.probe.gschema.xml",
        """\
<?xml version="1.0" encoding="UTF-8"?>
<schemalist>
  <schema id="org.example.probe" path="/org/example/probe/">
    <key name="enabled" type="b">
      <default>false</default>
    </key>
  </schema>
</schemalist>
""",
    )
    manifest = _write(tmp_path / "payload.tsv", "")

    proc = _run(STAGE, "--manifest", str(manifest), "--out", str(out))

    assert proc.returncode == 0, proc.stderr
    compiled = out / "usr/share/glib-2.0/schemas/gschemas.compiled"
    assert compiled.is_file()
    assert stat.S_IMODE(compiled.stat().st_mode) == 0o644
    probe = subprocess.run(
        [
            "gsettings",
            "--schemadir",
            str(compiled.parent),
            "get",
            "org.example.probe",
            "enabled",
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    assert probe.returncode == 0, probe.stderr
    assert probe.stdout.strip() == "false"


def test_laptop_manifest_stages_usr_tree_without_unit_lists(tmp_path: Path) -> None:
    out = tmp_path / "out"

    proc = _run(STAGE, "--host", "laptop", "--layer", "laptop-session-apps", "--out", str(out))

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
            assert not (REPO / "hosts" / host / "layers" / name).exists()
        assert not (REPO / "hosts" / host / "layers").exists()
        assert not (REPO / ".github/workflows" / f"publish-{host}-sysext.yml").exists()
        proc = _run(STAGE, "--host", host, "--out", str(tmp_path / host))
        assert proc.returncode == 2
        assert "unknown host" in proc.stderr
    gateway = REPO / "components/gateway/component.toml"
    assert gateway.stat().st_size > 0
    manifest = state.render(REPO).files["MANIFEST.toml"].content.decode("utf-8")
    assert 'Components = ["gateway", "websites"]' in manifest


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


def test_laptop_manifest_holds_image_boundary(tmp_path: Path) -> None:
    image = _write(
        tmp_path / "Containerfile",
        (REPO / "hosts/laptop/image/Containerfile").read_text(encoding="utf-8"),
    )
    proc = _run(BOUNDARY, "--host", "laptop", "--image", str(image))

    assert proc.returncode == 0, proc.stderr
    layer_root = SYSEXT
    assert sorted(path.parent.name for path in layer_root.glob("*/manifest.toml")) == [
        "laptop-credential-apps",
        "laptop-desktop-runtime",
        "laptop-session-apps",
    ]
    for layer in (
        "laptop-desktop-runtime",
        "laptop-session-apps",
        "laptop-credential-apps",
    ):
        (layer_root / layer / "manifest.toml").read_text(encoding="utf-8")


def test_stager_requires_a_layer_when_the_host_has_several(tmp_path: Path) -> None:
    proc = _run(STAGE, "--host", "laptop", "--out", str(tmp_path / "out"))

    assert proc.returncode == 2
    assert "--layer is required" in proc.stderr


def test_stager_stages_each_layer_payload(tmp_path: Path) -> None:
    expected = {
        "laptop-desktop-runtime": "usr/lib/udev/rules.d/90-hide-loop-volumes.rules",
        "laptop-session-apps": "usr/share/umbriel/config.toml",
        "laptop-credential-apps": "usr/share/applications/zen.desktop",
    }
    for layer, relative in expected.items():
        out = tmp_path / layer
        proc = _run(STAGE, "--host", "laptop", "--layer", layer, "--out", str(out))
        assert proc.returncode == 0, (layer, proc.stderr)
        assert (out / relative).is_file(), layer
        assert not (out / "opt").exists(), layer


def test_boundary_refuses_image_quadlet_outside_boot_contract(tmp_path: Path) -> None:
    manifest = _write(tmp_path / "payload.tsv", "")
    image = _write(
        tmp_path / "image",
        "FROM scratch\n"
        "COPY components/agent/resources/agent-local.container "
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
        "COPY components/agent/resources/agent-local.container "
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
        "FROM scratch\nCOPY components/agent/resources /usr/share/containers/systemd/\n",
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
        "COPY components/agent/resources/agent-local.container "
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


def test_boundary_refuses_etc_in_generated_file_list(tmp_path: Path) -> None:
    files = _write(tmp_path / "files.txt", "/etc/forbidden.conf\n")

    proc = _run(
        BOUNDARY,
        "--image",
        "/dev/null",
        "--files",
        f"laptop-desktop-runtime={files}",
    )

    assert proc.returncode == 1
    assert "/etc is forbidden" in proc.stderr


def test_boundary_refuses_collision_between_two_layer_manifests(tmp_path: Path) -> None:
    first = _write(
        tmp_path / "first.tsv",
        f"{CONFIG_SOURCE}\t/usr/share/umbriel/config.toml\n",
    )
    second = _write(
        tmp_path / "second.tsv",
        f"{CONFIG_SOURCE}\t/usr/share/umbriel/config.toml\n",
    )

    proc = _run(
        BOUNDARY,
        "--image",
        "/dev/null",
        "--manifest",
        str(first),
        "--manifest",
        str(second),
    )

    assert proc.returncode == 1
    assert "collision" in proc.stderr
    assert "/usr/share/umbriel/config.toml" in proc.stderr


def test_boundary_accepts_staged_host_layer_against_its_own_manifest(tmp_path: Path) -> None:
    payload = tmp_path / "payload"
    stage = _run(
        STAGE,
        "--host",
        "laptop",
        "--layer",
        "laptop-session-apps",
        "--out",
        str(payload),
    )
    assert stage.returncode == 0, stage.stderr
    image = _write(
        tmp_path / "Containerfile",
        (REPO / "hosts/laptop/image/Containerfile").read_text(encoding="utf-8"),
    )
    proc = _run(
        BOUNDARY,
        "--host",
        "laptop",
        "--image",
        str(image),
        "--payload",
        f"laptop-session-apps={payload}",
    )

    assert proc.returncode == 0, proc.stderr


def test_boundary_refuses_generated_payload_collision_with_image(tmp_path: Path) -> None:
    payload = tmp_path / "payload"
    _write(payload / "usr/share/umbriel/config.toml", "payload\n")
    source = _write(tmp_path / "config.toml", "image\n")
    image = _write(
        tmp_path / "image",
        f"FROM scratch\nCOPY {source} /usr/share/umbriel/config.toml\n",
    )

    proc = _run(
        BOUNDARY,
        "--image",
        str(image),
        "--payload",
        f"laptop-desktop-runtime={payload}",
    )

    assert proc.returncode == 1
    assert "/usr/share/umbriel/config.toml" in proc.stderr
    assert "image" in proc.stderr


def test_boundary_allows_overlapping_directories_with_disjoint_files(tmp_path: Path) -> None:
    payload = tmp_path / "payload"
    _write(payload / "usr/share/umbriel/one.toml", "one\n")
    files = _write(tmp_path / "files.txt", "/usr/share/umbriel/two.toml\n")
    image = _write(tmp_path / "image", "FROM scratch\n")

    proc = _run(
        BOUNDARY,
        "--image",
        str(image),
        "--payload",
        f"laptop-desktop-runtime={payload}",
        "--files",
        f"another-layer={files}",
    )

    assert proc.returncode == 0, proc.stderr


def test_boundary_refuses_generated_payload_collision_between_layers(tmp_path: Path) -> None:
    first = tmp_path / "first"
    second = tmp_path / "second"
    _write(first / "usr/share/umbriel/config.toml", "first\n")
    _write(second / "usr/share/umbriel/config.toml", "second\n")
    image = _write(tmp_path / "image", "FROM scratch\n")

    proc = _run(
        BOUNDARY,
        "--image",
        str(image),
        "--payload",
        f"laptop-desktop-runtime={first}",
        "--payload",
        f"laptop-apps={second}",
    )

    assert proc.returncode == 1
    assert "collision" in proc.stderr
    assert "/usr/share/umbriel/config.toml" in proc.stderr


def test_boundary_refuses_etc_payload_rows(tmp_path: Path) -> None:
    image = _write(tmp_path / "image", "FROM scratch\n")
    manifest = _write(tmp_path / "payload.tsv", f"{CONFIG_SOURCE}\t/etc/umbriel/config.toml\n")

    proc = _run(BOUNDARY, "--manifest", str(manifest), "--image", str(image))

    assert proc.returncode == 1
    assert "/etc is forbidden" in proc.stderr
