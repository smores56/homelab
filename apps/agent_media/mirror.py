"""The Sieve mirror: every script on disk, refreshed before and after a change.

The mirror is the only copy this feature keeps. A sync is a full ``LISTSCRIPTS``
plus a ``GETSCRIPT`` per script, written atomically (temp file, fsync, rename)
into ``<state_dir>/sieve``, with an ``active`` file naming the active script; a
script that vanished from the server is removed here too, so the directory is
exact rather than cumulative.

A sync failure is a ``MirrorError``. The Sieve tools refuse a destructive write
whose pre-sync failed and report a post-sync failure as a partial outcome, which
the next mutation repairs.
"""

from __future__ import annotations

import contextlib
import os
import tempfile

from .sieve import SieveError


class MirrorError(Exception):
    """The mirror could not be refreshed, so a destructive write must not run."""


class Mirror:
    def __init__(self, state_dir):
        self.directory = os.path.join(state_dir, "sieve")
        self.pointer = os.path.join(self.directory, "active")

    def sync(self, session):
        try:
            os.makedirs(self.directory, mode=0o700, exist_ok=True)
        except OSError as exc:
            raise MirrorError(
                f"the Sieve mirror at {self.directory} is unwritable: {exc}"
            ) from None
        try:
            scripts = session.listscripts()
            active = next((script["name"] for script in scripts if script["active"]), "")
            mirrored = set()
            for script in scripts:
                name = script["name"]
                if "/" in name or name in (".", ".."):
                    raise MirrorError(f"refusing to mirror a script named {name!r}")
                self._write(name + ".sieve", session.getscript(name))
                mirrored.add(name + ".sieve")
            self._prune(mirrored)
            self._write("active", active + "\n")
        except (OSError, SieveError) as exc:
            raise MirrorError(f"the Sieve mirror could not be refreshed: {exc}") from None

    def _prune(self, mirrored):
        for entry in os.listdir(self.directory):
            if entry.endswith(".sieve") and entry not in mirrored:
                os.remove(os.path.join(self.directory, entry))

    def _write(self, name, text):
        path = os.path.join(self.directory, name)
        descriptor, temporary = tempfile.mkstemp(
            dir=self.directory, prefix=f".{name}.", suffix=".tmp"
        )
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                handle.write(text)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, path)
        except OSError:
            with contextlib.suppress(OSError):
                os.remove(temporary)
            raise


def _safe(name):
    """A script name that can be a file name in the mirror directory."""
    return (
        bool(name)
        and name not in (".", "..")
        and "/" not in name
        and "\\" not in name
        and not any(character in name for character in "\r\n\x00")
    )


__all__ = ["Mirror", "MirrorError"]
