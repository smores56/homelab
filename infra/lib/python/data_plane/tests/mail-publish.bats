#!/usr/bin/env bats
# bats file_tags=mail
# The agent's mail, where its own shell can read it (SDLC #995, SDLC #1209).
#
# A feed is the only copy: the stream writes the provider's bytes as one `.eml`
# per message, in a tree a shell walks in time order, and one `state.json` per
# folder that names every message, the run and the watermark.
# There is no replica beside it and no publisher after it -- what the collector
# commits is what the agent reads.
#
# Behavioral for everything that only needs a filesystem: the feed is built by
# the stream's own pass over a scripted mailbox, so the layout the assertions
# walk is the layout the host produces. The mount namespace it runs in on
# smortress is asserted statically, not reproduced here.
load ../../../../../tests/helpers

unit=units/materia/state/components/agent/agent-mail-stream.service

# The suites import from infra/lib/python/ the way the collector containers do.
export PYTHONPATH="$repo_root/infra/lib/python${PYTHONPATH:+:$PYTHONPATH}"
export PYTHONDONTWRITEBYTECODE=1

setup_file() {
    # A scripted mailbox with the two shapes a real one has -- an RFC 2047
    # subject and a message whose body names a charset that is not UTF-8 -- in
    # two folders, so the feed is more than one ledger.
    cat >"$BATS_FILE_TMPDIR/mailfixture.py" <<'PY'
import sys
from pathlib import Path

sys.path.insert(0, "infra/lib/python")
from data_plane.collectors.stream.imap import Mailbox, collect_mailbox

MESSAGES = {
    ("INBOX", "3"): (
        b"From: Alice <alice@example.com>\r\n"
        b"To: me@example.com\r\n"
        b"Subject: =?ISO-8859-1?Q?Caf=E9_au_lait?=\r\n"
        b"Date: Tue, 03 Jun 2025 10:00:00 +0200\r\n"
        b"Message-ID: <one@example.com>\r\n"
        b"\r\n"
        b"first body\r\n"
    ),
    ("INBOX", "11"): (
        b"From: Ren\xe9 <rene@example.com>\r\n"
        b"To: me@example.com\r\n"
        b"Subject: =?iso-8859-1?B?Q2Fm6Q==?=\r\n"
        b"Date: Tue, 03 Jun 2025 12:00:00 +0000\r\n"
        b"Content-Type: text/plain; charset=iso-8859-1\r\n"
        b"Content-Transfer-Encoding: 8bit\r\n"
        b"Message-ID: <two@example.com>\r\n"
        b"\r\n"
        b"caf\xe9 au lait\r\n"
    ),
    ("Archive", "7"): (
        b"From: Bob <bob@example.com>\r\n"
        b"To: them@example.com\r\n"
        b"Subject: Sent message\r\n"
        b"Date: Wed, 04 Jun 2025 08:00:00 +0000\r\n"
        b"Message-ID: <five@example.com>\r\n"
        b"\r\n"
        b"fifth body\r\n"
    ),
}


class Stub(Mailbox):
    """One folder selected at a time, exactly as the bridge answers.

    ``drop`` is a message the provider expunged: the folder still lists the
    others, so the pass reads the absence as deletion evidence.
    """

    def __init__(self, drop=None):
        self._selected = None
        self._drop = drop

    def folders(self):
        return ["INBOX", "Archive"]

    def select(self, folder):
        self._selected = folder
        return 7

    def listed(self):
        return [
            uid
            for folder, uid in sorted(MESSAGES)
            if folder == self._selected and (folder, uid) != self._drop
        ]

    def uid_search_all(self):
        return self.listed()

    def uid_fetch(self, uid):
        return MESSAGES[(self._selected, uid)]

    def uid_flags(self):
        return {uid: ("\\Seen",) for uid in self.listed()}

    def close(self):
        pass


def collect(root, drop=None, stamp="2025-06-06T00:00:00+00:00"):
    return collect_mailbox(Stub(drop), Path(root), stamp)
PY
    python3 - "$BATS_FILE_TMPDIR/feed" <<'PY'
import sys

sys.path.insert(0, sys.argv[1].rsplit("/", 1)[0])
from mailfixture import collect

collect(sys.argv[1])
PY
}

@test "the feed is a time-ordered tree with one .eml per message" {
    run python3 - "$BATS_FILE_TMPDIR/feed" <<'PY'
import sys
from pathlib import Path

feed = Path(sys.argv[1])
pages = sorted(path.relative_to(feed).as_posix() for path in feed.rglob("*.eml"))
# One file per message, named by the message's own UTC date and its bytes: a
# shell reads the tree in time order without opening a page, and the name does
# not move when the provider re-files the message.
assert [name.split("/")[0] for name in pages] == ["2025", "2025", "2025"], pages
assert [name.split("/")[1].split("-")[0] for name in pages] == [
    "20250603T080000Z",
    "20250603T120000Z",
    "20250604T080000Z",
], pages
# Nothing else is in the tree: no replica and no second copy of a message. The
# two files beside the folder ledgers are the mailbox's, not a folder's -- its
# document and the bounded newest-messages index (SDLC #1227).
assert sorted(path.name for path in feed.iterdir()) == [
    ".pass.lock", "2025", "Archive", "INBOX", "recent.jsonl", "state.json"
], sorted(path.name for path in feed.iterdir())
for folder in ("Archive", "INBOX"):
    names = sorted(path.name for path in (feed / folder).iterdir())
    assert names == [".pass.lock", "state.json"], names
PY
    assert_success
}

@test "every message is the provider's own bytes, unmodified" {
    run python3 - "$BATS_FILE_TMPDIR/feed" <<'PY'
import json
import sys
from pathlib import Path

feed = Path(sys.argv[1])
ledger = json.loads((feed / "INBOX/state.json").read_text(encoding="utf-8"))
raw = (feed / ledger["pages"]["11"]["address"]).read_bytes()
# A feed is not a re-encoding: the body keeps the charset it declared and the
# subject keeps its RFC 2047 encoding, so a reader decodes what the sender sent.
assert b"caf\xe9 au lait\r\n" in raw, raw
assert b"=?iso-8859-1?B?Q2Fm6Q==?=" in raw, raw
PY
}

@test "the ledger names the run, the counts and the folder's watermark" {
    run python3 - "$BATS_FILE_TMPDIR/feed" <<'PY'
import json
import sys
from pathlib import Path

feed = Path(sys.argv[1])
state = json.loads((feed / "INBOX/state.json").read_text(encoding="utf-8"))
assert state["source_id"] == "thundermail.mail", state
assert state["run_at"] == "2025-06-06T00:00:00+00:00", state
assert state["watermark"] == {"uidvalidity": 7, "uid": 11}, state["watermark"]
assert state["counts"] == {"objects": 2, "written": 2, "carried": 0, "deleted": 0}, state
assert sorted(state["pages"]) == ["11", "3"], sorted(state["pages"])
entry = state["pages"]["11"]
assert entry["present"] is True and entry["absent_since"] is None, entry
assert entry["metadata"]["key"] == "11", entry
assert entry["metadata"]["message_id"] == "<two@example.com>", entry
assert entry["size"] == (feed / entry["address"]).stat().st_size, entry
# The folder is the ledger's, not every page's (SDLC #1226).
assert "folder" not in entry["metadata"], entry
PY
    assert_success
}

@test "a second pass over an unchanged mailbox moves nothing but the run" {
    cp -a "$BATS_FILE_TMPDIR/feed" "$BATS_TEST_TMPDIR/feed"
    run python3 - "$BATS_TEST_TMPDIR/feed" "$BATS_FILE_TMPDIR" <<'PY'
import json
import sys
from pathlib import Path

sys.path.insert(0, sys.argv[2])
from mailfixture import collect

feed = Path(sys.argv[1])
before = {path: path.read_bytes() for path in sorted(feed.rglob("*.eml"))}
ledgers = {
    folder: json.loads((feed / folder / "state.json").read_text(encoding="utf-8"))
    for folder in ("Archive", "INBOX")
}

collect(feed, stamp="2025-06-06T01:00:00+00:00")

assert {path: path.read_bytes() for path in sorted(feed.rglob("*.eml"))} == before
for folder, document in ledgers.items():
    after = json.loads((feed / folder / "state.json").read_text(encoding="utf-8"))
    assert after.pop("run_at") == "2025-06-06T01:00:00+00:00", after
    document.pop("run_at")
    assert after == document, (after, document)
PY
}

@test "an expunged message is tombstoned and yields its blob to the mailbox pass" {
    cp -a "$BATS_FILE_TMPDIR/feed" "$BATS_TEST_TMPDIR/feed"
    run python3 - "$BATS_TEST_TMPDIR/feed" "$BATS_FILE_TMPDIR" <<'PY'
import json
import sys
from pathlib import Path

sys.path.insert(0, sys.argv[2])
from mailfixture import collect

feed = Path(sys.argv[1])
run = collect(feed, drop=("INBOX", "3"), stamp="2025-06-07T00:00:00+00:00")

state = json.loads((feed / "INBOX/state.json").read_text(encoding="utf-8"))
assert state["pages"]["3"]["present"] is False, state["pages"]["3"]
assert state["pages"]["3"]["absence_reason"] == "provider expunge", state
# The blob is no longer this ledger's to delete: another folder may name it, so
# the row drops the address and the mailbox pass reclaims it once no ledger does.
assert state["pages"]["3"]["address"] is None, state["pages"]["3"]
assert len(list(feed.rglob("*.eml"))) == 2, sorted(p.name for p in feed.rglob("*.eml"))
assert state["counts"] == {"objects": 1, "written": 0, "carried": 0, "deleted": 1}, state
# The folder that did not change still describes the same message.
archive = json.loads((feed / "Archive/state.json").read_text(encoding="utf-8"))
assert (feed / archive["pages"]["7"]["address"]).is_file()
assert run.deleted == 1, run
PY
}

@test "an unbroken pass leaves no temporary file behind" {
    run find "$BATS_FILE_TMPDIR/feed" -type f \
        ! -name '*.eml' ! -name state.json ! -name recent.jsonl ! -name .pass.lock
    assert_output ""
}

@test "the unit mounts the feed and page datasets and roots the stream in both" {
    grep -qF -- '--volume /var/lib/state/agent/feeds:/feeds:z' "$unit" &&
        grep -qF -- '--volume /srv/email:/pages:z' "$unit" &&
        grep -qF -- '-m data_plane.collectors.stream --root /feeds/mail --pages-root /pages' "$unit" &&
        assert_equal "$(grep -cE '^ExecStart=' "$unit")" 1 &&
        ! grep -qF 'sources/mail' "$unit"
}

@test "the feed waits for the dataset it writes" {
    # One state root, one probe: T3 gives every state/* key the `state` instance.
    grep -qE '^Requires=.*zfs-ready@state\.service' "$unit" &&
        grep -qE '^After=.*zfs-ready@state\.service' "$unit"
}

@test "there is no publisher left beside the feed" {
    [[ ! -e infra/lib/python/data_plane/collectors/raw/publish_mail.py ]] &&
        ! grep -rqF --exclude-dir=tests 'publish_mail' infra/lib/python/data_plane/ units/materia/state/
}

@test "the unit runs the image's own package with the collectors' hardening" {
    assert_equal "$(grep -cE '^ExecStart=' "$unit")" 1
    grep -qF -- '--env PYTHONPATH=/usr/lib/data-plane/python:/usr/lib/data-plane' "$unit" &&
        grep -qF -- '--user 1000:1000' "$unit" &&
        grep -qF -- '--cap-drop=all' "$unit"
}
