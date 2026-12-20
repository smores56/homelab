"""The raw collectors' command contract: API collectors and nothing else."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def run_raw(*args: str) -> subprocess.CompletedProcess[str]:
    environment = dict(os.environ)
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        [sys.executable, "-m", "homelab.data_plane.collectors.raw", *args],
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )


def test_the_subcommands_are_the_api_collectors() -> None:
    # argparse prints the choices in the usage line, so this is the whole
    # surface a unit can name: anything else here is a deleted collector back.
    completed = run_raw("--help")
    assert completed.returncode == 0
    usage = next(line for line in completed.stdout.splitlines() if "{thundermail," in line)
    choices = usage.split("{", 1)[1].split("}", 1)[0]
    assert choices == "thundermail,finance,browsing-sync"


def test_the_deleted_local_tree_and_maildir_subcommands_are_gone() -> None:
    for name in ("mail", "notes", "tasks", "photos", "music", "browsing"):
        completed = run_raw(name, "--entities", "/nowhere")
        assert completed.returncode == 2, name
        assert f"invalid choice: '{name}'" in completed.stderr, (name, completed.stderr)


def test_the_collector_takes_no_replica_root(tmp_path: Path) -> None:
    # The store that root named -- objects, a version, a snapshot, a cursor and a
    # garbage-collection marker per source -- is deleted with the collectors that
    # committed into it. A `--root` argparse still accepted is the first half of
    # it coming back.
    completed = run_raw(
        "thundermail",
        "--url",
        "https://example.invalid/dav/",
        "--user",
        "u",
        "--key-file",
        "/nowhere",
        "--feed",
        "/nowhere",
        "--root",
        str(tmp_path / "replica"),
    )
    assert completed.returncode == 2
    assert "unrecognized arguments: --root" in completed.stderr


def test_the_package_carries_no_replica_store() -> None:
    package = Path(__file__).resolve().parents[1] / "src/homelab/data_plane"
    forbidden = ("ReplicaState", "commit_pass", "state.sqlite", ".gc-pending")
    hits = [
        str(path)
        for path in package.rglob("*.py")
        if any(token in path.read_text(encoding="utf-8") for token in forbidden)
    ]
    assert hits == []
