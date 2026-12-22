"""The one command dispatcher for the boot-contract helper runtime."""

from __future__ import annotations

import sys

from . import (
    data_health,
    firewall,
    server_services,
    ssh_agent_sock,
    storage,
    storage_crypttab,
    storage_luks,
    storage_zfs,
    sysext_update,
    warpgate_access,
)

COMMANDS = {
    **storage.COMMANDS,
    **storage_zfs.COMMANDS,
    **storage_luks.COMMANDS,
    **storage_crypttab.COMMANDS,
    **server_services.COMMANDS,
    **data_health.COMMANDS,
    **sysext_update.COMMANDS,
    **warpgate_access.COMMANDS,
    "firewall": firewall.main,
    "ssh-agent-sock": ssh_agent_sock.main,
}
# The development-only server commands live in the shared service module too;
# the boot runtime installs only the subset the host images actually call.
for _command in ("agent-config-seed", "syncthing-hostcheck"):
    COMMANDS.pop(_command, None)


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
