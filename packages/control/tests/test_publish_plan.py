"""publish-plan maps changed paths to the remaining built application image rows."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SRC = REPO / "packages" / "control" / "src"
FFSCLIENT = "ffsclient\timages/ffsclient/Containerfile\n"
GITHUB_CAPTURE = "github-capture\timages/github-capture/Containerfile\n"
RECOVERY = "recovery\timages/recovery/Containerfile\n"
ALL_ROWS = FFSCLIENT + GITHUB_CAPTURE + RECOVERY


def run_cli(args: list[str], *, cwd: Path = REPO) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(SRC)
    return subprocess.run(
        [sys.executable, "-m", "homelab.control.cli", *args],
        cwd=cwd,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )


def test_all_rows_are_the_remaining_built_application_images() -> None:
    for dockerfile in (
        "images/agent-egress/image/Containerfile",
        "images/agent-jmap/image/Containerfile",
        "images/agent-runtime/image/Containerfile",
        "images/assistant/image/Containerfile",
        "images/browser/image/Containerfile",
    ):
        assert not (REPO / dockerfile).exists(), dockerfile
    proc = run_cli(["publish-plan", "--path", "images/recovery/Containerfile"])
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == RECOVERY
    all_rows = run_cli(["publish-plan", "--all"])
    assert all_rows.returncode == 0, all_rows.stderr
    assert all_rows.stdout == ALL_ROWS


def test_plan_selects_rows_from_copy_sources() -> None:
    proc = run_cli(["publish-plan", "--path", "images/recovery/src/homelab/recovery/server.py"])
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == RECOVERY

    proc = run_cli(["publish-plan", "--path", "images/recovery/entrypoint.py"])
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == RECOVERY

    for path in (
        "packages/control/src/homelab/control/operate/server_services.py",
        "images/data-plane/src/homelab/data_plane/collectors/raw/simplefin.py",
        "packages/proxy/src/homelab/proxy/__init__.py",
    ):
        proc = run_cli(["publish-plan", "--path", path])
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout == "", (path, proc.stdout)


def test_derived_row_selection_is_empty() -> None:
    derived = run_cli(
        ["publish-plan", "--path", "images/recovery/Containerfile", "--only", "derived"]
    )
    assert derived.returncode == 0
    assert derived.stdout == ""
    base = run_cli(["publish-plan", "--path", "images/recovery/Containerfile", "--only", "base"])
    assert base.returncode == 0
    assert base.stdout == RECOVERY


def test_plan_builds_nothing_for_unrelated_paths() -> None:
    for path in (
        "docs/conventions.md",
        "docs/secrets.md",
        "images/recovery/README.md",
    ):
        proc = run_cli(["publish-plan", "--path", path])
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout == "", (path, proc.stdout)


def test_dispatch_and_first_push_build_every_row() -> None:
    head = subprocess.run(
        ["git", "-C", str(REPO), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    first = run_cli(["publish-plan", "--changed", "0" * 40, head])
    assert first.returncode == 0
    assert first.stdout == ALL_ROWS
    missing = run_cli(["publish-plan", "--changed", "deadbeef", head])
    assert missing.returncode == 0
    assert missing.stdout == ALL_ROWS


def test_unchanged_range_and_machine_readable_formats() -> None:
    head = subprocess.run(
        ["git", "-C", str(REPO), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    unchanged = run_cli(["publish-plan", "--changed", head, head])
    assert unchanged.returncode == 0
    assert unchanged.stdout == ""
    empty = run_cli(["publish-plan", "--path", "docs/conventions.md", "--github-output"])
    assert empty.returncode == 0
    assert empty.stdout == 'matrix={"include":[]}\ncount=0\n'
    matrix = run_cli(
        [
            "publish-plan",
            "--path",
            "images/recovery/src/homelab/recovery/server.py",
            "--matrix",
        ]
    )
    assert matrix.returncode == 0
    payload = __import__("json").loads(matrix.stdout)
    assert {
        "name": "recovery",
        "dockerfile": "images/recovery/Containerfile",
    } in payload["include"]
    inputs = run_cli(["publish-plan", "--inputs"])
    assert inputs.returncode == 0
    assert "recovery\t.dockerignore" in inputs.stdout
    assert "recovery\timages/recovery/src/**" in inputs.stdout


def test_two_halves_write_separate_matrix_outputs() -> None:
    proc = run_cli(
        ["publish-plan", "--all", "--only", "base", "--prefix", "base", "--github-output"]
    )
    assert proc.returncode == 0
    assert "base_matrix={" in proc.stdout
    assert "base_count=3" in proc.stdout
    assert "derived_" not in proc.stdout
    derived = run_cli(
        [
            "publish-plan",
            "--all",
            "--only",
            "derived",
            "--prefix",
            "derived",
            "--github-output",
        ]
    )
    assert derived.returncode == 0
    assert "derived_matrix=" in derived.stdout
    assert "derived_count=0" in derived.stdout


def test_plan_refuses_bad_arguments_and_missing_rows(tmp_path: Path) -> None:
    for args, fragment in (
        (["publish-plan"], "no mode"),
        (["publish-plan", "--changed", "a"], "--changed needs"),
        (["publish-plan", "--path"], "--path needs"),
        (["publish-plan", "--only", "other", "--all"], "--only takes"),
        (["publish-plan", "--prefix"], "--prefix needs"),
        (["publish-plan", "--wat"], "unknown argument"),
    ):
        proc = run_cli(args)
        assert proc.returncode == 2, args
        assert fragment in proc.stderr, (args, proc.stderr)
    help_proc = run_cli(["publish-plan", "--help"])
    assert help_proc.returncode == 0
    assert "usage: homelab-control publish-plan" in help_proc.stderr

    subprocess.run(["git", "init", "-q", "-b", "main", str(tmp_path)], check=True)
    missing = run_cli(["publish-plan", "--all"], cwd=tmp_path)
    assert missing.returncode == 2
    assert "the row 'ffsclient' builds from" in missing.stderr
