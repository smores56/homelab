"""One dispatcher for the user-domain Python CLIs.

The console entrypoints each call their module directly; this dispatcher exists
so a shell can invoke any of them through ``homelab-dotfiles <command>``.
"""

from __future__ import annotations

import sys

from . import (
    bootstrap,
    desktop_theme,
    secrets,
    sudo,
    user_dirs,
    zellij_plugin,
)

COMMANDS = {
    "bootstrap": bootstrap.main,
    "decrypt-secrets": secrets.main,
    "install-desktop-theme": desktop_theme.main,
    "install-user-dirs": user_dirs.main,
    "install-zjstatus": zellij_plugin.zjstatus_main,
    "add-sudo-credential": sudo.add_credential_main,
    "check-sudo-pins": sudo.check_pins_main,
}


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in {"-h", "--help"}:
        print("usage: homelab-dotfiles <" + "|".join(sorted(COMMANDS)) + "> [args...]")
        return 0 if args else 2
    command = args.pop(0)
    handler = COMMANDS.get(command)
    if handler is None:
        print(f"homelab-dotfiles: unknown command {command}", file=sys.stderr)
        return 2
    return int(handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
