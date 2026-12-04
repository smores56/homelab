"""The audit trail: one JSON line per mutating tool call.

The line names the tool, the targets the tool declared and the outcome, and
nothing else: no bodies, no credentials, no provider text.

The outcome is known only after the handler ran, so the sink descriptor is
opened before the handler and written after it: an unwritable sink refuses the
call before the provider is reached, and a write that still fails afterwards is
reported as applied-but-unrecorded, never as something a retry should repeat.
Each line is one write to an O_APPEND descriptor, so concurrent calls interleave
at line boundaries without a lock.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone


class AuditError(Exception):
    """The audit sink cannot be written, so the mutation must not run."""


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class Audit:
    def __init__(self, state_dir):
        self.state_dir = state_dir
        self.path = os.path.join(state_dir, "audit.jsonl")

    def open(self):
        """Open the sink for append before the mutation runs, or refuse it."""
        try:
            os.makedirs(self.state_dir, exist_ok=True)
            descriptor = os.open(self.path, os.O_APPEND | os.O_WRONLY | os.O_CREAT, 0o600)
        except OSError as exc:
            raise AuditError(f"the audit log is not writable at {self.path}: {exc}") from None
        return os.fdopen(descriptor, "a", encoding="utf-8")

    def write(self, handle, tool, target, outcome):
        """Append the line to the descriptor ``open`` returned, then close it."""
        line = json.dumps(
            {"at": _now(), "tool": tool, "target": target, "outcome": outcome},
            sort_keys=True,
        )
        try:
            handle.write(line + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        except OSError as exc:
            raise AuditError(f"the audit log could not be appended to {self.path}: {exc}") from None
        finally:
            handle.close()


__all__ = ["Audit", "AuditError"]
