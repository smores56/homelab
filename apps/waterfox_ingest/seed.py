"""Plant the one-time Waterfox profile the browsing collector runs.

A signed-out browser cannot join Firefox Sync unattended, so the profile is
seeded once from the desktop's own sign-in and then kept alive by the browser:
the archive carries a quiesced ``places.sqlite`` (so the feed starts with the
history that is already on the machine) and the Firefox Accounts files the
desktop wrote (``signedInUser.json``, ``logins.json``, ``key4.db``, ``cert9.db``). This module
unpacks it into the profile volume exactly once, writes the reviewed preferences
to ``user.js`` and leaves a marker; a profile that already has one is refused, so
a restart never overwrites a live browser's database.

The archive is the only input and it is operator-supplied: every member must live
under ``profile/``, and links and device nodes are refused as well as path
traversal. Nothing here deletes the archive; the unit deletes it after a
successful run, so a failed seed leaves the only copy where the operator put it.

``--uid``/``--gid`` default to the agent's 1000:1000: the seed runs as that same
user (the unit says so), so every extracted path is the browser's to read from the
moment it exists and the chown below is a no-op the kernel allows unprivileged.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tarfile
import tempfile
from datetime import UTC, datetime
from pathlib import Path

#: A refusal is exit 3, the same code the collectors use: nothing is written and
#: the journal names the reason.
EXIT_REFUSED = 3

UNIT = "agent-waterfox-seed"

#: The archive's one top-level directory and the marker that makes the seed once.
PROFILE = "profile"
#: The files Firefox Accounts needs together. NSS opens key4.db and cert9.db in
#: one database: without cert9 the login manager cannot decrypt the session and
#: the browser starts signed out, so a partial set is refused instead of seeded.
CREDENTIALS = ("signedInUser.json", "logins.json", "key4.db", "cert9.db")
MARKER = ".seeded"
PREF_FILE = "user.js"
OWNER_UID = 1000
OWNER_GID = 1000

#: The preferences the collector depends on, written once beside the copied
#: profile. `user.js` is re-applied on every start, so a seeded key cannot drift.
#:
#: History is the only engine that syncs: bookmarks, passwords, tabs, add-ons and
#: prefs stay on the desktop and out of this profile's reach. Updates and the
#: welcome/default-browser UI are off because this browser exists only to sync.
#: The proxy prefs are the collector's egress gate -- `agent-waterfox.network`
#: has no route, and `--dns` points the container at the allowlist resolver.
USER_JS = """\
user_pref("services.sync.engine.history", true);
user_pref("services.sync.engine.bookmarks", false);
user_pref("services.sync.engine.passwords", false);
user_pref("services.sync.engine.tabs", false);
user_pref("services.sync.engine.addons", false);
user_pref("services.sync.engine.prefs", false);
user_pref("app.update.auto", false);
user_pref("app.update.enabled", false);
user_pref("browser.aboutwelcome.enabled", false);
user_pref("browser.shell.checkDefaultBrowser", false);
user_pref("browser.startup.page", 0);
user_pref("datareporting.policy.dataSubmissionEnabled", false);
user_pref("toolkit.telemetry.enabled", false);
user_pref("network.trr.mode", 5);
user_pref("network.proxy.type", 1);
user_pref("network.proxy.http", "10.89.74.2");
user_pref("network.proxy.http_port", 3128);
user_pref("network.proxy.ssl", "10.89.74.2");
user_pref("network.proxy.ssl_port", 3128);
user_pref("network.proxy.no_proxies_on", "");
user_pref("network.proxy.failover_direct", false);
"""


class SeedError(RuntimeError):
    """A refused archive, profile directory or marker."""


def log(event: str, **fields: object) -> None:
    record = {
        "ts": datetime.now(UTC).isoformat(timespec="seconds"),
        "unit": UNIT,
        "event": event,
    }
    record.update(fields)
    print(json.dumps(record, sort_keys=True), flush=True)


def _members(archive: Path) -> list[tarfile.TarInfo]:
    try:
        with tarfile.open(archive, "r:*") as tar:
            members = tar.getmembers()
    except (OSError, tarfile.TarError) as exc:
        raise SeedError(f"{archive.name} is not a readable tar archive: {exc}") from exc
    if not members:
        raise SeedError(f"{archive.name} is empty")
    for member in members:
        name = member.name
        if name != PROFILE and not name.startswith(PROFILE + "/"):
            raise SeedError(f"{name!r} is outside {PROFILE}/")
        if ".." in Path(name).parts:
            raise SeedError(f"{name!r} climbs out of {PROFILE}/")
        if member.issym() or member.islnk():
            raise SeedError(f"{name!r} is a link; the seed carries regular files only")
        if member.ischr() or member.isblk() or member.isfifo() or member.isdev():
            raise SeedError(f"{name!r} is not a regular file or directory")
    names = {member.name for member in members}
    present = {name for name in CREDENTIALS if f"{PROFILE}/{name}" in names}
    if present and len(present) != len(CREDENTIALS):
        missing = ", ".join(sorted(set(CREDENTIALS) - present))
        raise SeedError(f"the credential set is incomplete: {missing} is missing")
    return members


def _hand_to(path: Path, uid: int, gid: int) -> None:
    """Give every extracted path to the browser's user, keeping it private."""

    for entry in [path, *path.rglob("*")]:
        os.chown(entry, uid, gid)
        os.chmod(entry, 0o700 if entry.is_dir() else 0o600)


def seed(
    archive: str | Path, root: str | Path, *, uid: int = OWNER_UID, gid: int = OWNER_GID
) -> dict:
    """Unpack ``archive`` into ``root`` once, write ``user.js`` and mark it seeded."""

    archive = Path(archive)
    root = Path(root)
    marker = root / MARKER
    if marker.exists():
        raise SeedError(f"{root} is already seeded ({MARKER} exists)")
    destination = root / PROFILE
    if destination.exists():
        raise SeedError(f"{destination} already exists; refusing to replace a live profile")

    _members(archive)
    root.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".seed-", dir=root))
    try:
        try:
            with tarfile.open(archive, "r:*") as tar:
                tar.extractall(staging, filter="data")
        except (OSError, tarfile.TarError) as exc:
            raise SeedError(f"{archive.name} could not be unpacked: {exc}") from exc
        extracted = staging / PROFILE
        if not extracted.is_dir():
            raise SeedError(f"{archive.name} has no {PROFILE}/ directory")
        pref = extracted / PREF_FILE
        pref.write_text(USER_JS, encoding="utf-8")
        os.chmod(pref, 0o600)
        _hand_to(extracted, uid, gid)
        os.replace(extracted, destination)
        marker.write_text("", encoding="utf-8")
        os.chown(marker, uid, gid)
        os.chmod(marker, 0o600)
    finally:
        shutil.rmtree(staging, ignore_errors=True)

    return {
        "profile": str(destination),
        "files": sum(1 for entry in destination.rglob("*") if entry.is_file()),
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="waterfox-seed",
        description="Plant the one-time Waterfox profile the browsing collector runs.",
    )
    parser.add_argument("--archive", required=True, help="the operator-supplied tar archive")
    parser.add_argument("--profile", required=True, help="the profile volume to seed")
    parser.add_argument("--uid", type=int, default=OWNER_UID)
    parser.add_argument("--gid", type=int, default=OWNER_GID)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(list(sys.argv[1:] if argv is None else argv))
    try:
        details = seed(args.archive, args.profile, uid=args.uid, gid=args.gid)
    except (SeedError, OSError) as error:
        log("refused", reason=str(error))
        return EXIT_REFUSED
    log("seeded", **details)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
