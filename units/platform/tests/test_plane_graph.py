"""The plane graph proves boot units only reference things that exist.

These are the mutations the checker must refuse: a failure hook with no shipped
target, a helper the image does not install, a timer the image never enables,
and a secret path no documented producer creates.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

CHECKER = Path("infra/scripts/check/plane-graph.sh")


def combined(proc: subprocess.CompletedProcess[str]) -> str:
    return proc.stdout + proc.stderr


def run_checker(repo_root: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(repo_root / CHECKER)],
        capture_output=True,
        text=True,
        check=False,
    )


# fixture makes a private tree holding exactly the files the checker reads.
def fixture_tree(repo_root: Path, tmp_path: Path) -> Path:
    tree = tmp_path / "repo"
    (tree / "infra/scripts/check").mkdir(parents=True)
    (tree / "hosts/server/rootfs/usr/share/homelab").mkdir(parents=True)
    (tree / "hosts/edge").mkdir(parents=True)
    shutil.copytree(
        repo_root / "units/platform/state/systemd", tree / "units/platform/state/systemd"
    )
    shutil.copytree(
        repo_root / "units/platform/state/hosts.d", tree / "units/platform/state/hosts.d"
    )
    renderer_target = tree / "units/platform/src/homelab/platform"
    renderer_target.mkdir(parents=True)
    shutil.copy2(
        repo_root / "units/platform/src/homelab/platform/render_units.py",
        renderer_target / "render_units.py",
    )
    shutil.copy2(repo_root / CHECKER, tree / CHECKER)
    shutil.copy2(repo_root / "infra/scripts/check/lib.sh", tree / "infra/scripts/check/lib.sh")
    shutil.copy2(repo_root / "hosts/server/Containerfile", tree / "hosts/server/Containerfile")
    shutil.copy2(repo_root / "hosts/edge/Containerfile", tree / "hosts/edge/Containerfile")
    shutil.copy2(
        repo_root / "hosts/server/rootfs/usr/share/homelab/secrets.manifest",
        tree / "hosts/server/rootfs/usr/share/homelab/secrets.manifest",
    )
    shutil.copy2(repo_root / "hosts/edge/unit-paths.tsv", tree / "hosts/edge/unit-paths.tsv")
    shutil.copy2(repo_root / "hosts/edge/runbook.md", tree / "hosts/edge/runbook.md")
    return tree


def test_plane_graph_passes_on_tree_as_committed(repo_root: Path):
    proc = run_checker(repo_root)
    assert proc.returncode == 0, combined(proc)
    assert "FAIL" not in combined(proc)
    assert "checks, 0 problems" in combined(proc)

    mode = subprocess.run(
        ["git", "-C", str(repo_root), "ls-files", "-s", str(CHECKER)],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert "100755" in mode


def test_fixture_passes(repo_root: Path, tmp_path: Path):
    baseline = fixture_tree(repo_root, tmp_path / "baseline")
    proc = run_checker(baseline)
    assert proc.returncode == 0, combined(proc)
    assert "checks, 0 problems" in combined(proc)


def test_failure_hook_without_shipped_target_fails(repo_root: Path, tmp_path: Path):
    tree = fixture_tree(repo_root, tmp_path)
    (tree / "units/platform/state/systemd/units/deploy-page@.service.in").unlink()
    proc = run_checker(tree)
    assert proc.returncode != 0
    assert "does not ship" in combined(proc)


def test_helper_image_does_not_install_fails(repo_root: Path, tmp_path: Path):
    tree = fixture_tree(repo_root, tmp_path)
    containerfile = tree / "hosts/edge/Containerfile"
    containerfile.write_text(
        containerfile.read_text().replace("/usr/libexec/boot-counter", "/usr/libexec/nothing")
    )
    proc = run_checker(tree)
    assert proc.returncode != 0
    assert "installs no such helper" in combined(proc)


def test_timer_image_never_enables_fails(repo_root: Path, tmp_path: Path):
    tree = fixture_tree(repo_root, tmp_path)
    containerfile = tree / "hosts/edge/Containerfile"
    containerfile.write_text(
        containerfile.read_text().replace("image-update.timer", "nothing.timer")
    )
    proc = run_checker(tree)
    assert proc.returncode != 0
    assert "never enables it" in combined(proc)


def test_staged_secret_runbook_no_longer_names_fails(repo_root: Path, tmp_path: Path):
    tree = fixture_tree(repo_root, tmp_path)
    runbook = tree / "hosts/edge/runbook.md"
    runbook.write_text(
        "\n".join(
            line for line in runbook.read_text().splitlines() if "notifications.yaml" not in line
        )
        + "\n"
    )
    proc = run_checker(tree)
    assert proc.returncode != 0
    assert "has a producer" in combined(proc)


def test_decrypted_secret_with_no_manifest_entry_fails(repo_root: Path, tmp_path: Path):
    tree = fixture_tree(repo_root, tmp_path)
    manifest = tree / "hosts/server/rootfs/usr/share/homelab/secrets.manifest"
    manifest.write_text(
        "\n".join(
            line
            for line in manifest.read_text().splitlines()
            if not line.startswith("notifications.yaml")
        )
        + "\n"
    )
    proc = run_checker(tree)
    assert proc.returncode != 0
    assert "has a producer" in combined(proc)
