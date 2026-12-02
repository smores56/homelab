#!/usr/bin/env bats
# bats file_tags=stream
# What one mail pass writes, and what it refuses to re-read (SDLC #983
# follow-up, SDLC #1209).
#
# On 2026-11-27 a post-reboot pass asked the Tuta bridge for Archive before it
# was serving, got an empty listing for a folder holding 73,517 messages, read
# that as 73,517 provider expunges, and tombstoned the tree. 5 GB of mail became
# 52 MB until a later pass re-fetched it.
#
# Two rules these tests pin. An empty listing for a folder the feed holds
# messages for is a refusal, not an expunge: an operator can still record one.
# And a UIDVALIDITY that moved is a refusal too, because every UID was
# renumbered and re-reading the mailbox would record a mass deletion that never
# happened -- the ledger keeps the epoch precisely so a pass can refuse instead.

load ../helpers

setup() {
    export PYTHONPATH="$repo_root/lib/python${PYTHONPATH:+:$PYTHONPATH}"
    export PYTHONDONTWRITEBYTECODE=1
    # The directory the collector is handed: `feeds/mail`. It does not exist.
    root=$BATS_TEST_TMPDIR/feeds/mail
}

# A provider-shaped mailbox with no IMAP under it, which is the seam
# collect_mailbox is written against. `fetched` counts the bodies it served, so a
# pass that re-downloads a steady mailbox is visible as a number.
stub_module() {
    cat <<'PY'
from data_plane.collectors.stream.imap import Mailbox


class Stub(Mailbox):
    def __init__(self, uids, epoch=7, flags=None):
        self.uids = list(uids)
        self.epoch = epoch
        self.flags = flags
        self.fetched = 0

    def folders(self):
        return ["Archive"]

    def select(self, folder):
        return self.epoch

    def uid_search_all(self):
        return list(self.uids)

    def uid_fetch(self, uid):
        self.fetched += 1
        return f"From: someone\r\nSubject: {uid}\r\n\r\nbody {uid}\r\n".encode()

    def uid_flags(self):
        return self.flags or {uid: ("\\Seen",) for uid in self.uids}

    def close(self):
        pass


def seed(root, uids):
    from data_plane.collectors.stream import imap

    return imap.collect_mailbox(Stub(uids), root, "2026-11-27T00:00:00+00:00")


def live(root, folder="Archive"):
    import json

    from data_plane.collectors.state import FeedState

    state = FeedState(root / imap_folder(folder), read_only=True)
    try:
        return len(state.live_rows())
    finally:
        state.close()


def imap_folder(folder):
    from data_plane.collectors.stream import imap

    return imap.folder_key(folder)
PY
}

@test "a folder that lists nothing refuses instead of tombstoning the mailbox" {
    stub_module >"$BATS_TEST_TMPDIR/stub.py"
    run python3 - "$root" "$BATS_TEST_TMPDIR/stub.py" <<'PY'
import sys
from pathlib import Path

root, stub = Path(sys.argv[1]), sys.argv[2]
sys.path.insert(0, stub.rsplit("/", 1)[0])
from stub import Stub, live, seed
from data_plane.collectors.stream import imap
from data_plane.errors import PublishError

seed(root, ["1", "2", "3"])
assert live(root) == 3, live(root)

try:
    imap.collect_mailbox(Stub([]), root, "2026-11-27T01:00:00+00:00")
except PublishError as error:
    text = str(error)
    assert "Archive" in text, text
    assert "3 messages" in text, text
    assert "--allow-empty-folder" in text, text
else:
    raise AssertionError("an empty listing was accepted as an expunge")

# Refused, so nothing was committed: the feed is exactly as it was.
assert live(root) == 3, live(root)
print("refused")
PY
    assert_success
    assert_contains "$output" refused
}

@test "an operator can record a folder that really was emptied" {
    stub_module >"$BATS_TEST_TMPDIR/stub.py"
    run python3 - "$root" "$BATS_TEST_TMPDIR/stub.py" <<'PY'
import sys
from pathlib import Path

root, stub = Path(sys.argv[1]), sys.argv[2]
sys.path.insert(0, stub.rsplit("/", 1)[0])
from stub import Stub, live, seed
from data_plane.collectors.stream import imap

seed(root, ["1", "2", "3"])

run = imap.collect_mailbox(
    Stub([]),
    root,
    "2026-11-27T01:00:00+00:00",
    allow_empty_folders=frozenset({"Archive"}),
)

assert run.deleted == 3, run
assert live(root) == 0, live(root)
print("recorded")
PY
    assert_success
    assert_contains "$output" recorded
}

@test "a folder that shrank is still an expunge" {
    stub_module >"$BATS_TEST_TMPDIR/stub.py"
    run python3 - "$root" "$BATS_TEST_TMPDIR/stub.py" <<'PY'
import sys
from pathlib import Path

root, stub = Path(sys.argv[1]), sys.argv[2]
sys.path.insert(0, stub.rsplit("/", 1)[0])
from stub import Stub, live, seed
from data_plane.collectors.stream import imap

seed(root, ["1", "2", "3"])
run = imap.collect_mailbox(Stub(["1", "2"]), root, "2026-11-27T01:00:00+00:00")

assert run.deleted == 1, run
assert live(root) == 2, live(root)
print("pruned")
PY
    assert_success
    assert_contains "$output" pruned
}

@test "one pass writes the feed: a page per message and a ledger naming the epoch" {
    stub_module >"$BATS_TEST_TMPDIR/stub.py"
    run python3 - "$root" "$BATS_TEST_TMPDIR/stub.py" <<'PY'
import json
import sys
from pathlib import Path

root, stub = Path(sys.argv[1]), sys.argv[2]
sys.path.insert(0, stub.rsplit("/", 1)[0])
from stub import Stub, seed
from data_plane.collectors.stream import imap

# The directory does not exist before the first pass: reading it first would be
# reading a feed nobody has written.
assert not root.exists(), root
seed(root, ["2", "3", "10"])

feed = root / imap.folder_key("Archive")
pages = sorted(path.relative_to(feed).as_posix() for path in feed.rglob("*.eml"))
assert pages == ["cur/10.eml", "cur/2.eml", "cur/3.eml"], pages
assert (feed / "cur/10.eml").read_bytes().endswith(b"body 10\r\n")

ledger = json.loads((feed / "state.json").read_text(encoding="utf-8"))
assert ledger["source_id"] == "tuta.mail", ledger
assert ledger["watermark"] == {"uidvalidity": 7, "uid": 10}, ledger["watermark"]
assert ledger["counts"] == {"objects": 3, "written": 3, "carried": 0, "deleted": 0}, ledger
assert ledger["run_at"] == "2026-11-27T00:00:00+00:00", ledger
assert ledger["pages"]["cur/10.eml"]["present"] is True
assert ledger["pages"]["cur/10.eml"]["metadata"]["key"] == "10"
# A page the ledger names is the page the message is: nothing else is written.
assert sorted(path.name for path in feed.iterdir()) == [".pass.lock", "cur", "state.json"]
print("written")
PY
    assert_success
    assert_contains "$output" written
}

@test "a steady pass re-fetches nothing and moves no page" {
    stub_module >"$BATS_TEST_TMPDIR/stub.py"
    run python3 - "$root" "$BATS_TEST_TMPDIR/stub.py" <<'PY'
import sys
from pathlib import Path

root, stub = Path(sys.argv[1]), sys.argv[2]
sys.path.insert(0, stub.rsplit("/", 1)[0])
from stub import Stub, seed
from data_plane.collectors.stream import imap

seed(root, ["1", "2", "3"])

stub_mailbox = Stub(["1", "2", "3"])
run = imap.collect_mailbox(stub_mailbox, root, "2026-11-27T02:00:00+00:00")

# Every message was enlisted and every body was already in the feed: the ledger
# is the record, so a pass over a steady mailbox is metadata only.
assert stub_mailbox.fetched == 0, stub_mailbox.fetched
assert (run.objects, run.written, run.deleted) == (3, 0, 0), run
print("carried")
PY
    assert_success
    assert_contains "$output" carried
}

@test "a flag change is a metadata update, not a re-download" {
    stub_module >"$BATS_TEST_TMPDIR/stub.py"
    run python3 - "$root" "$BATS_TEST_TMPDIR/stub.py" <<'PY'
import json
import sys
from pathlib import Path

root, stub = Path(sys.argv[1]), sys.argv[2]
sys.path.insert(0, stub.rsplit("/", 1)[0])
from stub import Stub, seed
from data_plane.collectors.stream import imap

seed(root, ["1", "2"])

stub_mailbox = Stub(["1", "2"], flags={"1": ("\\Seen", "\\Flagged"), "2": ()})
imap.collect_mailbox(stub_mailbox, root, "2026-11-27T02:00:00+00:00")

assert stub_mailbox.fetched == 0, stub_mailbox.fetched
ledger = json.loads(
    (root / imap.folder_key("Archive") / "state.json").read_text(encoding="utf-8")
)
flags = ledger["pages"]["cur/1.eml"]["metadata"]["flags"]
# Flags are recorded sorted and deduplicated, so reading a message is visible
# without a re-fetch.
assert flags == ["\\Flagged", "\\Seen"], flags
assert ledger["pages"]["cur/2.eml"]["metadata"]["flags"] == [], ledger
# The bytes did not move, so the ledger still names the page it named before.
assert ledger["pages"]["cur/1.eml"]["sha256"], ledger
print("flagged")
PY
    assert_success
    assert_contains "$output" flagged
}

@test "a UIDVALIDITY change raises instead of re-reading the mailbox" {
    stub_module >"$BATS_TEST_TMPDIR/stub.py"
    run python3 - "$root" "$BATS_TEST_TMPDIR/stub.py" <<'PY'
import sys
from pathlib import Path

root, stub = Path(sys.argv[1]), sys.argv[2]
sys.path.insert(0, stub.rsplit("/", 1)[0])
from stub import Stub, live, seed
from data_plane.collectors.stream import imap
from data_plane.errors import EpochError

seed(root, ["1", "2", "3"])

# A mailbox that was rebuilt: same folder, same messages, every UID renumbered.
stub_mailbox = Stub(["41"], epoch=8)
try:
    imap.collect_mailbox(stub_mailbox, root, "2026-11-27T02:00:00+00:00")
except EpochError as error:
    text = str(error)
    assert "7 -> 8" in text, text
    assert "new epoch" in text, text
else:
    raise AssertionError("a changed UIDVALIDITY was published as an expunge")

# Refused before a single body was fetched, and the feed still holds the old epoch.
assert stub_mailbox.fetched == 0, stub_mailbox.fetched
assert live(root) == 3, live(root)
print("raised")
PY
    assert_success
    assert_contains "$output" raised
}

@test "the stream takes the escape hatch from its command line" {
    run python3 - <<'PY'
from data_plane.collectors.stream import imap

base = [
    "--host", "h", "--user", "u", "--password-file", "/dev/null",
    "--ca-file", "/dev/null", "--root", "/tmp/none",
]
args = imap._parser().parse_args(base)
assert args.allow_empty_folder == [], args
args = imap._parser().parse_args(base + ["--allow-empty-folder", "Archive"])
assert args.allow_empty_folder == ["Archive"], args
print("flag")
PY
    assert_success
    assert_contains "$output" flag
}
