"""Validate and render typed app definitions for the `apps` tenant.

A definition is ``homelab-apps/apps/<name>/app.toml`` and may declare only
what the platform is willing to interpret: a digest-pinned image, one
container port, environment values, references to its own named secrets, a
data quota, and an egress class. There is deliberately no field for a host
path, an extra mount, a device, a capability, privileged mode, a socket, a
host or custom network, a published port, a user or an SELinux option, so a
definition cannot express them. Unknown keys are errors at every level.

    scripts/apps-schema.py validate --root <homelab-apps checkout>         [--secrets <tenant sops json>]
    scripts/apps-schema.py render --root <homelab-apps checkout> --out <dir>         [--secrets <tenant sops json>] [--check] [--allow-empty]

``validate`` prints ``apps/<name>/app.toml: <problem>`` per problem on stdout
and exits non-zero; it prints nothing when the tree is clean. It is the same
check that smortress re-runs on the fetched commit before rendering, so it
fails closed — a missing ``apps/`` directory is an error, not an empty plan —
and it reads the tenant SOPS file's *key names* only, never a value.

``render`` emits one rootless Podman Quadlet per app and ``plan.json``; it
validates first and writes nothing when any definition is rejected. An ``apps/``
directory with no app in it is refused unless ``--allow-empty`` is given: a
mistyped root or a failed extract must not empty the tenant, while the deploy
that removes the last app has to be able to render the empty plan that stops
every unit and prunes every Serve route.

Quadlets are user units for the unprivileged ``apps`` user: they publish
nothing — ingress is the root-owned proxy in ``hosts/server/scripts/serve-apps-ingress.sh``,
because a rootless publish forwards as the tenant uid and the tenant's egress
table drops tenant traffic — receive pasta networking for ``egress = "internet"`` and the
tenant's internal (routeless) network otherwise, mount exactly their own data
directory read-write,
drop every capability, run a read-only root with no-new-privileges, carry
a per-app SELinux MCS level, and carry their own memory, CPU and task limits
rather than inheriting them from a ``user-<uid>.slice`` drop-in that stops
applying when sysusers allocates a different id. The tenant's prerequisites are
not dependencies of these units: a user unit cannot resolve a system unit, so a
``Requires=apps-user.service`` here fails the unit outright
("Unit ... not found"). What gates the tenant is the prerequisites' own
``Before=systemd-logind.service``, which is what orders them ahead of the
lingering user manager that starts these. ``plan.json`` is what the deploy, the
Serve wiring and the quota applier read: the loopback port, the base path, the
data path, the ZFS project id and the quota.

Stdlib only, python 3.11 or later: the image ships one python3 and no
third-party packages."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .render import render
from .validate import validate_root
from .verify import verify_plan


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    validate = sub.add_parser("validate", help="check every app.toml under <root>/apps")
    validate.add_argument("--root", type=Path, default=Path("."))
    validate.add_argument(
        "--secrets",
        type=Path,
        help="tenant SOPS JSON file; required when a definition references secrets",
    )

    render_cmd = sub.add_parser("render", help="write one Quadlet per app and plan.json")
    render_cmd.add_argument("--root", type=Path, default=Path("."))
    render_cmd.add_argument("--out", type=Path, required=True)
    render_cmd.add_argument(
        "--secrets",
        type=Path,
        help="tenant SOPS JSON file; required when a definition references secrets",
    )
    render_cmd.add_argument("--check", action="store_true", help="fail on drift instead of writing")
    render_cmd.add_argument(
        "--allow-empty",
        action="store_true",
        help="render the empty tenant (no app definitions) instead of refusing",
    )

    verify_cmd = sub.add_parser("verify-plan", help="re-validate a rendered plan.json")
    verify_cmd.add_argument("--plan", type=Path, required=True)

    args = parser.parse_args(argv)
    if (
        args.command in {"validate", "render"}
        and args.secrets is not None
        and not args.secrets.is_file()
    ):
        print(f"{args.secrets}: tenant SOPS file is not a file", file=sys.stderr)
        return 1
    if args.command == "validate":
        problems = validate_root(args.root, args.secrets)
        for problem in problems:
            print(problem)
        return 1 if problems else 0
    if args.command == "render":
        return render(args.root, args.out, args.secrets, args.check, args.allow_empty)
    if args.command == "verify-plan":
        problems = verify_plan(args.plan)
        for problem in problems:
            print(problem)
        return 1 if problems else 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
