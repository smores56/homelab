# Datasets

The pool `tank` has three lifecycle roots: `tank/raw` at `/var/srv` (the
datasource tree), `tank/state` at `/var/lib/state` (service state) and
`tank/cache` at `/var/lib/cache` (rebuildable data). A `raw/<group>`,
`state/<service>` or `cache/<tree>` is a directory inside its root, not a
dataset of its own. `units/boot-helper/src/homelab/boot_helper/storage.py` is
the single table naming every dataset and state path, its mountpoint, owner,
mode, quota and restore service. Its `service_paths` table names the stable
snapshot paths (`/raw/...`, `/state/...`) each Restic service walks; a cache
path can never enter it. This page states what a raw tree may hold and the
mount mode consumers must use.

## The rule

A `raw/<group>` directory holds only what a human or another tool can read
without the application that wrote it: original files in standard formats, plain
text, and standard sidecars (`.xmp`). It never holds a database, a cache, a blob
store, a version history or other tool-private state. An application keeps its
own state in a directory under `tank/state` (`/var/lib/state/<service>`).

An application that writes an original, an upload or a sidecar is writing user
content; an application that writes a database, cover cache, thumbnail or
version history keeps state under its own directory in the state tree.

## Mutability

Each raw path is either `immutable` or `user-mutable`. The default is
`immutable`: every mount of it must be read-only. A `user-mutable` path carries
user-facing content an application may write, so a read-write mount is allowed.
The class belongs to the tree, not to a consumer, and every `state/` path is
writable by definition.

| path | class | contents |
| --- | --- | --- |
| `raw/files` | user-mutable | `todos/`, `notes/`, `vault/`, `.stfolder`, `.stignore`, `.obsidian/` |
| `raw/photos` | user-mutable | `<storageLabel>/<YYYY>/<YYYY-MM-DD>/<original>.<ext>`, `<file>.xmp`, `.immich` |
| `raw/books` | user-mutable | `<Author>/<Title>/<files>` |
| `raw/music` | user-mutable | `<Artist>/<Album>/<files>`; beets organizes and tags in place |
| `raw/wallpapers` | immutable | free tree, served static |
| `raw/email` | user-mutable | Maildir tree: `INBOX/` and one directory per Fastmail folder |
| `raw/calendar` | user-mutable | `<collection>/<uid>.ics` per event |
| `raw/github` | user-mutable | GitHub account capture archive |
| `raw/finance` | user-mutable | `provider.json`, `transactions.json`, `transactions.csv`, `finance.journal`, `accounts.json` |
| `raw/history` | user-mutable | `history.json`, the Firefox Sync history snapshot |
| `raw/sdlc` | user-mutable | read-only SDLC state export for the assistant |

The pool's raw root is `smores:smores 0751`: the operator owns and reaches the
trees directly, while other accounts get traverse-only directory access and
need the application that serves a tree. Repositories are the operator's under
`~/Repos`; they are remote-backed and in no Restic unit, so no `raw/git` tree
exists.

`raw/photos` is exposed at `/data/library`, where Immich's storage template
expects it. Its derived media -- thumbnails, transcodes, upload staging and
avatars -- lives on the cache root at `/var/lib/cache/immich/media`, so it never
enters a raw snapshot and is never restored. Immich's database dumps are state:
they live under `/var/lib/state/immich/dumps` and are restored with the Postgres
cluster.

Derived state never appears in these trees: no `thumbs/`, `encoded-video/`,
`upload/`, `profile/` or `backups/` under `raw/photos`; no `.opdshelf/` under
`raw/books`; no `.stversions` under `raw/files` (Syncthing writes versions to
`/var/lib/state/syncthing/versions`). Hidden entries are part of a tree's format
only where this table says so.

## Cache

`tank/cache` at `/var/lib/cache` holds only rebuildable data: the pinned model
blob at `/var/lib/cache/agent/model`, Immich's derived media and ML cache at
`/var/lib/cache/immich/media` and `/var/lib/cache/immich/ml-cache`, Valkey's
append-only queue at `/var/lib/cache/immich/valkey`, Zot's pull-through cache at
`/var/lib/cache/zot`, and Beszel agent data/socket at
`/var/lib/cache/beszel-agent` and `/var/lib/cache/beszel-socket`. Each is a
directory inside the root, not a dataset row. The cache root is never a backup
root, so no Restic repository walks it; the demand is regenerated rather than
restored.

The declared non-dataset write locations are `host_write_roots` in the same
table: control, repository and cache -- `/var/lib/homelab`, `/var/lib/restic`
and `/var/cache/restic`. That inventory is enumeration, not protection: it names
paths a unit or script may write that are neither a dataset nor a restore unit.

## Enforcement

`homelab-tooling storage-layout dataset_mount_findings <component-dir>` derives
every dataset path from the table and fails a Quadlet under
`units/materia/state/components/` that mounts an immutable dataset read-write,
mounts a `/srv` path no dataset row covers, names an unclean source path, or
hides a volume in `PodmanArgs=` where the table cannot see it.
`units/hosts/server/tests/test_quadlets.py` and
`units/tooling/tests/test_storage_checks.py` run those checks against the real
component tree and fixtures.

A writable mount is an access proxy, not a proof of content: the layout column
above is what a reviewer and the apply runbook check the tree against.
