# The agent's data plane: which tree an agent reads

Two deployments read their datasets through the mounts below: the personal agent
(`agent-local`) sees them under `/opt/data` and `/srv/…`, and the general agent
(`agent-general`) mounts only `/srv/git` and `/srv/books`. Nothing is copied into
the agent's own tree. A source that is a file is mounted where it already lives; a
source that has no file — Tuta mail and calendar, SimpleFIN, Brave — is written
once, by its collector, into a feed. Every mount below is read-only except
`todos/` and `notes/`, which are the only two directories an agent writes.

## What an agent reads

| Source | Personal agent | What it is |
| --- | --- | --- |
| files | `/srv/files` | the Syncthing tree: `todos/` and `notes/` writable, `vault/` read-only |
| photos | `/srv/photos` | the photo library, its own Restic unit |
| music | `/srv/music` | the music library, its own Restic unit |
| calendar | `/opt/data/calendar/` | `events/<uid>.ics` — one VEVENT per file, no expansion; its ledger is under `/opt/data/feeds/calendar/` |
| finance | `/opt/data/feeds/finance/` | one page per record — `accounts/<id>.json`, `transactions/<account>/<id>.json`, `connections/<id>.json` — and `state.json` |
| brave | `/opt/data/feeds/brave/` | `history.jsonl`, one JSON line per visit, newest first, and `state.json` |
| browsing | `/opt/data/feeds/browsing/` | `history.jsonl`, one JSON line per visit, newest first, and `state.json`; Waterfox, synced from the Mozilla account |
| mail | `/opt/data/email/` | one directory per provider folder of `<uid>.eml` pages; its ledger and `recent.jsonl` are under `/opt/data/feeds/mail/` |

Every path a page file names is relative to its page tree, never the collector's
own mount: `/var/srv/email` is the dataset behind `/opt/data/email`, `/var/srv/calendar`
behind `/opt/data/calendar`, and the mail and calendar ledgers stay in
`/var/lib/agent/feeds` behind `/opt/data/feeds`. A reader joins a page path to the
tree it has.

These feeds are the only copy of their source: a page a collector stops
enumerating keeps its bytes and is marked absent in the feed's `state.json` with a
reason, so "the provider did not mention it" is never read as "it is gone". No
`/opt/data/sources/` tree exists beside them: the views that used to sit there were
the same data twice, the collectors that wrote them are deleted, and no unit mounts
a path under it. There is no `replica/` tree either — a file source is read where
it lives and an API source is read from its feed, so nothing is collected twice.

## A feed's `state.json` is its change channel

A feed's `state.json` is written last and replaced whole, so its presence is the
promise that the pages beside it are all there and its mtime is when the last
pass finished. Poll that file to tell "nothing changed" from "the collector has
been failing"; each one records the run time, the object counts and the
provider's own watermark (mail `UIDVALIDITY` and highest UID, the calendar sync
cursor, the finance window, the Brave rowid). There is no changelog: a delta is
the feed read twice.

`/opt/data/watch/changes.jsonl` is not that channel and never covers a feed. It
is inotify over the file trees an agent reads and may also edit (`/srv/files`),
written by `smortress-source-watch.service`: one record per change, `rescan`
where the watcher may have missed an edit, and a `seq` that never rewinds. Read
it by name on each turn — a trim replaces the inode — and a feed is current
because its `state.json` says so, not because this file was silent.

## Mail: the mailbox document, a folder ledger, and the index

Mail is one feed per provider folder, and three files answer three different
questions.

`feeds/mail/state.json` — **the mailbox document**, one small file for the whole
mailbox:

```json
{"run_at": "2026-12-01T04:00:00+00:00", "ok": true,
 "folders": {"Archive": {"uidvalidity": 1, "uid": 73521, "objects": 73517, "run_at": "2026-12-01T04:00:00+00:00"}},
 "absent_folders": {}}
```

`run_at` is when the last pass reached the end of the folder loop, and a folder
whose own `run_at` is newer than the top-level one is a pass that died mid-loop:
that asymmetry, not a flag, is the partial-pass signal. `ok` is false while any
folder is recorded absent — the pass finished, the mailbox it describes is not
whole — and `absent_folders` names the day each absence was first recorded and
why. This is the file to poll for "is the mailbox current".

`feeds/mail/‹folder›/state.json` — **a folder ledger**, collector bookkeeping and
never a change channel: one entry per page (its `sha256`, its `size`, whether it
is `present`, and the `absence_reason` for a page the provider expunged), the
pass's `counts`, and the `watermark` — `uidvalidity` and highest `uid`. The
largest folder's is about 29 MB and is rewritten whole on every pass. Read the
mailbox document instead; open a ledger only to ask whether one page's bytes are
what the collector recorded, and never to diff the mailbox.

`feeds/mail/recent.jsonl` — **the newest messages**, one JSON object per line,
newest first, and the file to grep for "what arrived today":

```json
{"date": "2026-12-01T03:58:11Z", "from": "Someone <someone@example.test>", "mailbox": "Archive", "path": "Archive/cur/73521.eml", "size": 8412, "subject": "the thing", "to": "me@example.test"}
```

`mailbox` is the provider's folder name, `path` is relative to
`/opt/data/email/`, `date` is ISO 8601 UTC read from the message's own `Date`
header (empty for a message that dates itself nowhere; then the capture time
orders it), and the window is the newest 5000 messages across every folder: a
message absent from this file is outside the window, not gone from the mailbox.
The file is written by every pass from the ledgers the pass already loaded, so a
steady pass reads no page to write it. It covers the folders the provider listed
on that pass: a folder the mailbox document records absent keeps its pages and
contributes nothing to the index until the provider lists it again.

## `folder_key`: a directory name is not always the provider's folder name

IMAP folders nest (`Archive/2024`) and a Tuta folder may carry a colon
(`Tuta: Sent`). Neither `/` nor `:` can be a path component here — a `/` would
nest one feed inside another's tree — and `%` is the escape character, so a name
containing any of `/`, `:`, `%` is percent-encoded whole behind a leading `%`,
which no plain folder name can start with. A flat name keeps the directory it
always had:

| provider folder | directory under `email/` |
| --- | --- |
| `Archive` | `Archive` |
| `Archive/2024` | `%Archive%2F2024` |
| `Tuta: Sent` | `%Tuta%3A%20Sent` |
| `100%` | `%100%25` |

The rule lives in `folder_key` and its inverse `folder_of`
(`lib/python/data_plane/collectors/stream/imap.py`). Do not decode a directory
name by hand to learn the folder: the mailbox document's `folders` keys and
`recent.jsonl`'s `mailbox` field carry the provider's name, and a leading `%` is
the only thing a plain folder can never have.
