"""The supervised IMAP daemon: IDLE, reconnect and the CLI."""

from __future__ import annotations

import argparse
import imaplib
import json
import signal
import sys
import threading
import time
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from pathlib import Path

from ...errors import DataPlaneError
from .imap_collect import (
    ImapMailbox,
    collect_mailbox,
)
from .imap_wire import (
    BACKOFF_BASE,
    BACKOFF_CAP,
    BURST_SECONDS,
    MAX_IDLE_FOLDERS,
    PUBLISH_POLL,
)

# --------------------------------------------------------------------------- #
# The service
# --------------------------------------------------------------------------- #


def _captured_at() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def backoff_delay(attempt: int) -> float:
    """Reconnect delay: 1, 2, 4, ... capped, because the provider restarts."""

    return min(BACKOFF_CAP, BACKOFF_BASE * (2**attempt))


def _classify(error: Exception) -> str:
    """``transient``, ``fatal`` or ``unexpected``.

    A socket error is a server that will come back, and so is one that says it
    has had enough of this connection for now: ``NO [LIMIT] Too many requests``
    arrives as an ``imaplib`` error, which is otherwise fatal, so the text is
    read before the type. A data-plane refusal is a mailbox that will not: the
    epoch moved, a folder vanished, a feed refused the pass. Retrying that merely
    hides the human's task.
    """

    text = str(error).lower()
    if "authenticationfailed" in text:
        return "fatal"
    if "[limit]" in text or "too many requests" in text:
        return "transient"
    if isinstance(error, imaplib.IMAP4.abort):
        return "transient"
    if isinstance(error, (DataPlaneError, imaplib.IMAP4.error)):
        return "fatal"
    if isinstance(error, (OSError, EOFError)):
        return "transient"
    return "unexpected"


class StreamCollector:
    """One long-running process: initial pass, IDLE watchers, debounced passes."""

    def __init__(
        self,
        *,
        root: str | Path,
        state_root: str | Path | None = None,
        host: str,
        port: int,
        user: str,
        password: str,
        debounce: float,
        reconcile: float,
        allow_empty_folders: frozenset[str] = frozenset(),
        allow_missing_folders: frozenset[str] = frozenset(),
    ) -> None:
        self._root = Path(root)
        self._state_root = self._root if state_root is None else Path(state_root)
        self._host = host
        self._port = port
        self._user = user
        self._password = password
        self._debounce = debounce
        self._reconcile = reconcile
        self._allow_empty_folders = allow_empty_folders
        self._allow_missing_folders = allow_missing_folders
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._first_event: float | None = None
        self._last_event: float | None = None
        self._failure: Exception | None = None
        self._watchers: dict[str, threading.Thread] = {}
        self._idle_lock = threading.Lock()
        self._idle_boxes: set[ImapMailbox] = set()
        self._idle_cap_logged = False

    # -- the wire ---------------------------------------------------------- #

    def connect(self) -> ImapMailbox:
        return ImapMailbox(self._host, self._port, self._user, self._password)

    def run(self) -> int:
        self._install_signal_handlers()
        try:
            folders = self._retrying(self._pass, "initial pass")
            if folders is not None:
                self._ensure_watchers(folders)
                self._publish_loop()
        finally:
            self._stop.set()
            self._shutdown_idle_boxes()
            for thread in list(self._watchers.values()):
                thread.join(timeout=10)
        if self._failure is not None:
            print(f"mail-stream: {self._failure}", file=sys.stderr, flush=True)
            return 1
        return 0

    def _install_signal_handlers(self) -> None:
        # The handler only raises the flag; sockets are shut down by run()'s
        # finally, where it is safe to take the locks the watchers also use.
        for number in (signal.SIGTERM, signal.SIGINT):
            signal.signal(number, lambda *_: self._stop.set())

    # -- passes ------------------------------------------------------------ #

    def _pass(self) -> list[str]:
        mailbox = self.connect()
        try:
            # collect_mailbox commits one folder's feed at a time; a refusal
            # leaves that folder as the last ledger described it, because the
            # ledger is written last and the pages it names are staged first.
            run = collect_mailbox(
                mailbox,
                self._root,
                _captured_at(),
                self._progress,
                state_root=self._state_root,
                allow_empty_folders=self._allow_empty_folders,
                allow_missing_folders=self._allow_missing_folders,
            )
        finally:
            mailbox.close()

        payload = {
            "source_id": run.source_id,
            "objects": run.objects,
            "written": run.written,
            "deleted": run.deleted,
            "detail": dict(run.details),
            "feed": str(self._state_root),
            "pages": str(self._root),
        }
        print(json.dumps(payload, sort_keys=True), flush=True)
        return list(run.details.get("folders", {}))

    @staticmethod
    def _progress(line: str) -> None:
        print(f"mail-stream: {line}", file=sys.stderr, flush=True)

    def _retrying(self, action: Callable[[], list[str]], label: str) -> list[str] | None:
        attempt = 0
        while not self._stop.is_set():
            try:
                return action()
            except Exception as error:
                kind = _classify(error)
                if kind == "unexpected":
                    raise
                if kind == "fatal":
                    self._failure = error
                    self._stop.set()
                    return None
                delay = backoff_delay(attempt)
                print(
                    f"mail-stream: {label} failed: {error}; retrying in {delay:.0f}s",
                    file=sys.stderr,
                    flush=True,
                )
                self._stop.wait(delay)
                attempt += 1
        return None

    # -- cadence ----------------------------------------------------------- #

    def notify(self) -> None:
        """Record a pushed EXISTS/EXPUNGE; the publisher decides when to act."""

        now = time.monotonic()
        with self._lock:
            if self._first_event is None:
                self._first_event = now
            self._last_event = now

    def _due(self, last_pass: float) -> bool:
        with self._lock:
            first, last = self._first_event, self._last_event
        now = time.monotonic()
        if first is None or last is None:
            return now - last_pass >= self._reconcile
        return now >= min(last + self._debounce, first + BURST_SECONDS)

    def _consume_events(self) -> None:
        with self._lock:
            self._first_event = None
            self._last_event = None

    def _publish_loop(self) -> None:
        last_pass = time.monotonic()
        while not self._stop.is_set():
            self._stop.wait(PUBLISH_POLL)
            if self._stop.is_set() or not self._due(last_pass):
                continue
            self._consume_events()
            folders = self._retrying(self._pass, "incremental pass")
            if folders is None:
                return
            last_pass = time.monotonic()
            self._ensure_watchers(folders)

    # -- watchers ---------------------------------------------------------- #

    def _ensure_watchers(self, folders: Iterable[str]) -> None:
        for folder in folders:
            with self._lock:
                if folder in self._watchers:
                    continue
                if len(self._watchers) >= MAX_IDLE_FOLDERS:
                    if not self._idle_cap_logged:
                        self._idle_cap_logged = True
                        print(
                            f"mail-stream: more than {MAX_IDLE_FOLDERS} folders; "
                            "idling the first ones and sweeping the rest",
                            file=sys.stderr,
                            flush=True,
                        )
                    continue
                thread = threading.Thread(
                    target=self._watch, args=(folder,), name=f"idle {folder}", daemon=True
                )
                self._watchers[folder] = thread
                thread.start()

    def _watch(self, folder: str) -> None:
        attempt = 0
        while not self._stop.is_set():
            mailbox: ImapMailbox | None = None
            try:
                mailbox = self.connect()
                with self._idle_lock:
                    self._idle_boxes.add(mailbox)
                mailbox.select(folder)
                attempt = 0
                mailbox.idle(self.notify, self._stop)
            except Exception as error:
                kind = _classify(error)
                if kind == "unexpected":
                    self._failure = error
                    self._stop.set()
                    return
                if self._stop.is_set():
                    return
                if kind == "fatal":
                    self._failure = error
                    self._stop.set()
                    return
                delay = backoff_delay(attempt)
                print(
                    f"mail-stream: idle {folder} lost: {error}; reconnecting in {delay:.0f}s",
                    file=sys.stderr,
                    flush=True,
                )
                self._stop.wait(delay)
                attempt += 1
            finally:
                if mailbox is not None:
                    with self._idle_lock:
                        self._idle_boxes.discard(mailbox)
                    mailbox.close()

    def _shutdown_idle_boxes(self) -> None:
        with self._idle_lock:
            boxes = list(self._idle_boxes)
        for mailbox in boxes:
            mailbox.shutdown()


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="homelab.data_plane.collectors.stream",
        description=(
            "Collect mail from the provider's IMAPS server, committing one "
            "folder's feed at a time, woken by IDLE."
        ),
    )
    parser.add_argument("--host", required=True)
    parser.add_argument("--port", type=int, default=993)
    parser.add_argument("--user", required=True)
    parser.add_argument("--password-file", required=True)
    parser.add_argument(
        "--root",
        required=True,
        metavar="DIR",
        help=(
            "the feed tree that holds state.json and the per-folder ledgers "
            "(feeds/mail); pages go here unless --pages-root is set"
        ),
    )
    parser.add_argument(
        "--pages-root",
        default=None,
        metavar="DIR",
        help="the page tree of raw messages; defaults to --root",
    )
    parser.add_argument(
        "--events-debounce",
        type=float,
        default=30.0,
        metavar="SECONDS",
        help="quiet time after a pushed event before the next pass (default: 30)",
    )
    parser.add_argument(
        "--allow-empty-folder",
        action="append",
        default=[],
        metavar="FOLDER",
        help=(
            "record a folder that still exists as emptied, instead of refusing "
            "the pass; repeat for more than one folder"
        ),
    )
    parser.add_argument(
        "--allow-missing-folder",
        action="append",
        default=[],
        metavar="FOLDER",
        help=(
            "record a folder the provider no longer lists as absent, keeping its "
            "pages, instead of refusing the pass; repeat for more than one folder"
        ),
    )
    parser.add_argument(
        "--reconcile-interval",
        type=float,
        default=3600.0,
        metavar="SECONDS",
        help="safety pass with no events at all (default: 3600)",
    )
    return parser


def main(argv: Iterable[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(list(sys.argv[1:] if argv is None else argv))
    if args.port < 1 or args.port > 65535:
        parser.error("--port is not a TCP port")
    if args.events_debounce <= 0:
        parser.error("--events-debounce must be positive")
    if args.reconcile_interval <= 0:
        parser.error("--reconcile-interval must be positive")

    try:
        password = Path(args.password_file).read_text(encoding="utf-8").strip()
    except OSError as error:
        print(
            f"mail-stream: cannot read {args.password_file}: {error}",
            file=sys.stderr,
        )
        return 2
    if not password:
        print(f"mail-stream: {args.password_file} is empty", file=sys.stderr)
        return 2

    collector = StreamCollector(
        root=args.pages_root or args.root,
        state_root=args.root,
        host=args.host,
        port=args.port,
        user=args.user,
        password=password,
        debounce=args.events_debounce,
        reconcile=args.reconcile_interval,
        allow_empty_folders=frozenset(args.allow_empty_folder),
        allow_missing_folders=frozenset(args.allow_missing_folder),
    )
    return collector.run()


if __name__ == "__main__":
    raise SystemExit(main())
