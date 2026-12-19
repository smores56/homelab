#!/usr/bin/env python3
"""Render the boot manifest and bundle list from units/secrets/state/index.json.

The seed runs this on the image copy and replaces /etc/homelab/secrets.manifest
from it, so the index is the only host-owned declaration. It is a separate
program because the boot path must not parse JSON in shell.

`table` renders the host-secret table docs/secrets.md carries, so the document
restates no row the index already holds; `--check` fails when the committed
table has drifted from the index.

usage:
  infra/scripts/secrets-index.py render-manifest [--index PATH] [--out PATH]
  infra/scripts/secrets-index.py bundles [--index PATH]
  infra/scripts/secrets-index.py bundle <output-or-bundle> [--index PATH]
  infra/scripts/secrets-index.py list [--index PATH]
  infra/scripts/secrets-index.py table [--index PATH] [--check]
"""

from __future__ import annotations

import argparse
import difflib
import json
import sys
from pathlib import Path


def output_shape(output: dict) -> str:
    shape = output.get("output") or output.get("format", "document")
    return "document" if shape == "yaml" else shape


ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_INDEX = ROOT / "units" / "secrets" / "state" / "index.json"
DEFAULT_DOC = ROOT / "docs" / "secrets.md"
BEGIN = "<!-- BEGIN GENERATED: secrets table (infra/scripts/secrets-index.py table) -->"
END = "<!-- END GENERATED: secrets table -->"


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def render_table(index: dict) -> str:
    lines = [
        "| Secret | Where it lives | Installed as | Read by |",
        "| --- | --- | --- | --- |",
    ]
    for output in index.get("outputs", []):
        consumer = output.get("consumer", "")
        if output.get("staged"):
            reader = "staged: no consumer yet"
        else:
            reader = f"`{consumer}`" if consumer else "none"
        lines.append(
            f"| `{output['name']}` | `units/secrets/state/{output['bundle']}` key "
            f"`{output['key']}`, {output_shape(output)} "
            f"| `{output['uid']}:{output['gid']}` `{output['mode']}` | {reader} |"
        )
    return "\n".join(lines) + "\n"


def committed_table(path: Path) -> str | None:
    """The table between the markers, or None when the document has no region."""
    lines = path.read_text(encoding="utf-8").splitlines()
    try:
        start = lines.index(BEGIN) + 1
        end = lines.index(END)
    except ValueError:
        return None
    return "\n".join(lines[start:end]) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command", choices=["render-manifest", "bundles", "bundle", "list", "table"]
    )
    parser.add_argument("name", nargs="?")
    parser.add_argument("--index", default=str(DEFAULT_INDEX))
    parser.add_argument("--out")
    parser.add_argument(
        "--check",
        action="store_true",
        help=f"with table: fail when {DEFAULT_DOC.relative_to(ROOT)} differs from the index",
    )
    args = parser.parse_args()

    index = load(Path(args.index))
    outputs = index.get("outputs", [])
    if args.command == "table":
        table = render_table(index)
        if not args.check:
            sys.stdout.write(table)
            return 0
        committed = committed_table(DEFAULT_DOC)
        if committed is None:
            print(f"secrets-index: {DEFAULT_DOC} has no generated table region", file=sys.stderr)
            return 1
        # Blank lines around the table are the document's business; the rows are not.
        if committed.strip() != table.strip():
            print(
                f"secrets-index: {DEFAULT_DOC.relative_to(ROOT)} is stale; regenerate it with "
                "infra/scripts/secrets-index.py table",
                file=sys.stderr,
            )
            for line in difflib.unified_diff(
                committed.splitlines(), table.splitlines(), "committed", "rendered", lineterm=""
            ):
                print(line, file=sys.stderr)
            return 1
        print(f"ok   {len(outputs)} output(s) render the document's table")
        return 0
    if args.command == "list":
        for output in outputs:
            print(f"{output['name']}\t{output['bundle']}\t{output.get('consumer', '')}")
        return 0
    if args.command == "bundle":
        if not args.name:
            parser.error("bundle needs an output or bundle name")
        for output in outputs:
            if args.name in {output["name"], output["bundle"]}:
                print(output["bundle"])
                return 0
        print(f"secrets-index: {args.name} is not an output or bundle", file=sys.stderr)
        return 1
    if args.command == "bundles":
        for bundle in sorted({output["bundle"] for output in outputs}):
            print(bundle)
        return 0

    lines = []
    for output in outputs:
        lines.append(
            " ".join(
                [
                    output["name"],
                    output["bundle"],
                    output["key"],
                    output["uid"],
                    output["gid"],
                    output["mode"],
                    output_shape(output),
                ]
            )
        )
    content = "\n".join(lines) + "\n"
    if args.out:
        Path(args.out).write_text(content, encoding="utf-8")
    else:
        sys.stdout.write(content)
    return 0


if __name__ == "__main__":
    sys.exit(main())
