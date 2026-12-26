"""Sysext layer manifests: naming, config rendering, metadata and explicit checks."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
LAYER = REPO / "units/platform/state/sysext/layer.py"


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def run(*args: str, cwd: Path = REPO) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(LAYER), *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )


def layer_repo(tmp_path: Path, layers: dict[str, str]) -> Path:
    repo = tmp_path / "repo"
    for name, manifest in layers.items():
        base = repo / "units/hosts/laptop/state/sysext/layers" / name
        _ = write(base / "manifest.toml", manifest)
        write(base / "payload.tsv", f"source-{name}\t/usr/share/homelab/{name}.conf\n")
        write(base / "packages.txt", "")
    return repo


def test_short_layer_names_are_host_qualified_and_release_streams_independent(
    tmp_path: Path,
) -> None:
    repo = layer_repo(
        tmp_path,
        {
            "desktop": 'name = "desktop"\ndescription = "desktop"\n',
            "apps": 'name = "laptop-apps"\n',
        },
    )
    desktop = run("resolve", "--repo", str(repo), "--host", "laptop", "--layer", "desktop")
    assert desktop.returncode == 0, desktop.stderr
    values = dict(line.split("=", 1) for line in desktop.stdout.splitlines())
    assert values["LAYER_NAME"] == "laptop-desktop"
    assert values["LAYER_ASSET"] == "laptop-desktop.sysext.raw"
    assert values["LAYER_EXTENSION_RELEASE"] == "extension-release.laptop-desktop"
    assert values["LAYER_RELEASE_TAG"] == "sysext-laptop-desktop-latest"
    apps = run("resolve", "--repo", str(repo), "--host", "laptop", "--layer", "laptop-apps")
    assert apps.returncode == 0, apps.stderr
    apps_values = dict(line.split("=", 1) for line in apps.stdout.splitlines())
    assert apps_values["LAYER_ASSET"] == "laptop-apps.sysext.raw"
    assert apps_values["LAYER_RELEASE_TAG"] == "sysext-laptop-apps-latest"
    assert apps_values["LAYER_ASSET"] != values["LAYER_ASSET"]


def test_layer_metadata_aliases_render_into_image_config(tmp_path: Path) -> None:
    repo = layer_repo(
        tmp_path,
        {
            "apps": (
                'name = "laptop-apps"\n'
                "required = true\n"
                'capability = "/usr/bin/start-umbriel"\n'
                'enable_units = ["multi-user.target:demo.service"]\n'
                "reload_manager = true\n"
                'restart_units = ["session.service"]\n'
                'reload_or_restart_units = ["portal.service"]\n'
                'enable_user_units = ["sockets.target:demo.socket"]\n'
                "sysusers = true\n"
                "tmpfiles = true\n"
                "udev_reload = true\n"
            ),
            "raw": (
                'name = "laptop-raw"\n'
                "[metadata]\n"
                'EXTENSION_RELOAD_MANAGER = "1"\n'
                'EXTENSION_RESTART_UNITS = "one.service two.service"\n'
                'EXTENSION_RELOAD_OR_RESTART_UNITS = "three.service"\n'
            ),
        },
    )
    out = tmp_path / "layers.toml"
    proc = run(
        "config",
        "--repo",
        str(repo),
        "--host",
        "laptop",
        "--out",
        str(out),
        "--require-paths",
    )
    assert proc.returncode == 0, proc.stderr
    import tomllib

    doc = tomllib.loads(out.read_text(encoding="utf-8"))
    assert doc["host"] == "laptop"
    layers = {entry["name"]: entry for entry in doc["layers"]}
    assert layers["laptop-apps"]["required"] is True
    assert layers["laptop-apps"]["capability"] == "/usr/bin/start-umbriel"
    assert layers["laptop-apps"]["enable_units"] == ["multi-user.target:demo.service"]
    assert layers["laptop-apps"]["reload_manager"] is True
    assert layers["laptop-apps"]["restart_units"] == ["session.service"]
    assert layers["laptop-apps"]["reload_or_restart_units"] == ["portal.service"]
    assert layers["laptop-apps"]["enable_user_units"] == ["sockets.target:demo.socket"]
    assert layers["laptop-apps"]["sysusers"] is True
    assert layers["laptop-apps"]["tmpfiles"] is True
    assert layers["laptop-apps"]["udev_reload"] is True
    assert layers["laptop-raw"]["reload_manager"] is True
    assert layers["laptop-raw"]["restart_units"] == ["one.service", "two.service"]
    assert layers["laptop-raw"]["reload_or_restart_units"] == ["three.service"]


def test_no_layers_renders_empty_config_and_rejects_non_laptop(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "units/hosts/laptop/state/sysext/layers").mkdir(parents=True)
    out = tmp_path / "layers.toml"
    proc = run("config", "--repo", str(repo), "--host", "laptop", "--out", str(out))
    assert proc.returncode == 0, proc.stderr
    import tomllib

    doc = tomllib.loads(out.read_text(encoding="utf-8"))
    assert doc == {"host": "laptop", "layers": []}
    server = run("config", "--repo", str(repo), "--host", "server", "--out", str(out))
    assert server.returncode == 2
    assert "unknown host: server" in server.stderr


def test_manifest_refuses_etc_payload_and_duplicate_paths(tmp_path: Path) -> None:
    repo = layer_repo(tmp_path, {"apps": 'name = "laptop-apps"\n'})
    base = repo / "units/hosts/laptop/state/sysext/layers/apps"
    write(base / "payload.tsv", "source-apps\t/etc/apps.conf\n")
    boundary = run(
        "check",
        "--repo",
        str(repo),
        "--host",
        "laptop",
        "--image",
        "/dev/null",
        "--manifest",
        str(base / "payload.tsv"),
    )
    assert boundary.returncode == 1
    assert "/etc is forbidden" in boundary.stderr


def test_host_image_package_parser_reads_multiline_dnf_install(tmp_path: Path) -> None:
    image = write(
        tmp_path / "Containerfile",
        "# comment dnf5 install commented-package\n"
        "FROM scratch\n"
        "RUN set -eux; \\\n"
        "    dnf5 -y --setopt=install_weak_deps=False install \\\n"
        "      greetd libnotify \\\n"
        "      NetworkManager-wifi; \\\n"
        "    printf '[Daemon]\\n' > /etc/example.conf\n"
        "RUN echo dnf5 install not-a-package; true\n",
    )
    proc = run("image-packages", "--image", str(image))
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.splitlines() == ["NetworkManager-wifi", "greetd", "libnotify"]


def test_closure_layer_is_derived_from_manifests(tmp_path: Path) -> None:
    repo = layer_repo(
        tmp_path,
        {
            "desktop": 'name = "desktop"\nclosure = true\n',
            "apps": 'name = "laptop-apps"\nrequires = ["desktop"]\n',
        },
    )
    proc = run("closure", "--repo", str(repo), "--host", "laptop")
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "laptop-desktop"

    duplicate = layer_repo(
        tmp_path / "duplicate",
        {
            "desktop": 'name = "desktop"\nclosure = true\n',
            "other": 'name = "other"\nclosure = true\n',
        },
    )
    bad = run("closure", "--repo", str(duplicate), "--host", "laptop")
    assert bad.returncode == 2
    assert "more than one closure layer" in bad.stderr


def test_current_laptop_layer_asset_and_release_match_convention(tmp_path: Path) -> None:
    layers = (
        "laptop-desktop-runtime",
        "laptop-session-apps",
        "laptop-credential-apps",
        "laptop-print-runtime",
    )
    missing = run("resolve", "--repo", str(REPO), "--host", "laptop")
    assert missing.returncode == 2
    assert "--layer is required" in missing.stderr
    for layer in layers:
        proc = run("resolve", "--repo", str(REPO), "--host", "laptop", "--layer", layer)
        assert proc.returncode == 0, (layer, proc.stderr)
        values = dict(line.split("=", 1) for line in proc.stdout.splitlines())
        assert values["LAYER_NAME"].strip("'") == layer
        assert values["LAYER_ASSET"].strip("'") == f"{layer}.sysext.raw"
        assert values["LAYER_EXTENSION_RELEASE"].strip("'") == f"extension-release.{layer}"
        assert values["LAYER_RELEASE_TAG"].strip("'") == f"sysext-{layer}-latest"
        assert values["REQUIRED"] == "1"
        assert values["CAPABILITY"].strip("'").startswith("/")
    desktop = run(
        "resolve", "--repo", str(REPO), "--host", "laptop", "--layer", "laptop-desktop-runtime"
    )
    desktop_values = dict(line.split("=", 1) for line in desktop.stdout.splitlines())
    assert desktop_values["CLOSURE"] == "1"
    assert desktop_values["SYSUSERS"] == "1"
    assert desktop_values["TMPFILES"] == "1"
    assert desktop_values["UDEV_RELOAD"] == "1"
    out = tmp_path / "layers.toml"
    config = run(
        "config",
        "--repo",
        str(REPO),
        "--host",
        "laptop",
        "--out",
        str(out),
        "--require-paths",
    )
    assert config.returncode == 0, config.stderr
    import tomllib

    doc = tomllib.loads(out.read_text(encoding="utf-8"))
    names = [entry["name"] for entry in doc["layers"]]
    assert sorted(names) == sorted(layers)
    assert names.index("laptop-desktop-runtime") < names.index("laptop-session-apps")
    assert names.index("laptop-desktop-runtime") < names.index("laptop-credential-apps")
    assert names.index("laptop-desktop-runtime") < names.index("laptop-print-runtime")
    by_name = {entry["name"]: entry for entry in doc["layers"]}
    assert by_name["laptop-desktop-runtime"]["closure"] is True
    assert by_name["laptop-desktop-runtime"]["sysusers"] is True
    assert by_name["laptop-session-apps"]["requires"] == ["laptop-desktop-runtime"]
    assert by_name["laptop-print-runtime"]["requires"] == ["laptop-desktop-runtime"]
    assert by_name["laptop-print-runtime"]["enable_units"] == [
        "sockets.target:cups.socket",
        "multi-user.target:cups.path",
    ]
    assert by_name["laptop-print-runtime"]["tmpfiles"] is True
    assert by_name["laptop-print-runtime"]["udev_reload"] is True
    assert os.access(REPO / "units/platform/state/sysext/build.sh", os.X_OK)
