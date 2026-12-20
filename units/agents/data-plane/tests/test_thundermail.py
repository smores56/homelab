"""The Thundermail calendar pass: etag diff, absent-not-deleted, refusals.

The fake is the one the transport suite already drives, so what a pass sends and
what it leaves in the feed are the assertions. Every page is the provider's own
``.ics`` octets; an object that stops being listed keeps them and is marked
absent, because a listing that could be truncated is not deletion evidence.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from caldav_fake import HOME, USER
from homelab.data_plane.collectors.raw import cli
from homelab.data_plane.collectors.raw.caldav import CalendarClient, TruncatedReport
from homelab.data_plane.collectors.raw.thundermail import SOURCE_ID, collect_thundermail
from homelab.data_plane.collectors.state import FeedState
from homelab.data_plane.errors import PublishError

NOW = "2026-12-05T06:00:00Z"
PERSONAL = HOME + "personal/"
WORK = HOME + "work/"

COFFEE = (
    b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:e1\r\n"
    b"DTSTART:20251116T090000Z\r\nDTEND:20251116T100000Z\r\nSUMMARY:Coffee\r\n"
    b"END:VEVENT\r\nEND:VCALENDAR\r\n"
)
LUNCH = (
    b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:e3\r\n"
    b"DTSTART:20251117T120000Z\r\nSUMMARY:Lunch\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
)
STANDUP = (
    b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:e2\r\n"
    b"DTSTART;VALUE=DATE:20251103\r\nSUMMARY:Standup\r\n"
    b"END:VEVENT\r\nEND:VCALENDAR\r\n"
)


def calendars() -> dict[str, dict]:
    return {
        PERSONAL: {
            "displayname": "Personal",
            "objects": {"e1.ics": {"etag": '"1"', "body": COFFEE}},
        },
        WORK: {
            "displayname": "Work",
            "objects": {"e2.ics": {"etag": '"2"', "body": STANDUP}},
        },
    }


def pass_on(fake, key_file: Path, pages: Path, feeds: Path, **kwargs):
    """One committed pass, through the library the CLI calls."""

    client = CalendarClient(fake.url, USER, str(key_file))
    with FeedState(pages, state_root=feeds, source_id=SOURCE_ID) as state:
        return collect_thundermail(client, state, captured_at=NOW, **kwargs)


def ledger(feeds: Path) -> dict:
    return json.loads((feeds / "state.json").read_text(encoding="utf-8"))


def test_a_first_pass_writes_one_page_per_object_and_a_ledger(serve, key_file, tmp_path):
    fake = serve(calendars=calendars())
    pages, feeds = tmp_path / "pages", tmp_path / "feeds"

    run = pass_on(fake, key_file, pages, feeds)

    assert (pages / "personal" / "e1.ics").read_bytes() == COFFEE
    assert (pages / "work" / "e2.ics").read_bytes() == STANDUP
    document = ledger(feeds)
    assert document["source_id"] == "thundermail.calendar"
    assert document["counts"] == {"objects": 2, "written": 2, "carried": 0, "deleted": 0}
    assert document["watermark"] == {"pass": "full", "collections": 2}
    assert sorted(document["pages"]) == ["personal/e1.ics", "work/e2.ics"]
    assert document["pages"]["personal/e1.ics"]["metadata"] == {
        "collection": PERSONAL,
        "href": PERSONAL + "e1.ics",
        "etag": '"1"',
        "uid": "e1",
        "dtstart": "20251116T090000Z",
        "dtend": "20251116T100000Z",
        "summary": "Coffee",
    }
    assert document["pages"]["work/e2.ics"]["metadata"]["summary"] == "Standup"
    assert document["pages"]["work/e2.ics"]["metadata"]["dtstart"] == "20251103"
    assert (run.objects, run.written, run.carried, run.deleted) == (2, 2, 0, 0)


def test_an_identical_rerun_fetches_no_body_and_writes_nothing(serve, key_file, tmp_path):
    fake = serve(calendars=calendars())
    pages, feeds = tmp_path / "pages", tmp_path / "feeds"
    pass_on(fake, key_file, pages, feeds)
    inode = (pages / "personal" / "e1.ics").stat().st_ino
    fake.forget()

    run = pass_on(fake, key_file, pages, feeds)

    assert fake.gets() == []
    assert (run.objects, run.written) == (2, 0)
    assert ledger(feeds)["counts"]["written"] == 0
    assert (pages / "personal" / "e1.ics").stat().st_ino == inode


def test_one_changed_etag_rewrites_exactly_one_page(serve, key_file, tmp_path):
    fake = serve(calendars=calendars())
    pages, feeds = tmp_path / "pages", tmp_path / "feeds"
    pass_on(fake, key_file, pages, feeds)
    carried = (pages / "work" / "e2.ics").stat().st_ino
    moved = COFFEE.replace(b"SUMMARY:Coffee", b"SUMMARY:Coffee, later")
    fake.calendars[PERSONAL]["objects"]["e1.ics"] = {"etag": '"9"', "body": moved}
    fake.forget()

    run = pass_on(fake, key_file, pages, feeds)

    assert [request["path"] for request in fake.gets()] == [PERSONAL + "e1.ics"]
    assert run.written == 1
    assert (pages / "personal" / "e1.ics").read_bytes() == moved
    assert (pages / "work" / "e2.ics").stat().st_ino == carried
    assert ledger(feeds)["pages"]["personal/e1.ics"]["metadata"]["etag"] == '"9"'


def test_an_object_missing_from_a_listing_keeps_its_bytes_and_is_marked_absent(
    serve, key_file, tmp_path
):
    fake = serve(calendars=calendars())
    fake.calendars[PERSONAL]["objects"]["e3.ics"] = {"etag": '"3"', "body": LUNCH}
    pages, feeds = tmp_path / "pages", tmp_path / "feeds"
    pass_on(fake, key_file, pages, feeds)
    del fake.calendars[PERSONAL]["objects"]["e1.ics"]

    run = pass_on(fake, key_file, pages, feeds)

    assert (pages / "personal" / "e1.ics").read_bytes() == COFFEE
    entry = ledger(feeds)["pages"]["personal/e1.ics"]
    assert entry["present"] is True
    assert entry["absence_reason"] == "provider-supplies-no-tombstone"
    assert entry["absent_since"] == NOW
    assert ledger(feeds)["counts"] == {"objects": 3, "written": 0, "carried": 1, "deleted": 0}
    assert run.deleted == 0


def test_a_vanished_collection_refuses_and_commits_nothing(serve, key_file, tmp_path):
    fake = serve(calendars=calendars())
    pages, feeds = tmp_path / "pages", tmp_path / "feeds"
    pass_on(fake, key_file, pages, feeds)
    before = (feeds / "state.json").read_bytes()
    del fake.calendars[WORK]

    with pytest.raises(PublishError, match="allow-missing-collection"):
        pass_on(fake, key_file, pages, feeds)

    assert (feeds / "state.json").read_bytes() == before
    assert ledger(feeds)["pages"]["work/e2.ics"]["absence_reason"] is None
    assert (pages / "work" / "e2.ics").read_bytes() == STANDUP


def test_the_operator_can_acknowledge_a_missing_collection(serve, key_file, tmp_path):
    fake = serve(calendars=calendars())
    pages, feeds = tmp_path / "pages", tmp_path / "feeds"
    pass_on(fake, key_file, pages, feeds)
    del fake.calendars[WORK]

    pass_on(fake, key_file, pages, feeds, allow_missing_collection=True)

    entry = ledger(feeds)["pages"]["work/e2.ics"]
    assert (entry["present"], entry["absence_reason"]) == (True, "provider-supplies-no-tombstone")
    assert (pages / "work" / "e2.ics").read_bytes() == STANDUP


def test_a_truncated_report_refuses(serve, key_file, tmp_path):
    fake = serve(calendars=calendars(), truncate=True)
    pages, feeds = tmp_path / "pages", tmp_path / "feeds"

    with pytest.raises(TruncatedReport):
        pass_on(fake, key_file, pages, feeds)

    assert not (feeds / "state.json").exists()
    assert not pages.exists() or list(pages.iterdir()) == []


def test_an_empty_listing_for_a_recorded_collection_refuses(serve, key_file, tmp_path):
    fake = serve(calendars=calendars())
    pages, feeds = tmp_path / "pages", tmp_path / "feeds"
    pass_on(fake, key_file, pages, feeds)
    before = (feeds / "state.json").read_bytes()
    fake.calendars[WORK]["objects"] = {}

    with pytest.raises(PublishError, match="allow-empty-collection"):
        pass_on(fake, key_file, pages, feeds)

    assert (feeds / "state.json").read_bytes() == before


def test_an_empty_listing_is_accepted_when_the_operator_says_so(serve, key_file, tmp_path):
    fake = serve(calendars=calendars())
    pages, feeds = tmp_path / "pages", tmp_path / "feeds"
    pass_on(fake, key_file, pages, feeds)
    fake.calendars[WORK]["objects"] = {}

    run = pass_on(fake, key_file, pages, feeds, allow_empty_collection=True)

    assert run.carried == 1
    assert (pages / "work" / "e2.ics").read_bytes() == STANDUP
    assert (
        ledger(feeds)["pages"]["work/e2.ics"]["absence_reason"] == "provider-supplies-no-tombstone"
    )


def test_the_same_uid_in_two_collections_is_two_pages(serve, key_file, tmp_path):
    fake = serve(
        calendars={
            PERSONAL: {
                "displayname": "Personal",
                "objects": {"e1.ics": {"etag": '"1"', "body": COFFEE}},
            },
            WORK: {
                "displayname": "Work",
                "objects": {"e1.ics": {"etag": '"2"', "body": STANDUP}},
            },
        }
    )
    pages, feeds = tmp_path / "pages", tmp_path / "feeds"

    pass_on(fake, key_file, pages, feeds)

    assert (pages / "personal" / "e1.ics").read_bytes() == COFFEE
    assert (pages / "work" / "e1.ics").read_bytes() == STANDUP
    assert sorted(ledger(feeds)["pages"]) == ["personal/e1.ics", "work/e1.ics"]


def test_the_cli_publishes_nothing_on_a_dry_run(serve, key_file, tmp_path, capsys):
    fake = serve(calendars=calendars())
    pages, feeds = tmp_path / "pages", tmp_path / "feeds"

    status = cli.main(
        [
            "--captured-at",
            NOW,
            "--dry-run",
            "thundermail",
            "--url",
            fake.url,
            "--user",
            USER,
            "--key-file",
            str(key_file),
            "--feed",
            str(feeds),
            "--pages",
            str(pages),
        ]
    )

    report = json.loads(capsys.readouterr().out)
    assert status == 0
    assert (report["dry_run"], report["written"], report["objects"]) == (True, 0, 2)
    assert not (feeds / "state.json").exists()
    assert not pages.exists()


def test_the_cli_refuses_a_vanished_collection_with_exit_3(serve, key_file, tmp_path, capsys):
    fake = serve(calendars=calendars())
    pages, feeds = tmp_path / "pages", tmp_path / "feeds"
    argv = [
        "--captured-at",
        NOW,
        "thundermail",
        "--url",
        fake.url,
        "--user",
        USER,
        "--key-file",
        str(key_file),
        "--feed",
        str(feeds),
        "--pages",
        str(pages),
    ]
    assert cli.main(argv) == 0
    capsys.readouterr()
    before = (feeds / "state.json").read_bytes()
    del fake.calendars[WORK]

    status = cli.main(argv)

    captured = capsys.readouterr()
    assert status == 3
    assert "allow-missing-collection" in captured.err
    assert captured.out == ""
    assert (feeds / "state.json").read_bytes() == before


def test_the_cli_refuses_a_truncated_report_with_exit_3(serve, key_file, tmp_path, capsys):
    fake = serve(calendars=calendars(), truncate=True)

    status = cli.main(
        [
            "thundermail",
            "--url",
            fake.url,
            "--user",
            USER,
            "--key-file",
            str(key_file),
            "--feed",
            str(tmp_path / "feeds"),
        ]
    )

    captured = capsys.readouterr()
    assert status == 3
    assert "507" in captured.err
    assert not (tmp_path / "feeds" / "state.json").exists()


@pytest.mark.parametrize("credential", ["missing", "empty"])
def test_a_bad_credential_is_a_refusal_with_a_message_not_a_traceback(
    serve, tmp_path, capsys, credential
):
    fake = serve(calendars=calendars())
    key_file = tmp_path / "agent-thundermail-app-password"
    if credential == "empty":
        key_file.write_text("\n", encoding="utf-8")

    status = cli.main(
        [
            "thundermail",
            "--url",
            fake.url,
            "--user",
            USER,
            "--key-file",
            str(key_file),
            "--feed",
            str(tmp_path / "feeds"),
        ]
    )

    captured = capsys.readouterr()
    assert status == 3
    assert "credential" in captured.err
    assert "Traceback" not in captured.err
    assert not (tmp_path / "feeds" / "state.json").exists()
