"""Shared template rendering, module validation and module-scoped boot inputs."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from homelab.tooling import images
from homelab.tooling.modules import (
    HOSTS,
    ModuleError,
    boot_input_files,
    load_catalog,
    load_selection,
    render_host_text,
    stage_build_context,
)

REPO = Path(__file__).resolve().parents[3]
SRC = REPO / "units/tooling/src"


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def make_module(repo: Path, name: str, *, requires: tuple[str, ...] = (), body: str = "") -> None:
    write(
        repo / f"units/platform/state/modules/{name}/module.toml",
        f'name = "{name}"\nrequires = [{", ".join(f"{r!r}" for r in requires)}]\n'
        + ("inputs = []\n" if not requires else ""),
    )
    if body:
        write(
            repo / f"units/platform/state/modules/{name}/fragments/main.Containerfile",
            body,
        )


def make_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    write(repo / "pyproject.toml", "[project]\nname = 'fixture'\n")
    write(repo / "units/platform/state/modules/Containerfile.in", "{{HOST_FRAGMENT}}\n")
    make_module(
        repo,
        "core-boot",
        body="FROM ${BASE_IMAGE}\nCOPY units/core-data/ /usr/libexec/core/\n",
    )
    make_module(
        repo,
        "sysext-support",
        requires=("core-boot",),
        body="RUN echo {{HOST}} >/run/{{HOST}}-fragment\n",
    )
    make_module(
        repo,
        "extra",
        requires=("core-boot",),
        body="COPY units/extra-data/ /usr/libexec/extra/\n",
    )
    make_module(
        repo,
        "needs-extra",
        requires=("extra",),
        body="RUN true\n",
    )
    write(repo / "units/hosts/server/image/modules.txt", "core-boot\nsysext-support\n")
    write(
        repo / "units/hosts/server/image/fragments/host.Containerfile",
        "{{include:core-boot:main}}\n{{include:sysext-support:main}}\n",
    )
    write(
        repo / "units/hosts/server/image/fragments/inputs.toml", 'paths = ["units/core-data/**"]\n'
    )
    write(repo / "units/core-data/file", "core\n")
    write(repo / "units/extra-data/file", "extra\n")
    write(repo / "units/unrelated/file", "unrelated\n")
    write(repo / "units/platform/state/pins.env", "BASE_IMAGE=ghcr.io/example/base:stable\n")
    return repo


def run_cli(args: list[str], *, cwd: Path) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(SRC)
    return subprocess.run(
        [sys.executable, "-m", "homelab.tooling.cli", *args],
        cwd=cwd,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )


def test_render_is_deterministic_and_stage_context_contains_only_selected_modules(
    tmp_path: Path,
) -> None:
    repo = make_repo(tmp_path)
    first = render_host_text(repo, "server")
    second = render_host_text(repo, "server")
    assert first == second
    assert "COPY units/core-data/ /usr/libexec/core/" in first
    assert "RUN echo server >/run/server-fragment" in first
    assert "{{include:" not in first
    assert "{{HOST}}" not in first
    assert "extra-data" not in first

    proc = run_cli(["render-host", "server"], cwd=repo)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == first

    out = tmp_path / "rendered"
    written = run_cli(["render-host", "--host", "server", "--out", str(out)], cwd=repo)
    assert written.returncode == 0, written.stderr
    assert out.read_text(encoding="utf-8") == first

    context = tmp_path / "context"
    containerfile = stage_build_context(repo, "server", first, context)
    assert containerfile.read_text(encoding="utf-8") == first
    assert (context / "units/core-data/file").is_file()
    assert (context / "units/platform/state/modules/core-boot/module.toml").is_file()
    assert (context / "units/platform/state/modules/sysext-support/module.toml").is_file()
    assert not (context / "units/platform/state/modules/extra").exists()
    assert not (context / "units/extra-data").exists()


def test_selection_validation_rejects_unknown_duplicate_missing_and_unmet(
    tmp_path: Path,
) -> None:
    repo = make_repo(tmp_path)
    selection = repo / "units/hosts/server/image/modules.txt"
    cases = {
        "unknown module in server selection: nope": "core-boot\nsysext-support\nnope\n",
        "duplicate module in server selection: core-boot": "core-boot\ncore-boot\nsysext-support\n",
        "missing required module: sysext-support": "core-boot\n",
        "missing required module: core-boot": "sysext-support\n",
        "requires module extra": "core-boot\nsysext-support\nneeds-extra\n",
    }
    for message, text in cases.items():
        selection.write_text(text, encoding="utf-8")
        with pytest.raises(ModuleError, match=message):
            render_host_text(repo, "server")
    proc = run_cli(["render-host", "server"], cwd=repo)
    assert proc.returncode == 2
    assert "requires module extra" in proc.stderr


def test_validation_rejects_forbidden_module_content_and_bad_includes(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    bad = repo / "units/platform/state/modules/core-boot/fragments/bad.Containerfile"
    write(bad, "COPY secrets/vault.yml /etc/vault.yml\n")
    with pytest.raises(ModuleError, match="forbidden"):
        render_host_text(repo, "server")
    bad.unlink()

    host = repo / "units/hosts/server/image/fragments/host.Containerfile"
    host.write_text("{{include:extra:main}}\n", encoding="utf-8")
    with pytest.raises(ModuleError, match="not selected"):
        render_host_text(repo, "server")
    host.write_text("{{include:core-boot:missing}}\n", encoding="utf-8")
    with pytest.raises(ModuleError, match="unknown fragment"):
        render_host_text(repo, "server")
    host.write_text("{{include:core-boot:main}}\n", encoding="utf-8")
    (repo / "units/platform/state/modules/core-boot/fragments/main.Containerfile").write_text(
        "{{include:core-boot:main}}\n", encoding="utf-8"
    )
    with pytest.raises(ModuleError, match="include cycle"):
        render_host_text(repo, "server")


def test_template_and_module_manifest_parsing_fails_closed(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    template = repo / "units/platform/state/modules/Containerfile.in"
    template.write_text("{{HOST_FRAGMENT}}\n", encoding="utf-8")
    manifest = repo / "units/platform/state/modules/core-boot/module.toml"
    manifest.write_text('name = "core-boot"\nunknown = 1\n', encoding="utf-8")
    with pytest.raises(ModuleError, match="unknown module.toml fields"):
        load_catalog(repo)
    manifest.write_text('name = "core-boot"\nrequires = ["absent"]\n', encoding="utf-8")
    with pytest.raises(ModuleError, match="requires unknown module"):
        load_catalog(repo)
    manifest.write_text("name = [broken\n", encoding="utf-8")
    with pytest.raises(ModuleError, match="malformed module.toml"):
        load_catalog(repo)
    manifest.write_text('name = "core-boot"\nrequires = []\n', encoding="utf-8")
    template.write_text("no slot\n", encoding="utf-8")
    with pytest.raises(ModuleError, match="missing the"):
        render_host_text(repo, "server")
    template.unlink()
    with pytest.raises(ModuleError, match="template is missing"):
        render_host_text(repo, "server")


def test_module_file_manifest_requires_absolute_unique_destinations(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    manifest = repo / "units/platform/state/modules/core-boot/module.toml"
    base = 'name = "core-boot"\nrequires = []\ninputs = []\n'
    manifest.write_text(base + 'files = ["relative/path"]\n', encoding="utf-8")
    with pytest.raises(ModuleError, match="absolute image path"):
        load_catalog(repo)
    manifest.write_text(base + 'files = ["/usr/bin/a", "/usr/bin/a"]\n', encoding="utf-8")
    with pytest.raises(ModuleError, match="duplicate file destination"):
        load_catalog(repo)
    manifest.write_text(base + 'files = ["/usr/bin/a", "/usr/bin/b"]\n', encoding="utf-8")
    catalog = load_catalog(repo)
    assert catalog["core-boot"].files == ("/usr/bin/a", "/usr/bin/b")


def test_boot_inputs_cover_selected_modules_template_fragments_pins_and_base(
    tmp_path: Path,
) -> None:
    repo = make_repo(tmp_path)
    files = boot_input_files(repo, "server")
    assert "units/hosts/server/image/modules.txt" in files
    assert "units/hosts/server/image/fragments/host.Containerfile" in files
    assert "units/platform/state/modules/Containerfile.in" in files
    assert "units/platform/state/modules/core-boot/module.toml" in files
    assert "units/platform/state/modules/sysext-support/fragments/main.Containerfile" in files
    assert "units/platform/state/pins.env" in files
    assert "units/core-data/file" in files
    assert "units/extra-data/file" not in files
    assert "units/unrelated/file" not in files
    assert not any("modules/extra/" in path for path in files)

    def digest(base: str = "sha256:aaa") -> str:
        return images.boot_inputs_digest(repo, "server", base)

    first = digest()
    assert first == digest()
    assert digest("sha256:bbb") != first
    selected = repo / "units/platform/state/modules/core-boot/module.toml"
    selected.write_text(selected.read_text() + "# changed\n", encoding="utf-8")
    changed = digest()
    assert changed != first

    for path in (
        repo / "units/platform/state/modules/extra/module.toml",
        repo / "units/extra-data/file",
        repo / "units/unrelated/file",
    ):
        if path.suffix == ".toml":
            path.write_text(path.read_text() + "# change\n", encoding="utf-8")
        else:
            path.write_text(path.read_text() + "change\n", encoding="utf-8")
    assert digest() == changed


def test_build_image_refuses_invalid_selection_before_invoking_engine(tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    selection = repo / "units/hosts/server/image/modules.txt"
    selection.write_text("core-boot\n", encoding="utf-8")
    log = tmp_path / "engine.log"
    engine = tmp_path / "podman"
    write(engine, f'#!/bin/sh\nprintf "%s\\n" "$@" > "{log}"\n')
    engine.chmod(0o755)
    env = os.environ.copy()
    env["PYTHONPATH"] = str(SRC)
    env["ENGINE"] = str(engine)
    env["BASE_DIGEST"] = "sha256:" + "a" * 64
    proc = subprocess.run(
        [sys.executable, "-m", "homelab.tooling.cli", "build-image", "server"],
        cwd=repo,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 2
    assert "missing required module: sysext-support" in proc.stderr
    assert not log.exists()


def test_approved_repository_catalog_and_selections_are_valid() -> None:
    catalog = load_catalog(REPO)
    assert set(catalog) >= {
        "core-boot",
        "boot-helper-runtime",
        "boot-secrets",
        "storage-zfs",
        "local-auth",
        "tailnet",
        "firewall",
        "update-plane",
        "container-policy",
        "materia-runtime",
        "sysext-support",
        "hardware-nvidia",
        "desktop-login",
    }
    for host in HOSTS:
        names = [module.name for module in load_selection(REPO, host, catalog)]
        assert "core-boot" in names and "sysext-support" in names
        assert not (REPO / f"units/hosts/{host}/image/Containerfile").exists()
        rendered = render_host_text(REPO, host)
        assert "{{include:" not in rendered
    server = [m.name for m in load_selection(REPO, "server", catalog)]
    laptop = [m.name for m in load_selection(REPO, "laptop", catalog)]
    tang = [m.name for m in load_selection(REPO, "tang", catalog)]
    assert {"boot-secrets", "storage-zfs", "hardware-nvidia"} <= set(server)
    assert "desktop-login" in laptop and "tailnet" not in laptop
    assert "boot-helper-runtime" not in tang
