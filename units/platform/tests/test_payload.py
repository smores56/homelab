"""Behavior of the payload table reader (state/shell/payload.bash)."""

from __future__ import annotations

from pathlib import Path

PAYLOAD = "units/platform/state/shell/payload.bash"


def combined(proc):
    return proc.stdout + proc.stderr


def test_payload_helpers_skip_comments_blanks_and_crlf(tmp_path: Path, run_sourced):
    table = tmp_path / "payload.tsv"
    table.write_text("# a header\n\nsrv/a\t/usr/libexec/a\r\nsrv/b\t/usr/share/homelab/b\n")

    rows = run_sourced(PAYLOAD, 'payload_rows "$1"', str(table))
    assert rows.returncode == 0, combined(rows)
    assert rows.stdout == "srv/a\t/usr/libexec/a\nsrv/b\t/usr/share/homelab/b\n"

    sources = run_sourced(PAYLOAD, 'payload_sources "$1"', str(table))
    assert sources.returncode == 0, combined(sources)
    assert sources.stdout == "srv/a\nsrv/b\n"

    destinations = run_sourced(PAYLOAD, 'payload_destinations "$1"', str(table))
    assert destinations.returncode == 0, combined(destinations)
    assert destinations.stdout == "/usr/libexec/a\n/usr/share/homelab/b\n"


def test_payload_rows_rejects_a_row_that_begins_with_a_tab(tmp_path: Path, run_sourced):
    table = tmp_path / "payload.tsv"
    table.write_text("\t/usr/libexec/a\n")
    proc = run_sourced(PAYLOAD, 'payload_rows "$1"', str(table))
    assert proc.returncode != 0
    assert f"{table}:1: row begins with a tab, expected 2" in combined(proc)


def test_payload_rows_rejects_wrong_arity(tmp_path: Path, run_sourced):
    table = tmp_path / "payload.tsv"
    table.write_text("srv/a\n")
    one_field = run_sourced(PAYLOAD, 'payload_rows "$1"', str(table))
    assert one_field.returncode != 0
    assert f"{table}:1: 1 fields, expected 2" in combined(one_field)

    table.write_text("srv/a\t/usr/libexec/a\textra\n")
    three_fields = run_sourced(PAYLOAD, 'payload_rows "$1"', str(table))
    assert three_fields.returncode != 0
    assert f"{table}:1: 3 fields, expected 2" in combined(three_fields)


def test_payload_rows_rejects_an_empty_source_or_destination(tmp_path: Path, run_sourced):
    table = tmp_path / "payload.tsv"
    # An empty source is a tab-led row, which the shared parser refuses.
    table.write_text("\t/usr/libexec/a\n")
    empty_source = run_sourced(PAYLOAD, 'payload_rows "$1"', str(table))
    assert empty_source.returncode != 0
    assert "row begins with a tab" in combined(empty_source)

    # An empty destination is a complete two-field row the payload layer refuses.
    table.write_text("srv/a\t\n")
    empty_dest = run_sourced(PAYLOAD, 'payload_rows "$1"', str(table))
    assert empty_dest.returncode != 0
    assert f"{table}: row without a destination" in combined(empty_dest)


def test_payload_rows_and_destinations_resolve_a_trailing_slash(tmp_path: Path, run_sourced):
    table = tmp_path / "payload.tsv"
    table.write_text(
        "units/hosts/server/state/rootfs/usr/libexec/tool\t/usr/libexec/\nkeep/path\t/usr/share/keep/name\n"
    )
    rows = run_sourced(PAYLOAD, 'payload_rows "$1"', str(table))
    assert rows.returncode == 0, combined(rows)
    assert rows.stdout == (
        "units/hosts/server/state/rootfs/usr/libexec/tool\t/usr/libexec/tool\nkeep/path\t/usr/share/keep/name\n"
    )

    destinations = run_sourced(PAYLOAD, 'payload_destinations "$1"', str(table))
    assert destinations.returncode == 0, combined(destinations)
    assert destinations.stdout == "/usr/libexec/tool\n/usr/share/keep/name\n"


def test_payload_validate_unique_names_both_lines_of_a_duplicate(tmp_path: Path, run_sourced):
    table = tmp_path / "payload.tsv"
    # Line 4 resolves to the same destination as line 2: different source,
    # trailing slash, one installed path.
    table.write_text("# header\nsrv/tool\t/usr/libexec/tool\n\nother/tool\t/usr/libexec/\n")
    failed = run_sourced(PAYLOAD, 'payload_validate "$1" --unique', str(table))
    assert failed.returncode != 0
    assert f"{table}:4: duplicate destination /usr/libexec/tool, first at line 2" in combined(
        failed
    )

    # The duplicate check is opt-in: a caller that allows it still validates.
    ok = run_sourced(PAYLOAD, 'payload_validate "$1"', str(table))
    assert ok.returncode == 0, combined(ok)


def test_payload_ships_matches_destination_exactly_not_as_substring(tmp_path: Path, run_sourced):
    table = tmp_path / "payload.tsv"
    table.write_text("srv/foo\t/usr/bin/foo\nsrv/bar\t/usr/bin/\n")
    for dest in ("/usr/bin/foo", "/usr/bin/bar"):
        proc = run_sourced(PAYLOAD, 'payload_ships "$1" "$2"', str(table), dest)
        assert proc.returncode == 0, combined(proc)
    for dest in ("/usr/bin/fo", "/usr/bin/foobar"):
        proc = run_sourced(PAYLOAD, 'payload_ships "$1" "$2"', str(table), dest)
        assert proc.returncode != 0


def test_payload_has_row_matches_both_columns_of_a_resolved_row(tmp_path: Path, run_sourced):
    table = tmp_path / "payload.tsv"
    table.write_text("srv/foo\t/usr/bin/foo\nsrv/foo\t/usr/bin/bar\nsrv/other\t/usr/bin/\n")

    def has_row(source: str, dest: str) -> bool:
        proc = run_sourced(PAYLOAD, 'payload_has_row "$1" "$2" "$3"', str(table), source, dest)
        return proc.returncode == 0

    assert has_row("srv/foo", "/usr/bin/foo")
    assert has_row("srv/other", "/usr/bin/other")
    # The destination is shipped, but by another source.
    assert not has_row("srv/other", "/usr/bin/foo")
    # The source is shipped, but not to this destination.
    assert not has_row("srv/foo", "/usr/bin/baz")


def test_payload_rows_refuses_an_unreadable_file(tmp_path: Path, run_sourced):
    missing = tmp_path / "missing.tsv"
    proc = run_sourced(PAYLOAD, 'payload_rows "$1"', str(missing))
    assert proc.returncode != 0
    assert f"{missing}: cannot read" in combined(proc)
