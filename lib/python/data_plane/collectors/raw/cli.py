"""Run one raw collector: enumerate a provider's output into its feed.

The library never guesses where its input is; this is the operator surface that
supplies it. It is what a systemd unit runs, and what a human runs by hand
against a fixture directory.

A run is one complete pass. It writes only the pages the feed does not already
hold and commits them with the ledger that names them. A refusal commits nothing.

``--dry-run`` enumerates and validates, then publishes nothing: no page bytes
and no ledger.

Refusals are exit code 3 with the reason on stderr: a partial enumeration, a
changed UIDVALIDITY, an error list, a database that was still being written. The
point of the command is that those never become a committed state.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from pathlib import Path

from ...errors import DataPlaneError, ValidationError
from ..state import FeedState
from .browsing_sync import collect_browsing_sync
from .caldav import CalendarClient
from .calendar import SOURCE_ID as CALENDAR_SOURCE
from .calendar import collect_calendar
from .feed import FeedRun
from .finance import SOURCE_ID as FINANCE_SOURCE
from .finance import collect_simplefin
from .history import SOURCE_ID as BROWSING_SOURCE
from .simplefin import AccessUrl, fetch_accountset
from .thundermail import SOURCE_ID as THUNDERMAIL_SOURCE
from .thundermail import collect_thundermail

EXIT_REFUSED = 3

#: Days of overlap on the provider request, so a boundary transaction is not lost.
_WINDOW_OVERLAP_DAYS = 7
#: SimpleFIN answers a longer read with an entry in the AccountSet's `errors`
#: ("Requested date range exceeds recommended range of 45 days. In the future,
#: this may be capped."), and this collector refuses an AccountSet that carries
#: one. The overlap is part of the span, not added to it.
_WINDOW_CAP_DAYS = 45

_SOURCE_IDS = {
    "calendar": CALENDAR_SOURCE,
    "finance": FINANCE_SOURCE,
    "browsing-sync": BROWSING_SOURCE,
    "thundermail": THUNDERMAIL_SOURCE,
}


def _captured_at() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def _report(report: FeedRun, published: Path | None, *, dry_run: bool) -> dict:
    return {
        "source_id": report.source_id,
        "objects": report.objects,
        "carried": report.carried,
        "deleted": report.deleted,
        "details": dict(report.details),
        "published": str(published) if published is not None else None,
        "dry_run": dry_run,
        # A feed has no version: what moved is the pages it wrote and the
        # watermark it recorded, so those are what a caller reads here.
        "written": report.written,
        "run_at": report.run_at,
        "watermark": report.watermark,
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="data_plane.collectors.raw",
        description="Collect one provider's output into its feed.",
    )
    parser.add_argument(
        "--captured-at",
        default=None,
        help="capture timestamp recorded on every object (default: now, UTC)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="enumerate and validate, then publish nothing",
    )
    subparsers = parser.add_subparsers(dest="source", required=True)

    calendar = subparsers.add_parser("calendar", help="Tuta SDK entity JSON files")
    calendar.add_argument("--entities", required=True)
    calendar.add_argument(
        "--feed",
        required=True,
        help="the feed directory that holds state.json",
    )
    calendar.add_argument(
        "--pages",
        default=None,
        help="the page tree for events/<id>.ics; defaults to --feed",
    )

    thundermail = subparsers.add_parser("thundermail", help="the Thundermail calendars over CalDAV")
    thundermail.add_argument("--url", required=True, help="the CalDAV discovery URL")
    thundermail.add_argument("--user", required=True, help="the account the credential belongs to")
    thundermail.add_argument(
        "--key-file",
        required=True,
        help="read the app password from this file on every request",
    )
    thundermail.add_argument(
        "--feed",
        required=True,
        help="the feed directory that holds state.json",
    )
    thundermail.add_argument(
        "--pages",
        default=None,
        help="the page tree for <collection>/<uid>.ics; defaults to --feed",
    )
    thundermail.add_argument(
        "--allow-empty-collection",
        action="store_true",
        help="accept a recorded collection that lists no objects",
    )
    thundermail.add_argument(
        "--allow-missing-collection",
        action="store_true",
        help="accept a recorded collection the home no longer lists",
    )

    finance = subparsers.add_parser("finance", help="a SimpleFIN AccountSet document")
    finance.add_argument(
        "--accountset", default=None, help="path to an AccountSet JSON already on disk"
    )
    finance.add_argument(
        "--access-url-file",
        default=None,
        help="read the AccountSet from SimpleFIN with the access URL in this file",
    )
    finance.add_argument(
        "--accountset-url",
        default=None,
        help="the credential-free access URL used in the observation key "
        "(default: derived from --access-url-file)",
    )
    finance.add_argument(
        "--include-pending",
        action="store_true",
        help="the response was requested with pending items included",
    )
    finance.add_argument("--window-days", type=int, default=37)
    finance.add_argument("--now", type=int, default=None, help="epoch seconds, for replay")
    finance.add_argument(
        "--feed",
        required=True,
        help="the feed directory to write: accounts/, transactions/ and state.json",
    )

    sync = subparsers.add_parser(
        "browsing-sync", help="the Mozilla Sync history JSON ffsclient prints"
    )
    sync.add_argument(
        "--records",
        required=True,
        help="a file holding `ffsclient list history --decoded --format json`",
    )
    sync.add_argument(
        "--feed",
        required=True,
        help="the feed directory to write: history.jsonl plus state.json",
    )
    return parser


def _access_url(args: argparse.Namespace) -> AccessUrl:
    try:
        raw = Path(args.access_url_file).read_text(encoding="utf-8")
    except OSError as exc:
        raise ValidationError(f"{args.access_url_file} is unreadable") from exc
    return AccessUrl.parse(raw)


def _window(now: int, window_days: int) -> tuple[int, int]:
    """The provider window in epoch seconds, which is what SimpleFIN accepts.

    It refuses an ISO date outright: "Invalid start-date provided. It must be a
    UNIX timestamp integer." The overlap is deliberate -- a transaction that
    posts just after the start boundary must not fall between two runs.
    """

    span = min(window_days + _WINDOW_OVERLAP_DAYS, _WINDOW_CAP_DAYS)
    return now - span * 86400, now


def _fetched_accountset(access: AccessUrl, args: argparse.Namespace) -> Mapping:
    """Read one AccountSet over the network, with an explicit bounded window."""

    now = args.now if args.now is not None else int(datetime.now(UTC).timestamp())
    start, end = _window(now, args.window_days)
    return fetch_accountset(
        access,
        start_date=str(start),
        end_date=str(end),
        pending=args.include_pending,
    )


def _writer(args: argparse.Namespace) -> FeedState:
    """The feed this source commits into: the tree the agent reads, and no replica beside it."""

    pages = getattr(args, "pages", None) or args.feed
    return FeedState(
        pages,
        state_root=args.feed,
        source_id=_SOURCE_IDS[args.source],
        dry_run=args.dry_run,
    )


def run(args: argparse.Namespace) -> int:
    """One pass of one source, committed into its feed."""

    captured_at = args.captured_at or _captured_at()
    state = _writer(args)
    try:
        report = _collect(args, state, captured_at)
        published = None if args.dry_run else state.path
    finally:
        state.close()
    print(json.dumps(_report(report, published, dry_run=args.dry_run), sort_keys=True))
    return 0


def _collect(args: argparse.Namespace, state: FeedState, captured_at: str) -> FeedRun:
    if args.source == "calendar":
        report = collect_calendar(args.entities, state, captured_at=captured_at)
    elif args.source == "thundermail":
        report = collect_thundermail(
            CalendarClient(args.url, args.user, args.key_file),
            state,
            captured_at=captured_at,
            allow_empty_collection=args.allow_empty_collection,
            allow_missing_collection=args.allow_missing_collection,
        )
    elif args.source == "finance":
        if bool(args.accountset) == bool(args.access_url_file):
            raise ValidationError("finance wants exactly one of --accountset and --access-url-file")
        if args.access_url_file:
            access = _access_url(args)
            accountset = _fetched_accountset(access, args)
            args.accountset_url = args.accountset_url or access.url
        else:
            try:
                accountset = json.loads(Path(args.accountset).read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise ValidationError(f"{args.accountset} is not readable JSON") from exc
            if not isinstance(accountset, Mapping):
                raise ValidationError(f"{args.accountset} is not an object")
        if not args.accountset_url:
            raise ValidationError(
                "finance wants --accountset-url, or --access-url-file to derive it"
            )
        report = collect_simplefin(
            accountset,
            state,
            accountset_url=args.accountset_url,
            captured_at=captured_at,
            include_pending=args.include_pending,
            window_days=args.window_days,
            now=args.now,
        )
    elif args.source == "browsing-sync":
        try:
            envelopes = json.loads(Path(args.records).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValidationError(f"{args.records} is not readable JSON") from exc
        if not isinstance(envelopes, list):
            raise ValidationError(f"{args.records} is not a list of history records")
        report = collect_browsing_sync(envelopes, state, captured_at=captured_at)
    else:  # pragma: no cover - argparse rejects an unknown subcommand first
        raise ValidationError(f"unknown source {args.source!r}")

    return report


def main(argv: Iterable[str] | None = None) -> int:
    args = _parser().parse_args(list(sys.argv[1:] if argv is None else argv))
    try:
        return run(args)
    except DataPlaneError as error:
        print(f"raw-collect: {error}", file=sys.stderr)
        return EXIT_REFUSED


if __name__ == "__main__":
    raise SystemExit(main())
