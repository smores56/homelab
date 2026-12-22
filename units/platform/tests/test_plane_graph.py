"""The plane graph proves boot units only reference things that exist.

These are the mutations the checker must refuse: a failure hook with no shipped
target, a helper the image does not install, a timer the image never enables,
and a secret path no documented producer creates.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

GREENBOOT_UNITS = "units/hosts/server/state/rootfs/usr/share/homelab/greenboot-units.txt"
DEPLOY_UNITS = "units/hosts/server/state/rootfs/usr/share/homelab/deploy-units.txt"
VERDICT_DATA_UNITS = {
    "sops-decrypt.service",
    "crypttab-fix.service",
    "data-init.service",
    "zpool.service",
    "zfs-ready@state.service",
    "user-password.service",
}
UNIT_ROW = re.compile(
    r"[A-Za-z0-9@._-]+\.(?:service|timer|socket|target|path|mount|automount|slice)"
)


def combined(proc: subprocess.CompletedProcess[str]) -> str:
    return proc.stdout + proc.stderr


def run_checker(repo_root: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "homelab.tooling.cli",
            "check-plane-graph",
            "--repo",
            str(repo_root),
        ],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )


# fixture makes a private tree holding exactly the files the checker reads.
def fixture_tree(repo_root: Path, tmp_path: Path) -> Path:
    tree = tmp_path / "repo"
    for directory in (
        "units/hosts/server/image/fragments",
        "units/hosts/server/state/rootfs/usr/share/homelab",
        "units/hosts/edge/image/fragments",
        "units/hosts/edge/state",
    ):
        (tree / directory).mkdir(parents=True)
    shutil.copytree(
        repo_root / "units/platform/state/systemd", tree / "units/platform/state/systemd"
    )
    shutil.copytree(
        repo_root / "units/platform/state/hosts.d", tree / "units/platform/state/hosts.d"
    )
    shutil.copytree(
        repo_root / "units/platform/state/modules", tree / "units/platform/state/modules"
    )
    for host in ("server", "edge"):
        shutil.copy2(
            repo_root / f"units/hosts/{host}/image/modules.txt",
            tree / f"units/hosts/{host}/image/modules.txt",
        )
        for fragment in (repo_root / f"units/hosts/{host}/image/fragments").glob("*"):
            shutil.copy2(fragment, tree / f"units/hosts/{host}/image/fragments" / fragment.name)
    renderer_target = tree / "units/platform/src/homelab/platform"
    renderer_target.mkdir(parents=True)
    shutil.copy2(
        repo_root / "units/platform/src/homelab/platform/render_units.py",
        renderer_target / "render_units.py",
    )
    shutil.copy2(
        repo_root / "units/hosts/server/state/rootfs/usr/share/homelab/secrets.manifest",
        tree / "units/hosts/server/state/rootfs/usr/share/homelab/secrets.manifest",
    )
    shutil.copy2(
        repo_root / "units/hosts/edge/state/unit-paths.tsv",
        tree / "units/hosts/edge/state/unit-paths.tsv",
    )
    shutil.copy2(repo_root / "units/hosts/edge/runbook.md", tree / "units/hosts/edge/runbook.md")
    return tree


def test_plane_graph_passes_on_tree_as_committed(repo_root: Path):
    proc = run_checker(repo_root)
    assert proc.returncode == 0, combined(proc)
    assert "FAIL" not in combined(proc)
    assert "checks, 0 problems" in combined(proc)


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
    for containerfile in [
        *sorted((tree / "units/hosts/edge/image/fragments").glob("*.Containerfile")),
        *sorted((tree / "units/platform/state/modules").glob("*/fragments/*.Containerfile")),
    ]:
        containerfile.write_text(
            containerfile.read_text().replace("/usr/libexec/boot-counter", "/usr/libexec/nothing")
        )
    proc = run_checker(tree)
    assert proc.returncode != 0
    assert "installs no such helper" in combined(proc)


def test_timer_image_never_enables_fails(repo_root: Path, tmp_path: Path):
    tree = fixture_tree(repo_root, tmp_path)
    containerfile = tree / "units/hosts/edge/image/fragments/host.Containerfile"
    containerfile.write_text(
        containerfile.read_text().replace("image-update.timer", "nothing.timer")
    )
    proc = run_checker(tree)
    assert proc.returncode != 0
    assert "never enables it" in combined(proc)


def test_staged_secret_runbook_no_longer_names_fails(repo_root: Path, tmp_path: Path):
    tree = fixture_tree(repo_root, tmp_path)
    runbook = tree / "units/hosts/edge/runbook.md"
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
    manifest = tree / "units/hosts/server/state/rootfs/usr/share/homelab/secrets.manifest"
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


def parse_unit_list(path: Path, label: str) -> tuple[list[str], list[str]]:
    if not path.is_file():
        return [], [f"{label} is missing"]
    units: list[str] = []
    problems: list[str] = []
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line == "" or line.startswith("#"):
            continue
        if UNIT_ROW.fullmatch(line) is None:
            problems.append(f"{label}:{lineno}: malformed unit row {line!r}")
            continue
        if line in units:
            problems.append(f"{label}:{lineno}: duplicate unit {line}")
            continue
        units.append(line)
    return units, problems


def required_list_problems(repo_root: Path) -> list[str]:
    greenboot, greenboot_problems = parse_unit_list(repo_root / GREENBOOT_UNITS, GREENBOOT_UNITS)
    deploy, deploy_problems = parse_unit_list(repo_root / DEPLOY_UNITS, DEPLOY_UNITS)
    problems = [*greenboot_problems, *deploy_problems]
    if problems:
        return problems
    missing = sorted(set(greenboot) - set(deploy))
    if missing:
        problems.append(f"greenboot required units absent from deploy wait list: {missing}")
    difference = set(deploy) - set(greenboot)
    if difference != VERDICT_DATA_UNITS:
        problems.append(
            "deploy wait list minus required units must be exactly the data units; "
            f"got {sorted(difference)}, want {sorted(VERDICT_DATA_UNITS)}"
        )
    return problems


def required_fixture(repo_root: Path, tmp_path: Path) -> Path:
    tree = tmp_path / "repo"
    for relative in (GREENBOOT_UNITS, DEPLOY_UNITS):
        destination = tree / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(repo_root / relative, destination)
    return tree


def test_required_unit_lists_are_consistent_on_tree_as_committed(repo_root: Path):
    assert required_list_problems(repo_root) == []


def test_required_unit_list_fixture_passes(repo_root: Path, tmp_path: Path):
    assert required_list_problems(required_fixture(repo_root, tmp_path)) == []


def test_greenboot_unit_missing_from_deploy_list_fails(repo_root: Path, tmp_path: Path):
    tree = required_fixture(repo_root, tmp_path)
    with (tree / GREENBOOT_UNITS).open("a", encoding="utf-8") as handle:
        handle.write("extra-health.service\n")
    problems = required_list_problems(tree)
    assert any("absent from deploy wait list" in problem for problem in problems)


def test_duplicate_required_unit_row_fails(repo_root: Path, tmp_path: Path):
    tree = required_fixture(repo_root, tmp_path)
    with (tree / GREENBOOT_UNITS).open("a", encoding="utf-8") as handle:
        handle.write("firewalld.service\n")
    problems = required_list_problems(tree)
    assert any("duplicate unit firewalld.service" in problem for problem in problems)


def test_malformed_required_unit_row_fails(repo_root: Path, tmp_path: Path):
    tree = required_fixture(repo_root, tmp_path)
    with (tree / DEPLOY_UNITS).open("a", encoding="utf-8") as handle:
        handle.write("   \nfirewalld.service extra\n")
    problems = required_list_problems(tree)
    assert any("malformed unit row" in problem for problem in problems)


def test_deploy_list_difference_from_data_units_fails(repo_root: Path, tmp_path: Path):
    tree = required_fixture(repo_root, tmp_path)
    deploy = tree / DEPLOY_UNITS
    deploy.write_text(
        "\n".join(
            line
            for line in deploy.read_text(encoding="utf-8").splitlines()
            if line != "user-password.service"
        )
        + "\n",
        encoding="utf-8",
    )
    problems = required_list_problems(tree)
    assert any("must be exactly the data units" in problem for problem in problems)
