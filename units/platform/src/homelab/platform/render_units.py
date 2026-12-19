#!/usr/bin/env python3
"""Render one host's boot-plane units from the shared templates.

    units/platform/src/homelab/platform/render_units.py --facts units/platform/state/hosts.d/edge.env \
        --templates units/platform/state/systemd/units --out /usr/lib/systemd/system

The plane exists once. Each template under --templates carries the unit text as
it reads on the host, with {{token}} where a host differs, and --facts names the
values for one host. Rendering happens inside the image build, so no rendered
copy is committed and the two images cannot hold two versions of one directive.
A rendered unit takes the template's own basename: the machine is the namespace,
so the same behaviour reads the same name on every host. A target that already
exists is refused rather than replaced: --out is the image's own
/usr/lib/systemd/system, so a template named after a base-image unit would
otherwise replace that unit silently.

Only {{token}} is substituted, and a `{{#if KEY}}` block is kept or dropped. The
unit text is copied otherwise byte for byte: a renderer that expanded shell
syntax would rewrite whatever an ExecStart hands a shell.

A facts file with no PLANE=1 describes a host that runs no boot plane; this
program then renders nothing and exits 0.

A host does not have every directive, and a directive it does not have is not an
empty value. Two block forms say so. `{{#if KEY}} ... {{/if}}` is kept when the
host sets KEY=1 and dropped when it sets KEY=0, for unit text that is a block of
lines. `{{#ifset KEY}} ... {{/ifset}}` is kept when KEY carries any non-empty
value and dropped otherwise, for a directive whose value is the host's (a timer's
`Persistent=` or `RandomizedDelaySec=`). The key itself must be there in both
forms: the laptop renders the sysext units out of this same set and pages
nothing, and a block key the facts miss is the same mistake as a token they miss
-- refusing it keeps a typo from silently deleting the page hook of a host that
pages. Nesting is not supported.

A host that runs part of the plane names the part: `PLANE_TEMPLATES` is a
space-separated list of the template basenames it renders, globs allowed, and a
template it does not match is written nowhere -- the server renders its boot
plane without the sysext units, the laptop renders the sysext units and update
pair, while the edge and the Pi share the tailnet join, the bind unit and the
update pair and nothing else. The key is optional: a host that omits it renders
every template it was given.
"""

import argparse
import fnmatch
import pathlib
import re
import sys

TOKEN = re.compile(r"\{\{([A-Za-z][A-Za-z0-9_]*)\}\}")
KEY = re.compile(r"[A-Z][A-Z0-9_]*")
# A value is emitted into unit text and into a single-quoted `sh -c`. Anything
# outside this set is refused rather than escaped: the facts are one line of
# data, and a quote or a semicolon in one is a mistake in the fact, not something
# the renderer should try to survive. An empty value is a value: it is how a host
# states an argument it does not pass (PLANE_UPGRADE_ARGS on the laptop and tang).
VALUE = re.compile(r"[A-Za-z0-9._:/@%+,=* -]*")
# A block is not a token: the body is unit text, rendered as usual once the
# block is kept, so every token inside it still needs a fact.
CONDITIONAL = re.compile(r"\{\{#if ([A-Z][A-Z0-9_]*)\}\}(.*?)\{\{/if\}\}", re.DOTALL)
# The second block form: kept when the fact carries a value, dropped when it is
# empty, so a host with no jitter renders no RandomizedDelaySec= line at all
# rather than one with nothing after the `=`.
SET_BLOCK = re.compile(r"\{\{#ifset ([A-Z][A-Z0-9_]*)\}\}(.*?)\{\{/ifset\}\}", re.DOTALL)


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
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if "$" in value:
            die(f"{path}:{number}: {key} needs shell expansion; facts are literal")
        if not VALUE.fullmatch(value):
            die(f"{path}:{number}: {key} carries a character the renderer will not emit")
        facts[key] = value
    return facts


def render(template: pathlib.Path, facts: dict[str, str]) -> str:
    text = template.read_text()

    def conditional(match: re.Match) -> str:
        key = match.group(1)
        if key not in facts:
            die(f"{template.name}: no {key} in the host's facts")
        value = facts[key]
        if value not in ("0", "1"):
            die(f"{template.name}: {key} is {value!r}; a block key is 0 or 1")
        return match.group(2) if value == "1" else ""

    text = CONDITIONAL.sub(conditional, text)

    def set_block(match: re.Match) -> str:
        key = match.group(1)
        if key not in facts:
            die(f"{template.name}: no {key} in the host's facts")
        return match.group(2) if facts[key] else ""

    text = SET_BLOCK.sub(set_block, text)

    def substitute(match: re.Match[str]) -> str:
        key = match.group(1)
        if key not in facts:
            die(f"{template.name}: no {key} in the host's facts")
        return facts[key]

    rendered = TOKEN.sub(substitute, text)
    # Any brace pair left is a token this renderer did not substitute -- a typo
    # such as `{{PLANE-PING}}` would otherwise ship verbatim and leave a unit
    # naming a unit that is not there.
    if "{{" in rendered or "}}" in rendered:
        die(f"{template.name}: a placeholder survived the render")
    return rendered
    return rendered


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="render-units.py",
        description="Render one host's boot-plane units from units/platform/state/systemd/units/.",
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

    if not args.templates.is_dir():
        die(f"{args.templates}: not a directory")

    templates = sorted(args.templates.glob("*.in"))
    selection = facts.get("PLANE_TEMPLATES")
    if selection is not None:
        # The selection is the host's statement of what it runs, so a template it
        # does not name is not rendered: rendering it anyway would ship a unit the
        # image has no program for, and the name would say nothing about it.
        globs = selection.split()
        templates = [t for t in templates if any(fnmatch.fnmatchcase(t.name, g) for g in globs)]
    if not templates:
        if selection is None:
            die(f"{args.templates}: no .in templates to render")
        die(f"{args.templates}: PLANE_TEMPLATES names none of its templates")

    args.out.mkdir(parents=True, exist_ok=True)
    for template in templates:
        target = args.out / template.name.removesuffix(".in")
        # --out is the image's own /usr/lib/systemd/system, so a template named
        # after a base-image unit would replace that unit with no record of it:
        # the image would start this body and the name would not say so.
        if target.exists():
            die(f"{template.name}: {target} already exists; the renderer replaces nothing")
        target.write_text(render(template, facts))
        target.chmod(0o644)
    return 0


if __name__ == "__main__":
    sys.exit(main())
