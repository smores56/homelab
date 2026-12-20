"""Boot-output index, manifest shadow and generated documentation checks."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

from homelab.secrets import load_index, state_dir


def run(args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True)


def test_the_state_directory_carries_the_index_and_ciphertext(repo_root: Path) -> None:
    state = state_dir(repo_root)
    index = load_index(repo_root)
    assert isinstance(index.get("outputs"), list) and index["outputs"]
    for output in index["outputs"]:
        bundle = state / output["bundle"]
        assert bundle.is_file(), bundle.relative_to(repo_root).as_posix()
        assert bundle.stat().st_size > 0, bundle.relative_to(repo_root).as_posix()
    for operator in index.get("operator", []):
        assert (state / operator).is_file()


def test_the_shadow_check_renders_the_committed_manifest(repo_root: Path) -> None:
    result = run(
        [sys.executable, "-m", "homelab.tooling.cli", "secrets-check", "--shadow"],
        cwd=repo_root,
    )
    assert result.returncode == 0, result.stderr
    assert "output(s) render the committed manifest" in result.stdout


def test_the_document_table_is_checked_against_the_index(repo_root: Path) -> None:
    result = run(
        [
            sys.executable,
            "-m",
            "homelab.tooling.cli",
            "secrets-index",
            "table",
            "--check",
        ],
        cwd=repo_root,
    )
    assert result.returncode == 0, result.stderr
    assert "output(s) render" in result.stdout


def test_the_rendered_table_names_the_unit_state_path(repo_root: Path) -> None:
    result = run(
        [sys.executable, "-m", "homelab.tooling.cli", "secrets-index", "table"],
        cwd=repo_root,
    )
    assert result.returncode == 0, result.stderr
    rows = [line for line in result.stdout.splitlines() if line.startswith("| `")]
    assert rows
    assert all("`units/secrets/state/" in row for row in rows)
    assert "`units/secrets/state/boot.json`" in result.stdout


def test_no_secret_row_is_hand_kept_outside_the_generated_table(repo_root: Path) -> None:
    document = (repo_root / "docs/secrets.md").read_text(encoding="utf-8")
    lines = document.splitlines()
    start = lines.index(
        "<!-- BEGIN GENERATED: secrets table (homelab-tooling secrets-index table) -->"
    )
    end = lines.index("<!-- END GENERATED: secrets table -->")
    outside = [
        line
        for line in [*lines[:start], *lines[end + 1 :]]
        if re.match(r"^\| `[a-z0-9-]+\.yaml`", line)
    ]
    assert outside == []
    assert document.count("BEGIN GENERATED: secrets table") == 1
