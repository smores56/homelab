"""The GitHub capture's credential-isolating git and askpass helpers.

``github-backup-git`` strips URL userinfo from every argument before exec'cing
the real git, so the token python-github-backup embeds in a clone URL never
reaches ``.git/config``.  ``github-backup-askpass`` answers git's prompt from the
systemd/Podman credential file; the token is written only to stdout, as git's
credential helper contract requires.
"""

from __future__ import annotations

import os
import sys


def _strip_credentials(argument: str) -> str:
    scheme_end = argument.find("://")
    if scheme_end < 0:
        return argument
    at = argument.find("@", scheme_end + 3)
    if at < 0:
        return argument
    return f"{argument[:scheme_end]}://{argument[at + 1 :]}"


def github_backup_git(argv: list[str]) -> int:
    args = [_strip_credentials(argument) for argument in argv]
    git_bin = os.environ.get("GIT_REAL") or "/usr/bin/git"
    try:
        os.execvp(git_bin, [git_bin, *args])
    except OSError as error:
        print(f"{git_bin}: {error.strerror}", file=sys.stderr)
        return 127
    return 0


def github_backup_askpass(argv: list[str]) -> int:
    prompt = argv[0] if argv else ""
    token_file = f"{os.environ.get('CREDENTIALS_DIRECTORY') or ''}/github-token"

    # A PAT goes in the password field; the username GitHub wants alongside it
    # is a fixed string, and git only asks because the URL no longer carries one.
    if "username" in prompt or "Username" in prompt:
        print("x-access-token")
        return 0

    try:
        with open(token_file, encoding="utf-8", errors="surrogateescape", newline="") as handle:
            line = handle.readline()
    except OSError:
        print(
            f"askpass: {token_file} is unreadable; the unit's LoadCredential did not run",
            file=sys.stderr,
        )
        return 1
    token = line[:-1] if line.endswith("\n") else line
    if not token:
        print(f"askpass: {token_file} is empty", file=sys.stderr)
        return 1
    print(token)
    return 0


COMMANDS = {
    "github-backup-git": github_backup_git,
    "github-backup-askpass": github_backup_askpass,
}
