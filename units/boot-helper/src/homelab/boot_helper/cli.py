"""The one command dispatcher for the boot-contract helper runtime."""

from __future__ import annotations

import sys

from . import (
    data_health,
    firewall,
    root_access,
    server_services,
    storage,
    storage_luks,
    storage_zfs,
    sysext_update,
    warpgate_access,
)

COMMANDS = {
    **storage.COMMANDS,
    **storage_zfs.COMMANDS,
    **storage_luks.COMMANDS,
    **server_services.COMMANDS,
    **data_health.COMMANDS,
    **sysext_update.COMMANDS,
    **warpgate_access.COMMANDS,
    **root_access.COMMANDS,
    "firewall": firewall.main,
}


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in {"-h", "--help"}:
        print("usage: homelab-boot-helper <command> [args...]")
        print("\ncommands:")
        for name in sorted(COMMANDS):
            print(f"  {name}")
        return 0
    name, rest = args[0], args[1:]
    command = COMMANDS.get(name)
    if command is None:
        print(f"homelab-boot-helper: unknown command {name!r}", file=sys.stderr)
        return 2
    return command(rest)


if __name__ == "__main__":
    raise SystemExit(main())
