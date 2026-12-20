"""The Sync history adapter: one record set in, one merged page out."""

from __future__ import annotations

import json
from typing import Any

import pytest
from homelab.data_plane.collectors.raw.browsing_sync import collect_browsing_sync
from homelab.data_plane.collectors.raw.cli import main
from homelab.data_plane.collectors.raw.history import HISTORY_PAGE, SOURCE_ID
from homelab.data_plane.collectors.state import FeedState
from homelab.data_plane.errors import ManifestError, PublishError

STAMP = "2026-12-05T06:00:00Z"
VISIT = 1792462439935267  # PRTime: 2026-10-20T02:13:59Z


def envelope(
    url: str = "https://example.com/",
    *,
    title: str | None = "Example",
    visits: tuple[int, ...] = (VISIT,),
    modified: str = "2026-10-20T02:19:43.880000114Z",
    payload_as_object: bool = False,
    ident: str = "-GptG8uX8sG",
) -> dict[str, object]:
    record: dict[str, object] = {
        "histUri": url,
        "id": ident,
        "visits": [{"date": micros, "type": 1} for micros in visits],
    }
    if title is not None:
        record["title"] = title
    data: object = record if payload_as_object else json.dumps(record)
    return {"data": data, "id": ident, "modified": modified, "modified_unix": 0.0}


def page(root) -> list[dict[str, Any]]:
    body = (root / HISTORY_PAGE).read_text(encoding="utf-8")
    return [json.loads(line) for line in body.splitlines() if line.strip()]


def ledger(root) -> dict[str, Any]:
    return json.loads((root / "state.json").read_text(encoding="utf-8"))


def run(root, envelopes, *, captured_at: str = STAMP):
    with FeedState(root, source_id=SOURCE_ID) as state:
        return collect_browsing_sync(envelopes, state, captured_at=captured_at)


def test_a_visit_becomes_a_row_of_the_feed_contract(tmp_path) -> None:
    run(tmp_path, [envelope()])

    assert page(tmp_path) == [
        {
            "host": "example.com",
            "title": "Example",
            "ts": "2026-10-20T02:13:59Z",
            "url": "https://example.com/",
            "visit_count": 1,
        }
    ]
    report = ledger(tmp_path)
    assert report["watermark"] == {"sync_modified": "2026-10-20T02:19:43.880000114Z"}
    assert report["source_id"] == SOURCE_ID


def test_a_payload_printed_as_an_object_is_read_too(tmp_path) -> None:
    run(tmp_path, [envelope(payload_as_object=True)])

    assert [row["url"] for row in page(tmp_path)] == ["https://example.com/"]


def test_a_second_pass_with_the_same_records_adds_nothing(tmp_path) -> None:
    run(tmp_path, [envelope()])
    first = (tmp_path / HISTORY_PAGE).read_bytes()

    run(tmp_path, [envelope()], captured_at="2026-12-05T06:15:00Z")

    assert (tmp_path / HISTORY_PAGE).read_bytes() == first


def test_a_visit_that_falls_out_of_the_window_keeps_the_visit_the_feed_holds(
    tmp_path,
) -> None:
    run(
        tmp_path,
        [
            envelope(
                url="https://old.example/", ident="old000000000", visits=(VISIT - 86_400_000_000,)
            )
        ],
    )
    assert len(page(tmp_path)) == 1

    run(tmp_path, [envelope()], captured_at="2026-12-05T06:15:00Z")

    urls = [row["url"] for row in page(tmp_path)]
    assert urls == ["https://example.com/", "https://old.example/"]


def test_the_same_visit_in_two_records_is_one_row(tmp_path) -> None:
    run(
        tmp_path,
        [
            envelope(visits=(VISIT, VISIT + 1_000_000)),
            envelope(visits=(VISIT,), ident="other0000000"),
        ],
    )

    assert len(page(tmp_path)) == 2


def test_a_title_that_arrives_later_replaces_an_empty_one(tmp_path) -> None:
    run(tmp_path, [envelope(title=None)])
    run(tmp_path, [envelope(title="Example")], captured_at="2026-12-05T06:15:00Z")

    assert page(tmp_path)[0]["title"] == "Example"


def test_a_page_the_ledger_names_but_cannot_verify_is_refused(tmp_path) -> None:
    # A truncated page is damage, not absence: the provider only carries a
    # window, so a pass that treated the damage as "nothing held" would rewrite
    # the page with the window and lose every visit that fell out of it.
    run(tmp_path, [envelope()])
    held = (tmp_path / HISTORY_PAGE).read_bytes()
    (tmp_path / HISTORY_PAGE).write_bytes(held[:-5])

    with pytest.raises(ManifestError):
        run(
            tmp_path,
            [envelope(url="https://two.example/", ident="two000000000")],
            captured_at="2026-12-05T06:15:00Z",
        )

    assert (tmp_path / HISTORY_PAGE).read_bytes() == held[:-5]


def test_the_watermark_is_the_newest_modified_instant_not_the_longest_string(
    tmp_path,
) -> None:
    # RFC 3339 with nanoseconds drops trailing zeros, so a string comparison
    # ranks ":43.9Z" above ":43.900001Z" -- the later instant -- because "Z"
    # sorts above "0". The watermark would then move backwards.
    run(
        tmp_path,
        [
            envelope(modified="2026-10-20T02:19:43.9Z"),
            envelope(
                url="https://two.example/",
                ident="two000000000",
                modified="2026-10-20T02:19:43.900001Z",
            ),
        ],
    )

    assert ledger(tmp_path)["watermark"] == {"sync_modified": "2026-10-20T02:19:43.900001Z"}


def test_the_details_name_the_provider_and_count_the_window(tmp_path) -> None:
    run(tmp_path, [envelope(), envelope(url="https://two.example/", ident="two000000000")])

    details = ledger(tmp_path)["pages"][HISTORY_PAGE]["metadata"]
    assert details["origin"] == "mozilla-sync"
    assert details["records"] == 2
    assert details["visits"] == 2
    assert details["urls"] == 2
    assert details["captured_at"] == STAMP


def test_a_tombstone_is_skipped_and_counted(tmp_path) -> None:
    # The account marks a deleted entry ``{"deleted": true}`` and keeps the
    # record: it carries no URL, no title and no visits. The feed never
    # tombstones (a visit that stops being enumerated keeps its bytes), so the
    # record is skipped -- refusing it would stop the whole pass for days.
    run(
        tmp_path,
        [
            envelope(),
            {"data": {"deleted": True}, "id": "tombstone000", "modified": "2026-10-20T02:19:44Z"},
            {
                "data": json.dumps({"deleted": True, "id": "tombstone001"}),
                "id": "tombstone001",
                "modified": "2026-10-20T02:19:45Z",
            },
        ],
    )

    assert [row["url"] for row in page(tmp_path)] == ["https://example.com/"]
    details = ledger(tmp_path)["pages"][HISTORY_PAGE]["metadata"]
    assert details["records"] == 3
    assert details["deleted_records"] == 2
    # The watermark still moves past a tombstone: the account's clock advanced.
    assert ledger(tmp_path)["watermark"] == {"sync_modified": "2026-10-20T02:19:45Z"}


def test_a_record_with_no_usable_visit_is_refused(tmp_path) -> None:
    with pytest.raises(PublishError):
        run(tmp_path, [envelope(visits=())])


def test_a_record_whose_data_is_not_json_is_refused(tmp_path) -> None:
    broken = envelope()
    broken["data"] = "not json"

    with pytest.raises(PublishError):
        run(tmp_path, [broken])


def test_a_visit_without_a_date_is_refused(tmp_path) -> None:
    record = {"histUri": "https://example.com/", "id": "x", "visits": [{"type": 1}]}

    with pytest.raises(PublishError):
        run(tmp_path, [{"data": record, "id": "x", "modified": "2026-10-20T02:19:43Z"}])


def test_the_command_line_reads_the_file_ffsclient_writes(tmp_path) -> None:
    records = tmp_path / "records.json"
    records.write_text(json.dumps([envelope()]), encoding="utf-8")
    feed_dir = tmp_path / "feed"

    status = main(
        [
            "--captured-at",
            STAMP,
            "browsing-sync",
            "--records",
            str(records),
            "--feed",
            str(feed_dir),
        ]
    )

    assert status == 0
    assert [row["url"] for row in page(feed_dir)] == ["https://example.com/"]
    assert ledger(feed_dir)["watermark"] == {"sync_modified": "2026-10-20T02:19:43.880000114Z"}


def test_the_command_line_refuses_a_file_that_is_not_a_list(tmp_path) -> None:
    records = tmp_path / "records.json"
    records.write_text('{"not": "a list"}', encoding="utf-8")

    status = main(["browsing-sync", "--records", str(records), "--feed", str(tmp_path / "feed")])

    assert status != 0
    assert not (tmp_path / "feed" / HISTORY_PAGE).exists()
