"""Behavior of the shared tab-delimited table reader (state/shell/tsv.bash)."""

from __future__ import annotations

from pathlib import Path

TSV = "units/platform/state/shell/tsv.bash"


def combined(proc):
    return proc.stdout + proc.stderr


def test_tsv_rows_prints_rows_and_skips_comments_and_blanks(tmp_path: Path, run_sourced):
    table = tmp_path / "table.tsv"
    table.write_text("# a header\n\none\ttwo\nthree\tfour\n")
    proc = run_sourced(TSV, 'tsv_rows "$1" 2 2', str(table))
    assert proc.returncode == 0, combined(proc)
    assert proc.stdout == "one\ttwo\nthree\tfour\n"


def test_tsv_rows_rejects_rows_that_begin_with_a_tab(tmp_path: Path, run_sourced):
    table = tmp_path / "table.tsv"
    table.write_text("\tvalue\n")
    proc = run_sourced(TSV, 'tsv_rows "$1" 2 2', str(table))
    assert proc.returncode != 0
    assert f"{table}:1: row begins with a tab, expected 2" in combined(proc)

    table.write_text("\t\t\n")
    proc = run_sourced(TSV, 'tsv_rows "$1" 2 2', str(table))
    assert proc.returncode != 0
    assert f"{table}:1: row begins with a tab" in combined(proc)

    table.write_text("\t# a comment\n")
    proc = run_sourced(TSV, 'tsv_rows "$1" 2 2', str(table))
    assert proc.returncode != 0
    assert f"{table}:1: row begins with a tab" in combined(proc)


def test_tsv_rows_rejects_a_short_row_naming_file_line_and_count(tmp_path: Path, run_sourced):
    table = tmp_path / "table.tsv"
    table.write_text("one\ttwo\n\nthree\n")
    proc = run_sourced(TSV, 'tsv_rows "$1" 2 2', str(table))
    assert proc.returncode != 0
    assert f"{table}:3: 1 fields, expected 2" in combined(proc)


def test_tsv_rows_rejects_a_long_row_only_when_arity_is_exact(tmp_path: Path, run_sourced):
    table = tmp_path / "table.tsv"
    table.write_text("one\ttwo\tthree\n")
    failed = run_sourced(TSV, 'tsv_rows "$1" 2 2', str(table))
    assert failed.returncode != 0
    assert f"{table}:1: 3 fields, expected 2" in combined(failed)

    ok = run_sourced(TSV, 'tsv_rows "$1" 2 3', str(table))
    assert ok.returncode == 0, combined(ok)


def test_tsv_rows_counts_a_trailing_empty_field(tmp_path: Path, run_sourced):
    table = tmp_path / "table.tsv"
    table.write_text("one\t\n")
    proc = run_sourced(TSV, 'tsv_rows "$1" 2 2', str(table))
    assert proc.returncode == 0, combined(proc)
    assert proc.stdout == "one\t\n"


def test_tsv_rows_with_only_min_accepts_that_many_or_more(tmp_path: Path, run_sourced):
    table = tmp_path / "table.tsv"
    table.write_text("one\ttwo\tthree\n")
    proc = run_sourced(TSV, 'tsv_rows "$1" 2', str(table))
    assert proc.returncode == 0, combined(proc)
    assert proc.stdout == "one\ttwo\tthree\n"


def test_tsv_rows_without_bounds_accepts_any_non_empty_row(tmp_path: Path, run_sourced):
    table = tmp_path / "table.tsv"
    table.write_text("one\none\ttwo\n")
    proc = run_sourced(TSV, 'tsv_rows "$1"', str(table))
    assert proc.returncode == 0, combined(proc)
    assert proc.stdout == "one\none\ttwo\n"


def test_tsv_rows_refuses_an_unreadable_file(tmp_path: Path, run_sourced):
    missing = tmp_path / "missing.tsv"
    proc = run_sourced(TSV, 'tsv_rows "$1" 2 2', str(missing))
    assert proc.returncode != 0
    assert f"{missing}: cannot read" in combined(proc)


def test_tsv_column_prints_one_column_and_skips_comments_and_blanks(tmp_path: Path, run_sourced):
    table = tmp_path / "table.tsv"
    table.write_text("# header\none\ttwo\n\nthree\tfour\n")
    proc = run_sourced(TSV, 'tsv_column "$1" 2', str(table))
    assert proc.returncode == 0, combined(proc)
    assert proc.stdout == "two\nfour\n"


def test_tsv_column_fails_on_a_row_without_the_column(tmp_path: Path, run_sourced):
    table = tmp_path / "table.tsv"
    table.write_text("one\ttwo\nthree\n")
    proc = run_sourced(TSV, 'tsv_column "$1" 2', str(table))
    assert proc.returncode != 0
    assert f"{table}:2: 1 fields, expected at least 2" in combined(proc)


def test_tsv_column_refuses_a_column_that_is_not_a_positive_integer(tmp_path: Path, run_sourced):
    table = tmp_path / "table.tsv"
    table.write_text("one\ttwo\n")
    proc = run_sourced(TSV, 'tsv_column "$1" 0', str(table))
    assert proc.returncode != 0
    assert "column 0 is not a positive integer" in combined(proc)
