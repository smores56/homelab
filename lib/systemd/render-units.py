#!/usr/bin/env python3
"""Render one host's platform units from the shared templates.

    lib/systemd/render-units.py --facts lib/hosts.d/edge.env \
        --templates lib/systemd/units --out /usr/lib/systemd/system

The plane exists once. Each template under --templates carries the unit text as
it reads on the host, with {{token}} where a host differs, and --facts names the
values for one host. Rendering happens inside the image build, so no rendered
copy is committed and the two images cannot hold two versions of one directive.

Only {{token}} is substituted. The unit text is copied otherwise byte for byte,
which matters for ExecStart: the daily update resolves a tag to a digest with
`$${digest}`, and a renderer that expanded shell syntax would rewrite it.

A facts file with no PLANE=1 describes a host that runs no platform plane; this
program then renders nothing and exits 0.
"""

import argparse
import pathlib
import re
import sys

TOKEN = re.compile(r"\{\{([A-Za-z][A-Za-z0-9_]*)\}\}")
KEY = re.compile(r"[A-Z][A-Z0-9_]*")
# Only identifier-shaped placeholders are the renderer's business. skopeo's
# --format argument is a Go template that itself reads `{{.Digest}}`, which is
# unit text and has to survive this program untouched.
PLACEHOLDER = re.compile(r"\{\{[ ]*[A-Za-z_][A-Za-z0-9_]*[ ]*\}\}")


def die(message: str) -> None:
    print(f"render-units: {message}", file=sys.stderr)
    raise SystemExit(2)


def read_facts(path: pathlib.Path) -> dict[str, str]:
    """The host's KEY=VALUE file, read strictly.

    Shell expansion is refused rather than attempted: the builder sources this
    file as shell, so a $VAR here would mean the built image and the rendered
    unit disagreed with whatever the build environment happened to export.
    """
    try:
        text = path.read_text()
    except OSError as error:
        die(f"cannot read {path}: {error.strerror}")

    facts: dict[str, str] = {}
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        if not sep or not KEY.fullmatch(key):
            die(f"{path}:{number}: not a KEY=VALUE line: {raw!r}")
        value = value.strip()
        if "$" in value:
            die(f"{path}:{number}: {key} needs shell expansion; facts are literal")
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        facts[key] = value
    return facts


def render(template: pathlib.Path, facts: dict[str, str]) -> str:
    text = template.read_text()

    def substitute(match: re.Match[str]) -> str:
        key = match.group(1)
        if key not in facts:
            die(f"{template.name}: no {key} in the host's facts")
        return facts[key]

    rendered = TOKEN.sub(substitute, text)
    leftover = PLACEHOLDER.search(rendered)
    if leftover:
        die(f"{template.name}: {leftover.group(0)} is not a token this renderer knows")
    return rendered


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="render-units.py",
        description="Render one host's platform units from lib/systemd/units/.",
    )
    parser.add_argument(
        "--facts", required=True, type=pathlib.Path, help="the host's KEY=VALUE facts file"
    )
    parser.add_argument(
        "--templates", required=True, type=pathlib.Path, help="the directory of .in templates"
    )
    parser.add_argument(
        "--out",
        required=True,
        type=pathlib.Path,
        help="the directory to write the rendered units into",
    )
    args = parser.parse_args()

    facts = read_facts(args.facts)
    if facts.get("PLANE") != "1":
        return 0

    prefix = facts.get("UNIT_PREFIX")
    if not prefix:
        die(f"{args.facts}: PLANE=1 but no UNIT_PREFIX names the units")
    if not args.templates.is_dir():
        die(f"{args.templates}: not a directory")

    templates = sorted(args.templates.glob("*.in"))
    if not templates:
        die(f"{args.templates}: no .in templates to render")

    args.out.mkdir(parents=True, exist_ok=True)
    for template in templates:
        name = f"{prefix}-{template.name.removesuffix('.in')}"
        target = args.out / name
        target.write_text(render(template, facts))
        target.chmod(0o644)
    return 0


if __name__ == "__main__":
    sys.exit(main())
