"""The notify declaration checker catches orphaned declarations and host typos."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

CHECKER = Path("infra/scripts/check/notify.sh")
DECLARATION = Path("units/platform/state/notify/checks.tsv")
DATA_HEALTH = Path("hosts/server/scripts/data-health.sh")
EDGE_ENV = Path("units/platform/state/hosts.d/edge.env")
VERIFY_FLEET = Path(".github/workflows/verify-fleet.yml")
MANIFEST = Path("hosts/server/rootfs/usr/share/homelab/secrets.manifest")


def combined(proc: subprocess.CompletedProcess[str]) -> str:
    return proc.stdout + proc.stderr


def run_checker(repo_root: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(repo_root / CHECKER)],
        capture_output=True,
        text=True,
        check=False,
    )


def fixture_tree(repo_root: Path, tmp_path: Path) -> Path:
    tree = tmp_path / "repo"
    for directory in (
        "units/platform/state/notify",
        "units/platform/state/hosts.d",
        "units/platform/state/shell",
        "infra/scripts/lib",
        "infra/scripts/check",
        "hosts/server/scripts",
        "hosts/server/rootfs/usr/share/homelab",
        "hosts/edge",
        "units/secrets/state",
        "docs",
        ".github/workflows",
    ):
        (tree / directory).mkdir(parents=True)
    shutil.copy2(repo_root / DECLARATION, tree / DECLARATION)
    shutil.copy2(
        repo_root / "units/platform/state/shell/tsv.bash",
        tree / "units/platform/state/shell/tsv.bash",
    )
    for env_file in (repo_root / "units/platform/state/hosts.d").glob("*.env"):
        shutil.copy2(env_file, tree / "units/platform/state/hosts.d" / env_file.name)
    shutil.copy2(repo_root / "infra/scripts/lib/notify.sh", tree / "infra/scripts/lib/notify.sh")
    shutil.copy2(repo_root / CHECKER, tree / CHECKER)
    shutil.copy2(repo_root / "infra/scripts/check/lib.sh", tree / "infra/scripts/check/lib.sh")
    shutil.copy2(repo_root / DATA_HEALTH, tree / DATA_HEALTH)
    shutil.copy2(repo_root / MANIFEST, tree / MANIFEST)
    shutil.copy2(repo_root / VERIFY_FLEET, tree / VERIFY_FLEET)
    shutil.copy2(
        repo_root / "units/secrets/state/index.json",
        tree / "units/secrets/state/index.json",
    )
    shutil.copy2(repo_root / "docs/secrets.md", tree / "docs/secrets.md")
    return tree


def mutation_fails(tree: Path, fragment: str) -> None:
    proc = run_checker(tree)
    assert proc.returncode != 0, combined(proc)
    assert fragment in combined(proc)


def test_tree_as_committed_passes(repo_root: Path):
    proc = run_checker(repo_root)
    assert proc.returncode == 0, combined(proc)
    assert "0 problems" in combined(proc)


def test_fixture_passes_and_reads_only_these_files(repo_root: Path, tmp_path: Path):
    tree = fixture_tree(repo_root, tmp_path)
    proc = run_checker(tree)
    assert proc.returncode == 0, combined(proc)
    assert "0 problems" in combined(proc)


def test_worktree_inside_checkout_is_not_part_of_tree(repo_root: Path, tmp_path: Path):
    tree = fixture_tree(repo_root, tmp_path)
    ghost = tree / ".worktrees/ghost"
    ghost.mkdir(parents=True)
    (ghost / "deploy-ping-url.md").write_text("restic-ping-url\n")
    (ghost / "other.sh").write_text("notify_ping ghost-check success\n")
    proc = run_checker(tree)
    assert proc.returncode == 0, combined(proc)
    assert "0 problems" in combined(proc)


def test_call_site_naming_undeclared_check_fails(repo_root: Path, tmp_path: Path):
    tree = fixture_tree(repo_root, tmp_path)
    data_health = tree / DATA_HEALTH
    data_health.write_text(
        data_health.read_text().replace(
            "notify_ping smortress-data success", "notify_ping ghost-check success"
        )
    )
    mutation_fails(tree, "every pinger names a declared check")


def test_host_told_to_page_undeclared_check_fails(repo_root: Path, tmp_path: Path):
    tree = fixture_tree(repo_root, tmp_path)
    edge_env = tree / EDGE_ENV
    edge_env.write_text(
        "\n".join(
            "PLANE_PING_KEY=ghost-check" if line.startswith("PLANE_PING_KEY=") else line
            for line in edge_env.read_text().splitlines()
        )
        + "\n"
    )
    mutation_fails(tree, "every host pages a declared check")


def test_declaration_whose_pinger_never_names_it_fails(repo_root: Path, tmp_path: Path):
    tree = fixture_tree(repo_root, tmp_path)
    declaration = tree / DECLARATION
    declaration.write_text(
        declaration.read_text()
        + "smortress-ghost\t1h\t45m\tpushover:high,email\thosts/server/scripts/data-health.sh\n"
    )
    mutation_fails(tree, "every declared check has a pinger")


def test_declaration_whose_pinger_is_gone_fails(repo_root: Path, tmp_path: Path):
    tree = fixture_tree(repo_root, tmp_path)
    (tree / DATA_HEALTH).unlink()
    mutation_fails(tree, "every declared check has a pinger")


def test_pinger_mentioning_check_only_in_comment_fails(repo_root: Path, tmp_path: Path):
    tree = fixture_tree(repo_root, tmp_path)
    data_health = tree / DATA_HEALTH
    data_health.write_text(
        "\n".join(
            line.replace("notify_ping smortress-data", "# notify_ping smortress-data", 1)
            if line.strip().startswith("notify_ping smortress-data")
            else line
            for line in data_health.read_text().splitlines()
        )
        + "\n"
    )
    mutation_fails(tree, "never calls notify_ping")


def test_check_that_lost_second_transport_fails(repo_root: Path, tmp_path: Path):
    tree = fixture_tree(repo_root, tmp_path)
    declaration = tree / DECLARATION
    declaration.write_text(declaration.read_text().replace("pushover:high,email", "pushover:high"))
    mutation_fails(tree, "every check has a second transport")


def test_unknown_integration_fails(repo_root: Path, tmp_path: Path):
    tree = fixture_tree(repo_root, tmp_path)
    declaration = tree / DECLARATION
    declaration.write_text(
        declaration.read_text().replace("pushover:high,email", "pushover:loud,email")
    )
    mutation_fails(tree, "the declaration parses")


def test_period_that_is_not_a_duration_fails(repo_root: Path, tmp_path: Path):
    tree = fixture_tree(repo_root, tmp_path)
    declaration = tree / DECLARATION
    lines = []
    for line in declaration.read_text().splitlines():
        fields = line.split("\t")
        if fields and fields[0] == "smortress-deploy":
            fields[1] = "every-five-minutes"
            line = "\t".join(fields)
        lines.append(line)
    declaration.write_text("\n".join(lines) + "\n")
    mutation_fails(tree, "the declaration parses")


def test_one_check_declared_twice_fails(repo_root: Path, tmp_path: Path):
    tree = fixture_tree(repo_root, tmp_path)
    declaration = tree / DECLARATION
    duplicate = next(
        line for line in declaration.read_text().splitlines() if line.startswith("smoresnet-fleet")
    )
    declaration.write_text(declaration.read_text() + duplicate + "\n")
    mutation_fails(tree, "the declaration parses")


def test_retired_identifier_cannot_come_back(repo_root: Path, tmp_path: Path):
    tree = fixture_tree(repo_root, tmp_path)
    workflow = tree / VERIFY_FLEET
    workflow.write_text(workflow.read_text() + "# FLEET_PING_URL\n")
    mutation_fails(tree, "no retired identifier survives")


def test_document_manifest_does_not_stage_fails(repo_root: Path, tmp_path: Path):
    tree = fixture_tree(repo_root, tmp_path)
    manifest = tree / MANIFEST
    manifest.write_text(
        "\n".join(
            line for line in manifest.read_text().splitlines() if "notifications.yaml" not in line
        )
        + "\n"
    )
    mutation_fails(tree, "the document is declared")


def test_checker_exits_nonzero_when_declaration_missing(repo_root: Path, tmp_path: Path):
    tree = fixture_tree(repo_root, tmp_path)
    (tree / DECLARATION).unlink()
    mutation_fails(tree, "the declaration exists")
