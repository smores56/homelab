"""Static catalog, change-impact report and structural plane guards."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from homelab.control.inventory import change_impact as impact

REPO = Path(__file__).resolve().parents[3]
SRC = REPO / "packages" / "control" / "src"


def run_cli(
    args: list[str],
    *,
    cwd: Path = REPO,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    full_env = os.environ.copy()
    full_env["PYTHONPATH"] = str(SRC)
    full_env.pop("GITHUB_OUTPUT", None)
    full_env.pop("GITHUB_STEP_SUMMARY", None)
    if env:
        full_env.update(env)
    return subprocess.run(
        [sys.executable, "-m", "homelab.control.cli", "change-impact", *args],
        cwd=cwd,
        env=full_env,
        text=True,
        capture_output=True,
        check=False,
    )


def repo_copy(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    shutil.copytree(
        REPO,
        repo,
        symlinks=True,
        ignore=shutil.ignore_patterns(
            ".git",
            ".venv",
            ".worktrees",
            "__pycache__",
            "*.pyc",
            ".pytest_cache",
            ".ruff_cache",
            ".mypy_cache",
        ),
    )
    return repo


def test_catalog_maps_static_tree_without_hand_lists() -> None:
    catalog = impact.build_catalog(REPO)
    assert catalog.tracked
    cases = {
        "hosts/server/image/Containerfile": (
            ("bootc",),
            ("server-image",),
            "soft",
        ),
        "hosts/laptop/image/Containerfile": (
            ("bootc",),
            ("laptop-image",),
            "full",
        ),
        "hosts/edge/boot/systemd/firewall-tailscale.service": (
            ("bootc",),
            ("edge-image",),
            "soft",
        ),
        "hosts/shared/pins.env": (
            ("bootc",),
            ("server-image", "edge-image", "laptop-image"),
            "full",
        ),
        "hosts/laptop/layers/laptop-session-apps/manifest.toml": (
            ("sysext",),
            ("laptop-laptop-session-apps.sysext",),
            "none",
        ),
        "hosts/laptop/layers/laptop-desktop-runtime/usr/lib/udev/rules.d/90-hide-loop-volumes.rules": (
            ("sysext",),
            ("laptop-laptop-desktop-runtime.sysext",),
            "none",
        ),
        "hosts/shared/sysext/layer.py": (
            ("sysext",),
            (
                "laptop-laptop-credential-apps.sysext",
                "laptop-laptop-desktop-runtime.sysext",
                "laptop-laptop-session-apps.sysext",
            ),
            "none",
        ),
        "images/recovery/Containerfile": (
            ("app-image",),
            ("recovery-image",),
            "none",
        ),
        "components/agent/component.toml": (
            ("materia",),
            ("materia:agent",),
            "none",
        ),
        "dotfiles/profiles/personal/mise.personal.toml": (
            ("mise",),
            ("dotfiles:personal",),
            "none",
        ),
        "dotfiles/targets/desktop-linux/mise.desktop-linux.toml": (
            ("mise",),
            ("dotfiles:desktop-linux",),
            "none",
        ),
        "dotfiles/profiles/work/mise.work.toml": (
            ("mise",),
            ("dotfiles:work",),
            "none",
        ),
        "dotfiles/engine/state/scripts/bootstrap.sh": (
            ("mise",),
            ("dotfiles:engine",),
            "none",
        ),
        "tofu/state/main.tf": (("tofu",), ("tofu",), "none"),
        ".github/workflows/check.yml": (("ci",), ("ci",), "none"),
        "docs/conventions.md": (("ci",), ("ci",), "none"),
    }
    for path, (planes, artifacts, reboot) in cases.items():
        result = catalog.impact(path)
        assert result.planes == planes, (path, result)
        assert result.artifacts == artifacts, (path, result)
        assert result.reboot == reboot, (path, result)
    for path in (
        "hosts/laptop/runbook.md",
        "packages/control/src/homelab/control/operate/storage.py",
        "packages/control/src/homelab/control/render/backups.py",
    ):
        assert catalog.impact(path).planes == ("ci",), path


def test_cli_reports_artifacts_reboot_and_json() -> None:
    proc = run_cli(["--path", ".github/workflows/publish.yml", "--json"])
    assert proc.returncode == 0, proc.stderr
    report = json.loads(proc.stdout)
    assert report["reboot_impact"] == "full"
    assert "server-image" in report["affected_artifacts"]
    assert "laptop-image" in report["affected_artifacts"]
    assert "laptop-laptop-session-apps.sysext" in report["affected_artifacts"]
    assert "bootc" in report["planes"]
    assert "sysext" in report["planes"]

    table = run_cli(
        [
            "--path",
            "hosts/server/image/Containerfile",
            "--path",
            "images/recovery/Containerfile",
        ]
    )
    assert table.returncode == 0, table.stderr
    lines = table.stdout.splitlines()
    assert "hosts/server/image/Containerfile\tbootc\tserver-image\tsoft" in lines
    assert "images/recovery/Containerfile\tapp-image\trecovery-image\tnone" in lines


def test_check_passes_on_repository_and_reports_guards() -> None:
    proc = run_cli(["--check"])
    assert proc.returncode == 0, proc.stderr
    assert "0 unowned, 0 guard finding(s)" in proc.stdout
    assert "reboot impact: none" in proc.stdout
    json_proc = run_cli(["--check", "--json"])
    assert json_proc.returncode == 0, json_proc.stderr
    document = json.loads(json_proc.stdout)
    assert document["guards"] == []
    assert document["reboot_impact"] == "none"


def test_deleted_retired_layout_paths_are_classified() -> None:
    catalog = impact.build_catalog(REPO)
    for path in ("hosts.toml", "units/hosts/server/unit.toml"):
        result = catalog.impact(path)
        assert not result.unowned, result
        assert result.planes == ("ci",), result


def test_unowned_path_fails() -> None:
    proc = run_cli(["--path", "scratch/unknown.txt"])
    assert proc.returncode == 1
    assert "unowned" in proc.stdout
    assert "scratch/unknown.txt\tunowned\t-\tnone" in proc.stdout
    checked = run_cli(["--path", "scratch/unknown.txt", "--check"])
    assert checked.returncode == 1
    assert "unowned" in checked.stderr


def test_changed_diff_and_github_outputs(tmp_path: Path) -> None:
    repo = repo_copy(tmp_path)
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
    target = repo / "hosts/server/image/Containerfile"
    target.write_text(target.read_text(encoding="utf-8") + "\n# change\n", encoding="utf-8")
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
    output = tmp_path / "github-output"
    summary = tmp_path / "summary"
    proc = run_cli(
        ["--changed", "HEAD~1", "HEAD", "--github-output"],
        cwd=repo,
        env={"GITHUB_OUTPUT": str(output), "GITHUB_STEP_SUMMARY": str(summary)},
    )
    assert proc.returncode == 0, proc.stderr
    fields = dict(line.split("=", 1) for line in output.read_text().splitlines())
    assert fields["reboot-impact"] == "soft"
    assert "server-image" in fields["affected-artifacts"]
    assert fields["planes"] == "bootc"
    assert "reboot impact" in summary.read_text()


def test_domain_and_plane_guards_fail_on_mutated_fixture(tmp_path: Path) -> None:
    repo = repo_copy(tmp_path)
    containerfile = repo / "hosts/server/image/Containerfile"
    containerfile.write_text(
        containerfile.read_text(encoding="utf-8").replace(
            "COPY hosts/server/boot/rootfs/ /\n",
            "COPY hosts/server/boot/rootfs/ /\nCOPY packages/control/ /opt/tooling/\n",
            1,
        ),
        encoding="utf-8",
    )
    findings = impact.wrong_plane_findings(repo)
    assert any(
        finding.rule == "wrong-plane" and "packages/control/" in finding.message
        for finding in findings
    )
    user = repo / "dotfiles/engine/state/read_server.sh"
    user.write_text("#!/bin/sh\ncat hosts/server/boot/rootfs/etc/profile\n", encoding="utf-8")
    findings = impact.cross_domain_findings(repo)
    assert any(
        finding.rule == "cross-domain" and finding.path.endswith("read_server.sh")
        for finding in findings
    )


def test_layer_guards_refuse_etc_collisions_and_removed_hosts(tmp_path: Path) -> None:
    repo = repo_copy(tmp_path)
    layers = repo / "hosts/laptop/layers"
    payload = layers / "laptop-session-apps/payload.tsv"
    source = "hosts/laptop/layers/laptop-session-apps/manifest.toml"
    payload.write_text(
        payload.read_text(encoding="utf-8") + f"{source}\t/etc/example\n",
        encoding="utf-8",
    )
    findings = impact.layer_findings(repo)
    assert any(
        finding.rule == "wrong-plane" and "rejects /etc destination" in finding.message
        for finding in findings
    )

    payload.write_text(f"{source}\t/usr/bin/shared\n", encoding="utf-8")
    desktop = layers / "laptop-desktop-runtime/payload.tsv"
    desktop.write_text(
        desktop.read_text(encoding="utf-8")
        + "hosts/laptop/layers/laptop-desktop-runtime/manifest.toml\t/usr/bin/shared\n",
        encoding="utf-8",
    )
    assert any(finding.rule == "layer-collision" for finding in impact.layer_findings(repo))

    (repo / "hosts/server/layers").mkdir(parents=True)
    (repo / "hosts/laptop/layers/laptop-network").mkdir()
    findings = impact.layer_findings(repo)
    messages = "\n".join(finding.message for finding in findings)
    assert "server must not carry sysext support" in messages
    assert "laptop-network layer must be absent" in messages


def test_layer_manifests_load_names_and_sources() -> None:
    manifests = impact.load_layer_manifests(REPO)
    assert sorted(manifest.name for manifest in manifests) == [
        "laptop-credential-apps",
        "laptop-desktop-runtime",
        "laptop-session-apps",
    ]
    assert all(manifest.host == "laptop" for manifest in manifests)
    assert all(manifest.sources for manifest in manifests)
