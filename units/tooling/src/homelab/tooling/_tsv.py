"""The Python reader for the repository's tab-delimited tables."""

from __future__ import annotations

from pathlib import Path


def tsv_rows(path: Path, min_fields: int = 1, max_fields: int = 0) -> tuple[list[str], str | None]:
    """Validate row arity and return the rows plus an optional parse error.

    The semantics match ``units/platform/state/shell/tsv.bash``: comments and
    blank lines are skipped, a leading tab is refused, trailing CR is stripped,
    and a trailing empty field counts as a field.
    """
    file = str(path)
    if max_fields != 0 and min_fields > max_fields:
        return [], f"tsv_rows: {file}: min {min_fields} exceeds max {max_fields}"
    if max_fields == 0:
        expected = f"at least {min_fields}"
    elif min_fields == max_fields:
        expected = str(min_fields)
    else:
        expected = f"{min_fields}..{max_fields}"

    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return [], f"{file}: cannot read"

    rows: list[str] = []
    raw_lines = text.split("\n")
    if raw_lines and raw_lines[-1] == "":
        raw_lines.pop()
    for lineno, raw in enumerate(raw_lines, 1):
        line = raw[:-1] if raw.endswith("\r") else raw
        if line.startswith("\t"):
            return rows, f"{file}:{lineno}: row begins with a tab, expected {expected}"
        if line.strip() == "":
            continue
        if line.lstrip().startswith("#"):
            continue
        fields = line.count("\t") + 1
        if fields < min_fields or (max_fields != 0 and fields > max_fields):
            return rows, f"{file}:{lineno}: {fields} fields, expected {expected}"
        rows.append(line)
    return rows, None
