"""Derived plane catalog, change-impact CLI and structural plane guards."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
from homelab.tooling import change_impact as impact
from homelab.tooling.modules import HOSTS, declared_boot_patterns, load_selection

REPO = Path(__file__).resolve().parents[3]
SRC = REPO / "units" / "tooling" / "src"


def run_cli(
    args: list[str],
    *,
    cwd: Path = REPO,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    full_env = os.environ.copy()
    full_env.pop("GITHUB_OUTPUT", None)
    full_env.pop("GITHUB_STEP_SUMMARY", None)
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


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def write_allowlist(repo: Path, host: str) -> Path:
    selection = load_selection(repo, host)
    sources = declared_boot_patterns(repo, host)
    destinations = sorted(impact.image_destination_files(repo, host))
    packages = sorted(impact.rendered_packages(repo, host))
    units = sorted(impact.rendered_enabled_units(repo, host))
    lines = [
        "schema = 1",
        f'host = "{host}"',
        "modules = [" + ", ".join(f'"{module.name}"' for module in selection) + "]",
        "sources = [" + ", ".join(f'"{source}"' for source in sources) + "]",
        "destinations = [" + ", ".join(f'"{dest}"' for dest in destinations) + "]",
        "packages = [" + ", ".join(f'"{package}"' for package in packages) + "]",
        "enabled_units = [" + ", ".join(f'"{unit}"' for unit in units) + "]",
        "legacy = []",
    ]
    return write(repo / f"units/hosts/{host}/image/boot-allowlist.toml", "\n".join(lines) + "\n")


def make_guard_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    write(repo / "pyproject.toml", "[project]\nname = 'fixture'\n")
    write(repo / "units/platform/state/modules/Containerfile.in", "{{HOST_FRAGMENT}}\n")
    write(
        repo / "units/platform/state/modules/core-boot/module.toml",
        'name = "core-boot"\n'
        "requires = []\n"
        'fragments = ["fragments/main.Containerfile"]\n'
        'inputs = ["units/core-data/**"]\n'
        'files = ["/usr/libexec/core/file", "/usr/libexec/core/"]\n',
    )
    write(
        repo / "units/platform/state/modules/core-boot/fragments/main.Containerfile",
        "COPY units/core-data/ /usr/libexec/core/\n",
    )
    write(
        repo / "units/platform/state/modules/sysext-support/module.toml",
        'name = "sysext-support"\nrequires = ["core-boot"]\n'
        'fragments = ["fragments/main.Containerfile"]\ninputs = []\nfiles = []\n',
    )
    write(
        repo / "units/platform/state/modules/sysext-support/fragments/main.Containerfile",
        "RUN true\n",
    )
    write(repo / "units/core-data/file", "data\n")
    write(repo / "units/hosts/server/image/modules.txt", "core-boot\nsysext-support\n")
    write(
        repo / "units/hosts/server/image/fragments/host.Containerfile",
        "FROM scratch\n"
        "{{include:core-boot:main}}\n"
        "{{include:sysext-support:main}}\n"
        "COPY units/hosts/server/state/rootfs/ /\n",
    )
    write(
        repo / "units/hosts/server/image/fragments/inputs.toml",
        'paths = ["units/hosts/server/state/rootfs/**"]\n',
    )
    write(repo / "units/hosts/server/state/rootfs/etc/profile", "fixture\n")
    # A baseline layer manifest and a dotfiles runtime file, both owned.
    write(
        repo / "units/hosts/laptop/state/sysext/layers/laptop-runtime/manifest.toml",
        'name = "laptop-runtime"\ndescription = "fixture"\nfiles = ["/usr/share/fixture/network"]\n',
    )
    write(
        repo / "units/dotfiles/engine/unit.toml",
        'kind = "tooling"\nscope = "user"\n',
    )
    write(
        repo / "units/dotfiles/engine/state/script.sh",
        "#!/bin/sh\nprintf 'ok\\n'\n",
    )
    write_allowlist(repo, "server")
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.email=a@b",
            "-c",
            "user.name=t",
            "commit",
            "-qm",
            "fixture",
        ],
        check=True,
    )
    return repo


def test_catalog_maps_every_tracked_path_without_hand_lists() -> None:
    catalog = impact.build_catalog(REPO)
    assert catalog.tracked
    unowned = [path for path in catalog.tracked if catalog.impact(path).unowned]
    assert unowned == []
    cases = {
        "units/hosts/server/image/modules.txt": ("bootc", ("server-image",), "soft"),
        "units/hosts/laptop/image/fragments/host.Containerfile": (
            "bootc",
            ("laptop-image",),
            "full",
        ),
        "units/platform/state/modules/Containerfile.in": (
            "bootc",
            ("server-image", "edge-image", "laptop-image", "tang-image"),
            "full",
        ),
        "units/platform/state/modules/hardware-nvidia/module.toml": (
            "bootc",
            ("server-image",),
            "soft",
        ),
        "units/hosts/laptop/state/sysext/layers/laptop-network/manifest.toml": (
            ("bootc", "sysext"),
            ("laptop-image", "laptop-laptop-network.sysext"),
            "full",
        ),
        "units/materia/state/components/agent/MANIFEST.toml": (
            "materia",
            ("materia:agent",),
            "none",
        ),
        "units/dotfiles/personal/state/mise.personal.toml": (
            "mise",
            ("dotfiles:personal",),
            "none",
        ),
        "units/hosts/laptop/state/dotfiles/desktop-linux/mise.desktop-linux.toml": (
            "mise",
            ("dotfiles:desktop-linux",),
            "none",
        ),
        "units/hosts/work/state/dotfiles/work/mise.work.toml": (
            "mise",
            ("dotfiles:work",),
            "none",
        ),
        "units/dotfiles/desktop-linux/state/mise.desktop-linux.toml": (
            "mise",
            ("dotfiles:desktop-linux",),
            "none",
        ),
        "units/dotfiles/work/unit.toml": ("mise", ("dotfiles:work",), "none"),
        "units/tofu/state/main.tf": ("tofu", ("tofu",), "none"),
        ".github/workflows/check.yml": ("ci", ("ci",), "none"),
        "docs/conventions.md": ("ci", ("ci",), "none"),
    }
    for path, (plane, artifacts, reboot) in cases.items():
        result = catalog.impact(path)
        expected_planes = plane if isinstance(plane, tuple) else (plane,)
        assert result.planes == expected_planes, (path, result)
        assert result.artifacts == artifacts, (path, result)
        assert result.reboot == reboot, (path, result)
    # Runtime-only workspace and README paths are not boot inputs.
    for path in (
        "units/python-base/README.md",
        "units/materia/state/secrets/vault.yml",
        "units/tooling/src/homelab/tooling/storage.py",
        "units/agents/data-plane/src/homelab/data_plane/__init__.py",
    ):
        assert "bootc" not in catalog.impact(path).planes, path
    python_base = catalog.impact("units/python-base/image/Containerfile")
    assert "tang-image" not in python_base.artifacts
    assert {"server-image", "edge-image", "laptop-image"} <= set(python_base.artifacts)


def test_cli_reports_artifacts_plane_reboot_and_json(tmp_path: Path) -> None:
    changed = tmp_path / "changed"
    changed.write_text(
        "units/platform/state/modules/hardware-nvidia/module.toml\n"
        "units/hosts/laptop/state/sysext/layers/laptop-network/manifest.toml\n"
        "units/tofu/state/main.tf\n",
        encoding="utf-8",
    )
    proc = run_cli(["change-impact", "--paths", str(changed)])
    assert proc.returncode == 0, proc.stderr
    lines = proc.stdout.splitlines()
    assert (
        "units/platform/state/modules/hardware-nvidia/module.toml\tbootc\tserver-image\tsoft"
        in lines
    )
    assert (
        "units/hosts/laptop/state/sysext/layers/laptop-network/manifest.toml"
        "\tbootc,sysext\tlaptop-image,laptop-laptop-network.sysext\tfull"
    ) in lines
    assert "units/tofu/state/main.tf\ttofu\ttofu\tnone" in lines

    proc = run_cli(["change-impact", "--changed", "HEAD", "HEAD", "--json"])
    assert proc.returncode == 0, proc.stderr

    output = tmp_path / "github-output"
    summary = tmp_path / "summary"
    proc = run_cli(
        ["change-impact", "--paths", str(changed), "--github-output"],
        env={"GITHUB_OUTPUT": str(output), "GITHUB_STEP_SUMMARY": str(summary)},
    )
    assert proc.returncode == 0, proc.stderr
    fields = dict(line.split("=", 1) for line in output.read_text().splitlines())
    assert fields["reboot-impact"] == "full"
    assert "server-image" in fields["affected-artifacts"]
    assert "bootc" in fields["planes"]
    assert "reboot impact" in summary.read_text()


def test_check_passes_on_repository_and_reports_guards() -> None:
    proc = run_cli(["change-impact", "--check"])
    assert proc.returncode == 0, proc.stderr
    assert "0 unowned, 0 guard finding(s)" in proc.stdout
    assert "reboot impact: none" in proc.stdout
    json_proc = run_cli(["change-impact", "--check", "--json"])
    assert json_proc.returncode == 0, json_proc.stderr
    document = json.loads(json_proc.stdout)
    assert document["guards"] == []
    assert document["reboot_impact"] == "none"


def test_unowned_path_fails() -> None:
    proc = run_cli(["change-impact", "--path", "units/unknown/scratch.txt"])
    assert proc.returncode == 1
    assert "unowned" in proc.stderr
    assert "units/unknown/scratch.txt" in proc.stderr
    assert "unowned\t-unowned-" not in proc.stdout
    assert "units/unknown/scratch.txt\tunowned\t-\tnone" in proc.stdout
    tracked_proc = run_cli(["change-impact", "--path", "units/unknown/scratch.txt", "--check"])
    assert tracked_proc.returncode == 1


def test_boot_allowlist_passes_for_fixture_and_fails_on_scope_growth(tmp_path: Path) -> None:
    repo = make_guard_repo(tmp_path)
    assert impact.guard_findings(repo) == []
    module = repo / "units/platform/state/modules/core-boot/module.toml"
    original = module.read_text(encoding="utf-8")
    module.write_text(
        original.replace(
            'inputs = ["units/core-data/**"]', 'inputs = ["units/core-data/**", "units/extra/**"]'
        ),
        encoding="utf-8",
    )
    findings = impact.boot_scope_findings(repo, "server")
    assert any(
        finding.rule == "boot-scope" and "units/extra/**" in finding.message for finding in findings
    )

    # Editing the allowlist in the same commit is the declared boot-contract edit.
    write(repo / "units/extra/file", "extra\n")
    allowlist = repo / "units/hosts/server/image/boot-allowlist.toml"
    data = tomllib.loads(allowlist.read_text(encoding="utf-8"))
    data["sources"].append("units/extra/**")
    allowlist.write_text(
        "schema = 1\n"
        'host = "server"\n'
        "modules = [" + ", ".join(f'"{item}"' for item in data["modules"]) + "]\n"
        "sources = [" + ", ".join(f'"{item}"' for item in data["sources"]) + "]\n"
        "destinations = [" + ", ".join(f'"{item}"' for item in data["destinations"]) + "]\n"
        "packages = []\n"
        "enabled_units = []\n"
        "legacy = []\n",
        encoding="utf-8",
    )
    assert impact.boot_scope_findings(repo, "server") == []

    # A new installed file under the declared host inputs is boot-scope growth too.
    write(repo / "units/hosts/server/state/rootfs/etc/extra", "new\n")
    findings = impact.boot_scope_findings(repo, "server")
    assert any(
        finding.rule == "boot-scope" and "/etc/extra" in finding.message for finding in findings
    )


def test_module_and_layer_manifests_reject_wrong_plane_etc_and_collisions(
    tmp_path: Path,
) -> None:
    repo = make_guard_repo(tmp_path)
    layer = repo / "units/hosts/server/state/sysext/layers/server-network/manifest.toml"
    write(
        layer,
        'name = "server-network"\ndescription = "fixture"\n'
        'files = ["/etc/network/config", "/usr/libexec/core/file"]\n',
    )
    findings = impact.layer_findings(repo)
    assert any(finding.rule == "layer-etc" for finding in findings)
    assert any(finding.rule == "image-collision" for finding in findings)

    write(
        layer,
        'name = "server-network"\ndescription = "fixture"\nfiles = ["/usr/share/shared"]\n',
    )
    second = repo / "units/hosts/server/state/sysext/layers/server-apps/manifest.toml"
    write(
        second,
        'name = "server-apps"\ndescription = "fixture"\nfiles = ["/usr/share/shared"]\n',
    )
    findings = impact.layer_findings(repo)
    assert any(finding.rule == "layer-collision" for finding in findings)
    # Directories may overlap; only file paths are disjoint.
    write(
        layer,
        'name = "server-network"\ndescription = "fixture"\nfiles = ["/usr/share/dir/"]\n',
    )
    write(
        second,
        'name = "server-apps"\ndescription = "fixture"\nfiles = ["/usr/share/dir/"]\n',
    )
    assert impact.layer_findings(repo) == []

    module = repo / "units/platform/state/modules/core-boot/module.toml"
    module.write_text(
        module.read_text().replace(
            'files = ["/usr/libexec/core/file", "/usr/libexec/core/"]',
            'files = ["/usr/libexec/core/file", "/usr/libexec/core/", '
            '"/usr/share/containers/systemd/bad.container", "/usr/bin/zellij", '
            '"/usr/libexec/homelab/check.py"]',
        ),
        encoding="utf-8",
    )
    findings = impact.wrong_plane_findings(repo)
    messages = "\n".join(finding.message for finding in findings)
    assert "quadlet" in messages
    assert "user-tool" in messages
    assert "check-code" in messages


def test_wrong_plane_payload_and_cross_domain_reads_fail(tmp_path: Path) -> None:
    repo = make_guard_repo(tmp_path)
    # A new user-domain script reading the server tree fails the cross-domain guard.
    write(
        repo / "units/dotfiles/engine/state/read_server.sh",
        "#!/bin/sh\ncat units/hosts/server/state/rootfs/etc/profile\n",
    )
    findings = impact.cross_domain_findings(repo)
    assert any(finding.rule == "cross-domain" for finding in findings)
    # And the plane guard also fails on a runtime config in bootc.
    write(
        repo / "units/hosts/server/state/rootfs/usr/share/homelab/agent/template",
        "runtime\n",
    )
    findings = impact.wrong_plane_findings(repo)
    assert any("runtime-config" in finding.message for finding in findings)
    # The full guard reports the fixture's unowned new path too (not git-tracked
    # files are ignored; commit it to prove the owned-path gate sees it).
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.email=a@b",
            "-c",
            "user.name=t",
            "commit",
            "-qm",
            "bad",
        ],
        check=True,
    )
    proc = run_cli(["change-impact", "--check"], cwd=repo)
    assert proc.returncode == 1
    assert "cross-domain" in proc.stderr
    assert "wrong-plane" in proc.stderr


def test_layer_manifest_invalid_name_and_etc_payload_fail(tmp_path: Path) -> None:
    repo = make_guard_repo(tmp_path)
    layer = repo / "units/hosts/laptop/state/sysext/layers/laptop-runtime/manifest.toml"
    layer.write_text('name = "other"\ndescription = "x"\nfiles = []\n', encoding="utf-8")
    with pytest.raises(impact.ChangeImpactError, match="names itself"):
        impact.load_layer_manifests(repo)


def test_each_host_has_declared_allowlist_and_layer_manifests() -> None:
    for host in HOSTS:
        allowlist = REPO / f"units/hosts/{host}/image/boot-allowlist.toml"
        assert allowlist.is_file(), host
        data = tomllib.loads(allowlist.read_text(encoding="utf-8"))
        assert data["host"] == host
        assert data["modules"]
        assert data["sources"]
        assert data["destinations"]
    manifests = sorted(REPO.glob("units/hosts/laptop/state/sysext/layers/*/manifest.toml"))
    assert [path.parent.name for path in manifests] == [
        "laptop-credential-apps",
        "laptop-desktop-runtime",
        "laptop-network",
        "laptop-session-apps",
    ]
    for manifest in manifests:
        data = tomllib.loads(manifest.read_text(encoding="utf-8"))
        assert data["name"] == manifest.parent.name


def test_wrong_plane_user_tool_package_binary_and_service_fail(tmp_path: Path) -> None:
    repo = make_guard_repo(tmp_path)
    # A runtime service is known from the Materia component catalog.
    write(
        repo / "units/materia/state/components/syncthing/MANIFEST.toml",
        '[[Services]]\nService = "syncthing.service"\n',
    )
    host_fragment = repo / "units/hosts/server/image/fragments/host.Containerfile"
    host_fragment.write_text(
        host_fragment.read_text(encoding="utf-8")
        + "RUN dnf5 -y install wl-clipboard\n"
        + "RUN install -m 0755 /tmp/zellij /usr/bin/zellij\n"
        + "RUN systemctl enable syncthing.service\n"
        + "RUN python3 -c 'import homelab.server.check'\n",
        encoding="utf-8",
    )
    messages = [finding.message for finding in impact.wrong_plane_findings(repo)]
    text = "\n".join(messages)
    assert "user-tool package wl-clipboard" in text
    assert "user-tool content /usr/bin/zellij" in text
    assert "non-boot-service unit syncthing.service" in text
    assert "check-code" in text


def test_etc_payload_row_and_malformed_payload_fail(tmp_path: Path) -> None:
    repo = make_guard_repo(tmp_path)
    payload = repo / "units/hosts/laptop/state/sysext/payload.tsv"
    write(
        payload,
        "units/hosts/laptop/state/sysext/usr/share/umbriel/config.toml\t/etc/umbriel/config.toml\n",
    )
    findings = impact.layer_findings(repo)
    assert any(finding.rule == "layer-etc" for finding in findings)

    payload.write_text("malformed-row\n", encoding="utf-8")
    findings = impact.layer_findings(repo)
    assert any(finding.rule == "layer-manifest" for finding in findings)


def test_stale_allowlist_references_fail(tmp_path: Path) -> None:
    repo = make_guard_repo(tmp_path)
    allowlist = repo / "units/hosts/server/image/boot-allowlist.toml"
    data = tomllib.loads(allowlist.read_text(encoding="utf-8"))
    data["destinations"].append("/usr/bin/removed")
    data["sources"].append("units/removed/**")
    data["packages"].append("removed-package")
    data["enabled_units"].append("removed.service")
    lines = [
        "schema = 1",
        'host = "server"',
        "modules = [" + ", ".join(f'"{item}"' for item in data["modules"]) + "]",
        "sources = [" + ", ".join(f'"{item}"' for item in data["sources"]) + "]",
        "destinations = [" + ", ".join(f'"{item}"' for item in data["destinations"]) + "]",
        "packages = [" + ", ".join(f'"{item}"' for item in data["packages"]) + "]",
        "enabled_units = [" + ", ".join(f'"{item}"' for item in data["enabled_units"]) + "]",
        "[[legacy]]",
        'path = "/usr/bin/not-present"',
        'kind = "user-tool"',
        'reason = "stale fixture"',
    ]
    allowlist.write_text("\n".join(lines) + "\n", encoding="utf-8")
    findings = impact.boot_scope_findings(repo, "server")
    messages = "\n".join(finding.message for finding in findings)
    assert "allowlist destination /usr/bin/removed" in messages
    assert "allowlist source units/removed/**" in messages
    assert "allowlist package removed-package" in messages
    assert "allowlist enabled unit removed.service" in messages
    wrong = impact.wrong_plane_findings(repo)
    assert any(finding.rule == "stale-allowlist" for finding in wrong)


def test_changed_diff_reports_affected_artifact_and_reboot(tmp_path: Path) -> None:
    repo = make_guard_repo(tmp_path)
    rootfs = repo / "units/hosts/server/state/rootfs/etc/profile"
    rootfs.write_text(rootfs.read_text(encoding="utf-8") + "export EXTRA=1\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.email=a@b",
            "-c",
            "user.name=t",
            "commit",
            "-qm",
            "change",
        ],
        check=True,
    )
    proc = run_cli(["change-impact", "--changed", "HEAD~1", "HEAD", "--json"], cwd=repo)
    assert proc.returncode == 0, proc.stderr
    report = json.loads(proc.stdout)
    assert [item["path"] for item in report["paths"]] == [
        "units/hosts/server/state/rootfs/etc/profile"
    ]
    assert report["reboot_impact"] == "soft"
    assert "server-image" in report["affected_artifacts"]
