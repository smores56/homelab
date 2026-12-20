"""Behavior tests for the source-watch server command."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from homelab.tooling import source_watch

TESTS = Path(__file__).resolve().parent
REPO = TESTS.parents[2]


def cli_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    child = os.environ.copy()
    source = str(REPO / "units" / "tooling" / "src")
    existing = child.get("PYTHONPATH", "")
    child["PYTHONPATH"] = os.pathsep.join(part for part in (source, existing) if part)
    if extra:
        child.update(extra)
    return child


def run_cli(
    command: str,
    *args: str,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    argument_env = cli_env(env)
    return subprocess.run(
        [sys.executable, "-m", "homelab.tooling.cli", command, *args],
        cwd=REPO,
        env=argument_env,
        capture_output=True,
        text=True,
        check=False,
    )


def write_roots(
    path: Path, roots: list[dict[str, object]], exclude: list[str] | None = None
) -> None:
    document: dict[str, object] = {"roots": roots}
    if exclude is not None:
        document["exclude"] = exclude
    path.write_text(json.dumps(document), encoding="utf-8")


def record_count(feed: Path) -> int:
    try:
        return sum(1 for line in feed.read_text(encoding="utf-8").splitlines() if line.strip())
    except FileNotFoundError:
        return 0


def read_records(feed: Path) -> list[dict[str, Any]]:
    try:
        return [
            json.loads(line)
            for line in feed.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
    except FileNotFoundError:
        return []


def wait_until(predicate: Callable[[], bool], timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return predicate()


def start_watcher(
    tmp_path: Path,
    roots: Path,
    feed: Path,
    *extra: str,
) -> subprocess.Popen[bytes]:
    before = record_count(feed)
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "homelab.tooling.cli",
            "source-watch",
            "--roots",
            str(roots),
            "--feed",
            str(feed),
            *extra,
        ],
        cwd=REPO,
        env=cli_env(),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    if not wait_until(lambda: record_count(feed) > before):
        stop_watcher(process)
        raise AssertionError("watcher did not become ready")
    return process


def stop_watcher(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is not None:
        return
    try:
        process.send_signal(signal.SIGTERM)
        process.wait(timeout=3)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=3)


def test_kind_of_collapses_inotify_masks() -> None:
    assert source_watch.kind_of(source_watch.IN_CREATE) == "create"
    assert source_watch.kind_of(source_watch.IN_MOVED_TO) == "create"
    assert source_watch.kind_of(source_watch.IN_DELETE) == "delete"
    assert source_watch.kind_of(source_watch.IN_MOVED_FROM) == "delete"
    assert source_watch.kind_of(source_watch.IN_DELETE_SELF) == "delete"
    assert source_watch.kind_of(source_watch.IN_MODIFY) == "update"
    assert source_watch.kind_of(source_watch.IN_ATTRIB) == "update"


def test_load_roots_parses_defaults_and_per_root_exclusions(tmp_path: Path) -> None:
    path = tmp_path / "roots.json"
    write_roots(
        path,
        [
            {"source": "notes", "path": "/srv/notes/"},
            {"source": "vault", "path": "/srv/vault", "exclude": ["*.tmp"]},
        ],
        exclude=[".git"],
    )
    parsed = source_watch.load_roots(str(path))
    assert parsed == [
        ("notes", "/srv/notes", (".git",)),
        ("vault", "/srv/vault", ("*.tmp",)),
    ]
    write_roots(path, [{"source": "files", "path": "/"}])
    assert source_watch.load_roots(str(path)) == [
        ("files", "/", tuple(source_watch.DEFAULT_EXCLUDE))
    ]


@pytest.mark.parametrize(
    ("document", "message"),
    [
        ({"roots": []}, "names no roots"),
        ({"roots": [{"source": "a", "path": "relative"}]}, "has no absolute path"),
        ({"roots": [{"source": "", "path": "/x"}]}, "has no source"),
        (
            {
                "roots": [
                    {"source": "a", "path": "/x"},
                    {"source": "a", "path": "/y"},
                ]
            },
            "is named twice",
        ),
        (
            {
                "roots": [
                    {"source": "a", "path": "/x"},
                    {"source": "b", "path": "/x"},
                ]
            },
            "is named twice",
        ),
        ({"roots": [{"source": "a", "path": "/x"}], "exclude": "bad"}, "exclude must be"),
        ({"roots": [{"source": "a", "path": "/x", "exclude": [1]}]}, "exclude must be"),
        ({"roots": ["not-an-object"]}, "is not an object"),
    ],
)
def test_load_roots_rejects_invalid_config(
    tmp_path: Path, document: dict[str, object], message: str
) -> None:
    path = tmp_path / "roots.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(source_watch.ConfigError, match=message):
        source_watch.load_roots(str(path))


def test_load_roots_rejects_missing_or_non_json_file(tmp_path: Path) -> None:
    with pytest.raises(source_watch.ConfigError, match="is missing"):
        source_watch.load_roots(str(tmp_path / "missing.json"))
    bad = tmp_path / "bad.json"
    bad.write_text("not-json", encoding="utf-8")
    with pytest.raises(source_watch.ConfigError, match="is not JSON"):
        source_watch.load_roots(str(bad))


def test_feed_resumes_seq_from_last_parseable_record_and_trims_atomically(tmp_path: Path) -> None:
    feed_path = tmp_path / "feed.jsonl"
    feed_path.write_text(
        json.dumps({"seq": 4, "source": "a", "path": "/a", "kind": "create", "at": "x"})
        + "\n"
        + '{"seq": 5, "truncated',
        encoding="utf-8",
    )
    feed = source_watch.Feed(str(feed_path), keep=2, trim_at=3)
    assert feed.seq == 4
    feed.append("a", "/a/b", "update")
    feed.append("a", "/a/c", "create")
    feed.append("a", "/a/d", "delete")
    lines = feed_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    records = [json.loads(line) for line in lines]
    assert [record["seq"] for record in records] == [6, 7]
    assert all(record["kind"] in {"update", "create", "delete"} for record in records)
    assert not (tmp_path / "feed.jsonl.tmp").exists()


def test_each_start_writes_one_rescan_record_per_live_source(tmp_path: Path) -> None:
    todos = tmp_path / "todos"
    notes = tmp_path / "notes"
    todos.mkdir()
    notes.mkdir()
    roots = tmp_path / "roots.json"
    write_roots(
        roots,
        [{"source": "todos", "path": str(todos)}, {"source": "notes", "path": str(notes)}],
    )
    feed = tmp_path / "feed" / "changes.jsonl"
    process = start_watcher(tmp_path, roots, feed)
    try:
        assert wait_until(
            lambda: sum(1 for record in read_records(feed) if record["kind"] == "rescan") == 2
        )
        records = read_records(feed)
        rescans = [record for record in records if record["kind"] == "rescan"]
        assert {record["source"] for record in rescans} == {"todos", "notes"}
    finally:
        stop_watcher(process)


def test_create_update_and_delete_are_recorded_with_source_and_path(tmp_path: Path) -> None:
    todos = tmp_path / "todos"
    todos.mkdir()
    roots = tmp_path / "roots.json"
    write_roots(roots, [{"source": "todos", "path": str(todos)}])
    feed = tmp_path / "feed" / "changes.jsonl"
    process = start_watcher(tmp_path, roots, feed)
    try:
        target = todos / "a.md"
        target.write_text("- milk\n", encoding="utf-8")
        wait_until(lambda: any(record["kind"] == "create" for record in read_records(feed)))
        time.sleep(0.2)
        target.write_text("- milk\n- eggs\n", encoding="utf-8")
        wait_until(lambda: any(record["kind"] == "update" for record in read_records(feed)))
        time.sleep(0.2)
        target.unlink()
        wait_until(lambda: any(record["kind"] == "delete" for record in read_records(feed)))
        records = read_records(feed)
        for kind in ("create", "update", "delete"):
            matches = [
                record
                for record in records
                if record["kind"] == kind
                and record["source"] == "todos"
                and record["path"] == str(target)
            ]
            assert matches, (kind, records)
    finally:
        stop_watcher(process)


def test_new_directory_is_walked_and_announced_with_rescan(tmp_path: Path) -> None:
    todos = tmp_path / "todos"
    todos.mkdir()
    roots = tmp_path / "roots.json"
    write_roots(roots, [{"source": "todos", "path": str(todos)}])
    feed = tmp_path / "feed" / "changes.jsonl"
    process = start_watcher(tmp_path, roots, feed)
    try:
        later = todos / "later"
        later.mkdir()
        time.sleep(0.3)
        (later / "inside.md").write_text("x\n", encoding="utf-8")
        assert wait_until(
            lambda: any(record["path"] == str(later / "inside.md") for record in read_records(feed))
        )
        records = read_records(feed)
        kinds = [record["kind"] for record in records if record["path"] == str(later)]
        assert "rescan" in kinds, records
        assert any(
            record["path"] == str(later / "inside.md") and record["kind"] == "create"
            for record in records
        )
    finally:
        stop_watcher(process)


def test_removed_directory_is_one_delete_never_an_update(tmp_path: Path) -> None:
    notes = tmp_path / "notes"
    gone = notes / "gone"
    gone.mkdir(parents=True)
    (gone / "a.md").write_text("x\n", encoding="utf-8")
    roots = tmp_path / "roots.json"
    write_roots(roots, [{"source": "notes", "path": str(notes)}])
    feed = tmp_path / "feed" / "changes.jsonl"
    process = start_watcher(tmp_path, roots, feed)
    try:
        time.sleep(0.3)
        import shutil

        shutil.rmtree(gone)
        assert wait_until(
            lambda: any(
                record["path"] == str(gone) and record["kind"] == "delete"
                for record in read_records(feed)
            )
        )
        time.sleep(0.3)
        kinds = [record["kind"] for record in read_records(feed) if record["path"] == str(gone)]
        assert kinds.count("delete") == 1, kinds
        assert "update" not in kinds, kinds
    finally:
        stop_watcher(process)


def test_seq_continues_across_restart_and_announces_a_second_rescan(tmp_path: Path) -> None:
    todos = tmp_path / "todos"
    todos.mkdir()
    roots = tmp_path / "roots.json"
    write_roots(roots, [{"source": "todos", "path": str(todos)}])
    feed = tmp_path / "feed" / "changes.jsonl"
    first = start_watcher(tmp_path, roots, feed)
    try:
        (todos / "a.md").write_text("a\n", encoding="utf-8")
        assert wait_until(
            lambda: any(record["path"] == str(todos / "a.md") for record in read_records(feed))
        )
    finally:
        stop_watcher(first)
    second = start_watcher(tmp_path, roots, feed)
    try:
        (todos / "b.md").write_text("b\n", encoding="utf-8")
        assert wait_until(
            lambda: any(record["path"] == str(todos / "b.md") for record in read_records(feed))
        )
        records = read_records(feed)
        seqs = [int(record["seq"]) for record in records]
        assert seqs == sorted(seqs)
        assert len(set(seqs)) == len(seqs)
        rescans = [record for record in records if record["kind"] == "rescan"]
        assert len(rescans) == 2, rescans
    finally:
        stop_watcher(second)


def test_syncthing_git_and_office_noise_is_neither_watched_nor_recorded(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    (vault / "sub" / ".stversions").mkdir(parents=True)
    (vault / "tmp").mkdir(parents=True)
    (vault / "later" / ".git" / "objects").mkdir(parents=True)
    (vault / ".zfs" / "snapshot" / "hdd").mkdir(parents=True)
    roots = tmp_path / "roots.json"
    write_roots(roots, [{"source": "vault", "path": str(vault)}])
    feed = tmp_path / "feed" / "changes.jsonl"
    process = start_watcher(tmp_path, roots, feed)
    try:
        for path in (
            vault / "sub" / ".stversions" / "old.md",
            vault / "tmp" / "scratch.md",
            vault / ".syncthing.keep.tmp",
            vault / "later" / ".git" / "objects" / "obj",
            vault / ".zfs" / "snapshot" / "hdd" / "old.md",
            vault / "~$lock.docx",
            vault / "later" / "kept.md",
        ):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("x\n", encoding="utf-8")
        assert wait_until(
            lambda: any(
                record["path"] == str(vault / "later" / "kept.md") for record in read_records(feed)
            )
        )
        time.sleep(0.3)
        paths = [os.path.relpath(record["path"], vault) for record in read_records(feed)]
        assert "later/kept.md" in paths, paths
        for noise in (
            "sub/.stversions/old.md",
            "tmp/scratch.md",
            ".syncthing.keep.tmp",
            "later/.git/objects/obj",
            "~$lock.docx",
            ".zfs/snapshot/hdd/old.md",
        ):
            assert noise not in paths, (noise, paths)
    finally:
        stop_watcher(process)


def test_feed_is_a_bounded_ring_buffer(tmp_path: Path) -> None:
    todos = tmp_path / "todos"
    todos.mkdir()
    roots = tmp_path / "roots.json"
    write_roots(roots, [{"source": "todos", "path": str(todos)}])
    feed = tmp_path / "feed" / "changes.jsonl"
    process = start_watcher(tmp_path, roots, feed, "--keep", "4", "--trim-at", "5")
    try:
        for index in range(12):
            (todos / f"f{index}.md").write_text("x\n", encoding="utf-8")
            time.sleep(0.06)
        assert wait_until(
            lambda: any(record["path"] == str(todos / "f11.md") for record in read_records(feed)),
            timeout=5.0,
        )
        assert record_count(feed) <= 5
    finally:
        stop_watcher(process)


def test_missing_root_is_skipped_but_all_missing_roots_fail(tmp_path: Path) -> None:
    existing = tmp_path / "existing"
    existing.mkdir()
    roots = tmp_path / "roots.json"
    write_roots(
        roots,
        [
            {"source": "missing", "path": str(tmp_path / "absent")},
            {"source": "existing", "path": str(existing)},
        ],
    )
    feed = tmp_path / "feed" / "changes.jsonl"
    process = start_watcher(tmp_path, roots, feed)
    try:
        assert wait_until(lambda: len(read_records(feed)) >= 1)
        assert {record["source"] for record in read_records(feed)} == {"existing"}
    finally:
        stop_watcher(process)

    all_missing = tmp_path / "all-missing.json"
    write_roots(all_missing, [{"source": "gone", "path": str(tmp_path / "nope")}])
    result = run_cli(
        "source-watch",
        "--roots",
        str(all_missing),
        "--feed",
        str(tmp_path / "feed2" / "changes.jsonl"),
    )
    assert result.returncode == 1
    assert "no configured root exists" in result.stderr


def test_cli_rejects_invalid_roots_and_trim_bounds(tmp_path: Path) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text("{}", encoding="utf-8")
    result = run_cli(
        "source-watch",
        "--roots",
        str(bad),
        "--feed",
        str(tmp_path / "feed" / "changes.jsonl"),
    )
    assert result.returncode == 1
    assert "source-watch: " in result.stderr and "names no roots" in result.stderr

    roots = tmp_path / "roots.json"
    existing = tmp_path / "root"
    existing.mkdir()
    write_roots(roots, [{"source": "a", "path": str(existing)}])
    result = run_cli(
        "source-watch",
        "--roots",
        str(roots),
        "--feed",
        str(tmp_path / "feed" / "changes.jsonl"),
        "--keep",
        "5",
        "--trim-at",
        "5",
    )
    assert result.returncode == 2
    assert "trim-at must be greater than --keep" in result.stderr
