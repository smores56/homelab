# The agent's data plane: which tree an agent reads

The personal agent (`agent-local`) reads its datasets through the mounts below
under `/opt/data` and `/srv/…`. Nothing is copied into the agent's own tree. A source that is a file is mounted where it already lives; a
source that has no file — Thundermail mail and calendar, SimpleFIN, the browsing
history — is written
once, by its collector, into a feed. Every mount below is read-only except
`todos/` and `notes/`, which are the only two directories an agent writes.

## What an agent reads

| Source | Personal agent | What it is |
| --- | --- | --- |
| files | `/srv/files` | the Syncthing tree: `todos/` and `notes/` writable, `vault/` read-only |
| photos | `/srv/photos` | the photo library, its own Restic unit |
| music | `/srv/music` | the music library, its own Restic unit |
| calendar | `/opt/data/calendar/` | one directory per calendar collection, `<collection>/<uid>.ics` — one VEVENT per file, no expansion; its ledger is under `/opt/data/feeds/calendar/` |
| finance | `/opt/data/feeds/finance/` | one page per record — `accounts/<id>.json`, `transactions/<account>/<id>.json`, `connections/<id>.json` — and `state.json` |
| browsing | `/opt/data/feeds/browsing/` | `history.jsonl`, one JSON line per visit, newest first, and `state.json`; the Mozilla account's Sync history, read by `ffsclient` |
| mail | `/opt/data/email/` | one file per message at `<YYYY>/<YYYYMMDDTHHMMSSZ>-<digest>.eml`, named by the message's own UTC date and its bytes, so a shell reads the tree in time order; the folder ledgers and `recent.jsonl` are under `/opt/data/feeds/mail/` |

Every path a page file names is relative to its page tree, never the collector's
own mount: `/var/srv/email` is the directory behind `/opt/data/email`, `/var/srv/calendar`
behind `/opt/data/calendar`, and the mail and calendar ledgers stay in
`/var/lib/state/agent/feeds` behind `/opt/data/feeds`. A reader joins a page path to the
tree it has.

These feeds are the only copy of their source: a page a collector stops
enumerating keeps its bytes and is marked absent in the feed's `state.json` with a
reason, so "the provider did not mention it" is never read as "it is gone". No
`/opt/data/sources/` tree exists beside them: the views that used to sit there were
the same data twice, the collectors that wrote them are deleted, and no unit mounts
a path under it. There is no `replica/` tree either — a file source is read where
it lives and an API source is read from its feed, so nothing is collected twice.

## Typed tools and the only web path

The personal assistant (`agent-local`) reaches managed operations through one
remote MCP server named `gateway` at `http://10.89.75.2:18011/mcp` on the sealed
`agent-gateway.network` bridge. The `agentgateway` broker federates the curated
Immich album/asset surface (no asset deletion) and Fastmail mail-folder
management through the secret-free-at-rest `agent-jmap` adapter, whose session
discovery is pinned to `https://api.fastmail.com` and whose later requests stay
on the validated session-selected regional `api.fastmail.com` origin; the broker
is the only container holding the Immich key and Fastmail API token and has no
default route. Fixed-listener nftables guards loaded with the gateway and
proxy network units drop host-originated and non-assistant routed traffic to the
broker and egress proxy ports, leaving only the assistant's fixed addresses
able to open them. The assistant's built-in `websearch` (TinyFish provider) is
the only web path: its directly injected `TINYFISH_API_KEY` reaches only the
TLS-SNI-pinned `agent.tinyfish.ai:443` CONNECT allowlist on the secret-free
`agentgateway-egress` proxy at `10.89.78.2:18012`; `webfetch` remains denied
and `curl`, `wget` and arbitrary fetches are forbidden by the assistant
instructions, while the sealed bridges have no default route so only that
pinned tunnel is reachable. Typed tools do not replace the read paths above:
`/srv` files, feeds and mail/calendar pages remain the source for library and
mailbox content, and the local `read`, `grep` and `glob` tools read them.

The coding agent (`agent-coding`) has a separate `agent-tools` remote MCP server
on `http://10.89.79.2:18014/mcp` on smortress and
`https://agent-tools.stonecat-jazz.ts.net/mcp` on smorespro. Its broker
`agentgateway-agents` holds `agent-coding-github-token` and
`agent-tinyfish-api-key` in 0400 mounts and publishes only the reviewed GitHub
repository/file/branch/pull-request/issue tools plus TinyFish `search`;
`agentgateway-agents-egress` is the secret-free adapter at `10.89.80.3:18016`
and `10.89.80.3:18017` that forwards exact `/mcp` requests to
`api.githubcopilot.com` and `agent.tinyfish.ai`. The coding agent image has no
`gh`, `GH_TOKEN`, TinyFish key or GitHub PAT, and its `service.json` carries
only `SHELL`; local Git is for editing and commits while GitHub branch, file,
pull-request and issue operations use the MCP tools, and TinyFish
`fetch_content`, browser, monitor, dataset, deep-research, profile and wallet
tools stay denied. The broker's sealed bridges are `agent-tools.network`
(`10.89.79.0/24`) and `agent-tools-egress.network` (`10.89.80.0/24`); its
fixed-listener `agent_tools_guard` admits only host uid 968 to `:18014` and
host root to the loopback-published `:18015` for `svc:agent-tools`, dropping
other host users and routed peers.

## A feed's `state.json` is its change channel

A feed's `state.json` is written last and replaced whole, so its presence is the
promise that the pages beside it are all there and its mtime is when the last
pass finished. Poll that file to tell "nothing changed" from "the collector has
been failing"; each one records the run time, the object counts and the
provider's own watermark (mail `UIDVALIDITY` and highest UID, the calendar sync
cursor, the finance window, the browsing `sync_modified`). There is no changelog: a delta is
the feed read twice.

`/opt/data/watch/changes.jsonl` is not that channel and never covers a feed. It
is inotify over the file trees an agent reads and may also edit (`/srv/files`),
written by `source-watch.service`: one record per change, `rescan`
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
{"date": "2026-12-01T03:58:11Z", "from": "Someone <someone@example.test>", "mailbox": "Archive", "path": "2026/20261201T035811Z-9f3c1a7b2d4e5f60.eml", "size": 8412, "subject": "the thing", "to": "me@example.test"}
```

`mailbox` is the provider's folder name, `path` is the address the folder
ledger records and is relative to `/opt/data/email/` — one message that sits in
two folders is one file, so the folder is only in `mailbox`. The page tree is the
collector's: a file it did not write and no ledger names is reclaimed by the next
pass, so nothing else belongs in it. `date` is
ISO 8601 UTC read from the message's own `Date`
header (empty for a message that dates itself nowhere; then the capture time
orders it), and the window is the newest 5000 messages across every folder: a
message absent from this file is outside the window, not gone from the mailbox.
The file is written by every pass from the ledgers the pass already loaded, so a
steady pass reads no page to write it. It covers the folders the provider listed
on that pass: a folder the mailbox document records absent keeps its pages and
contributes nothing to the index until the provider lists it again.

## `folder_key`: a directory name is not always the provider's folder name

A folder's ledger is a directory under `/opt/data/feeds/mail/`, so the provider's
name has to survive as one path component. IMAP folders nest (`Archive/2024`)
and a provider folder may carry a colon (`Sent: 2024`); neither `/` nor `:` can
be a component, and `%` is the escape character, so a name containing any of
`/`, `:`, `%` is percent-encoded whole behind a leading `%`, which no plain
folder name can start with. A flat name keeps the directory it always had:

| provider folder | directory under `feeds/mail/` |
| --- | --- |
| `Archive` | `Archive` |
| `Archive/2024` | `%Archive%2F2024` |
| `Sent: 2024` | `%Sent%3A%202024` |
| `100%` | `%100%25` |

The rule lives in `folder_key` and its inverse `folder_of`
(`units/agents/data-plane/src/homelab/data_plane/collectors/stream/imap_wire.py`). Do not decode a directory
name by hand to learn the folder: the mailbox document's `folders` keys and
`recent.jsonl`'s `mailbox` field carry the provider's name, and a leading `%` is
the only thing a plain folder can never have. The page tree has no folder
directories at all: a message is stored once, at the address its own date and
bytes name, whatever folders list it.
