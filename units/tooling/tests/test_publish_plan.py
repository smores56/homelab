"""publish-plan maps changed paths to the application image rows they build."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SRC = REPO / "units" / "tooling" / "src"


def run_cli(args: list[str], *, cwd: Path = REPO) -> subprocess.CompletedProcess[str]:
    import os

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


def test_all_rows_are_the_tree_application_images() -> None:
    dockerfiles = subprocess.run(
        [
            "git",
            "-C",
            str(REPO),
            "ls-files",
            "units/agents/agent-egress/image/Containerfile",
            "units/agents/agent-jmap/image/Containerfile",
            "units/agents/agent-runtime/image/Containerfile",
            "units/agents/assistant/image/Containerfile",
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    assert dockerfiles
    for dockerfile in dockerfiles:
        proc = run_cli(["publish-plan", "--path", dockerfile])
        assert proc.returncode == 0, proc.stderr
        assert dockerfile in proc.stdout
    proc = run_cli(["publish-plan", "--all"])
    assert proc.returncode == 0, proc.stderr
    rows = [line.split("\t", 1)[1] for line in proc.stdout.splitlines()]
    assert sorted(rows) == sorted(dockerfiles)
    assert len(rows) == 4


def test_plan_selects_rows_from_copy_sources() -> None:
    proc = run_cli(
        ["publish-plan", "--path", "units/agents/agent-egress/src/homelab/agent_egress/policy.py"]
    )
    assert proc.returncode == 0
    assert proc.stdout == "agent-egress\tunits/agents/agent-egress/image/Containerfile\n"

    proc = run_cli(
        ["publish-plan", "--path", "units/agents/agent-jmap/src/homelab/agent_jmap/server.py"]
    )
    assert proc.returncode == 0
    assert proc.stdout == "agent-jmap\tunits/agents/agent-jmap/image/Containerfile\n"

    proc = run_cli(
        ["publish-plan", "--path", "units/tooling/src/homelab/tooling/server_services.py"]
    )
    assert proc.returncode == 0
    assert "agent-runtime\tunits/agents/agent-runtime/image/Containerfile" in proc.stdout
    assert "assistant\tunits/agents/assistant/image/Containerfile" in proc.stdout

    proc = run_cli(
        [
            "publish-plan",
            "--path",
            "units/agents/data-plane/src/homelab/data_plane/collectors/raw/simplefin.py",
        ]
    )
    assert proc.returncode == 0
    assert "agent-runtime" in proc.stdout
    assert "assistant" in proc.stdout

    proc = run_cli(["publish-plan", "--path", "units/homelab/src/homelab/core/proxy_core.py"])
    assert proc.returncode == 0
    assert proc.stdout == "agent-egress\tunits/agents/agent-egress/image/Containerfile\n"


def test_derived_row_builds_after_base() -> None:
    derived = run_cli(
        [
            "publish-plan",
            "--path",
            "units/agents/agent-runtime/image/Containerfile",
            "--only",
            "derived",
        ]
    )
    assert derived.returncode == 0
    assert "assistant" in derived.stdout
    base = run_cli(
        ["publish-plan", "--path", "units/agents/assistant/image/Containerfile", "--only", "base"]
    )
    assert base.returncode == 0
    assert "assistant" not in base.stdout


def test_plan_builds_nothing_for_unrelated_paths() -> None:
    for path in (
        "docs/conventions.md",
        "docs/secrets.md",
        "units/agents/agent-egress/README.md",
    ):
        proc = run_cli(["publish-plan", "--path", path])
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout == "", (path, proc.stdout)


def test_dispatch_and_first_push_build_every_row() -> None:
    all_rows = run_cli(["publish-plan", "--all"])
    assert all_rows.returncode == 0
    want = len(all_rows.stdout.splitlines())
    assert want == 4
    head = subprocess.run(
        ["git", "-C", str(REPO), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    first = run_cli(["publish-plan", "--changed", "0" * 40, head])
    assert first.returncode == 0
    assert len(first.stdout.splitlines()) == want
    # A missing predecessor is treated the same as the all-zero one.
    missing = run_cli(["publish-plan", "--changed", "deadbeef", head])
    assert missing.returncode == 0
    assert len(missing.stdout.splitlines()) == want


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
            "units/agents/agent-egress/src/homelab/agent_egress/policy.py",
            "--matrix",
        ]
    )
    assert matrix.returncode == 0
    payload = __import__("json").loads(matrix.stdout)
    assert {
        "name": "agent-egress",
        "dockerfile": "units/agents/agent-egress/image/Containerfile",
    } in (payload["include"])
    inputs = run_cli(["publish-plan", "--inputs"])
    assert inputs.returncode == 0
    assert "agent-egress\t.dockerignore" in inputs.stdout
    assert "assistant\tunits/agents/agent-runtime/image/Containerfile" in inputs.stdout


def test_caller_matrix_comes_from_plan_outputs() -> None:
    matrix = (REPO / ".github/workflows/publish-images.yml").read_text()
    assert "matrix: ${{ fromJSON(needs.plan.outputs.base_matrix) }}" in matrix
    assert "          - name:" not in matrix


def test_two_halves_write_separate_matrix_outputs() -> None:
    proc = run_cli(
        ["publish-plan", "--all", "--only", "base", "--prefix", "base", "--github-output"]
    )
    assert proc.returncode == 0
    assert "base_matrix={" in proc.stdout
    assert "base_count=" in proc.stdout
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
    assert "derived_count=1" in derived.stdout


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
    assert "usage: homelab-tooling publish-plan" in help_proc.stderr

    subprocess.run(["git", "init", "-q", "-b", "main", str(tmp_path)], check=True)
    missing = run_cli(["publish-plan", "--all"], cwd=tmp_path)
    assert missing.returncode == 2
    assert "the row 'agent-egress' builds from" in missing.stderr


def _glob_regex(pattern: str) -> re.Pattern[str]:
    parts = ["^"]
    for char in pattern:
        if char == "*":
            parts.append(".*")
        elif char == "?":
            parts.append(".")
        else:
            parts.append(re.escape(char))
    parts.append("$")
    return re.compile("".join(parts))


def test_trigger_filter_and_plan_name_the_same_paths() -> None:
    matrix = (REPO / ".github/workflows/publish-images.yml").read_text()
    filters: list[str] = []
    in_paths = False
    for line in matrix.splitlines():
        if line == "    paths:":
            in_paths = True
            continue
        if in_paths:
            if line.startswith("  workflow_dispatch:"):
                break
            match = re.match(r'\s+- "(.*)"$', line)
            if match:
                filters.append(match.group(1))
    assert filters

    proc = run_cli(["publish-plan", "--inputs"])
    assert proc.returncode == 0
    patterns = sorted({line.split("\t", 1)[1] for line in proc.stdout.splitlines() if "\t" in line})
    filter_res = [(_glob_regex(f), f) for f in filters]
    pattern_res = [_glob_regex(p) for p in patterns]
    tracked = subprocess.run(
        ["git", "-C", str(REPO), "ls-files"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    mismatches = []
    for path in tracked:
        if not path:
            continue
        claimed = any(not f.startswith("!") and rx.match(path) for rx, f in filter_res)
        mapped = any(rx.match(path) for rx in pattern_res)
        if claimed != mapped:
            mismatches.append((path, "trigger only" if claimed else "plan only"))
    assert mismatches == []
