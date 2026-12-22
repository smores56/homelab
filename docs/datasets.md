# Datasets

The pool `tank` has three lifecycle roots, each a direct child: `tank/raw` at
`/var/srv` (the datasource tree), `tank/state` at `/var/lib/state` (service
state) and `tank/cache` at `/var/lib/cache` (rebuildable data). A `raw/<group>`,
`state/<service>` or `cache/<tree>` below one is a directory inside that root,
not a dataset of its own; the pool name is not part of a dataset's identity.
All raw content is in `tank/raw`; service state is in `tank/state`, one
directory per service. `units/boot-helper/src/homelab/boot_helper/storage.py` is the
single table that names every dataset and state path, its mountpoint, owner,
mode, quota and restore unit. There is one restore table: `service_paths`, which names
the stable snapshot paths (`/raw/...`, `/state/...`) each Restic service walks; a
cache path can never enter it. This page states what a raw tree may contain and
the one property a consumer's mount mode follows.

## The rule

A `raw/<group>` directory holds only what a human or another tool can read
without the application that wrote it: original files in standard formats, plain
text, and standard sidecars (`.xmp`). It never holds a database, a cache, a blob
store, a version history or other tool-private state. An application keeps its
own state in a directory under `tank/state` (`/var/lib/state/<service>`).

That is a rule about content, not about writers. An application that writes an
original, an upload or a sidecar is writing user content; an application that
writes a database, a cover cache, a thumbnail or a version history is keeping
state under its own directory in the state tree.

## Mutability

Each raw path is either `immutable` or `user-mutable`. The default is
`immutable`: every mount of it must be read-only. A `user-mutable` path carries
user-facing content an application may write, so a read-write mount is allowed.
The class belongs to the tree, not to a consumer, and every `state/` path is
writable by definition.

| path | class | contents |
| --- | --- | --- |
| `raw/photos` | user-mutable | `<storageLabel>/<YYYY>/<YYYY-MM-DD>/<original>.<ext>`, `<file>.xmp`, `.immich` |
| `raw/books` | user-mutable | `<Author>/<Title>/<files>` |
| `raw/files` | user-mutable | `todos/`, `notes/`, `vault/`, `.stfolder`, `.stignore`, `.obsidian/` |
| `raw/email` | user-mutable | `<YYYY>/<YYYYMMDDTHHMMSSZ>-<digest>.eml`, one file per message |
| `raw/calendar` | user-mutable | `<collection>/<uid>.ics` (vdir) |
| `raw/music` | immutable | `<Artist>/<Album>/<files>` |
| `raw/wallpapers` | immutable | free tree, served static |
| `raw/github` | immutable | reserved for the GitHub archive (#1198) |

The pool's raw root is `smores:smores 0751`: the operator owns and reaches the
trees directly, while other accounts get traverse-only directory access and
need a path ACL or the application that serves a tree. Repositories are the
operator's, under `~/Repos`; they are remote-backed and in no Restic unit, so
no `raw/git` tree exists.

`raw/photos` is exposed at `/data/library`, exactly where Immich's storage
template expects the library directory. Its derived media -- thumbnails,
transcodes, upload staging and avatars -- lives on the cache root at
`/var/lib/cache/immich/media`, so it never enters a raw snapshot and is never
restored. Immich's database dumps are state, not derived media: they live under
`/var/lib/state/immich/dumps` and are restored with the postgres cluster.

Derived state never appears in these trees: no `thumbs/`, `encoded-video/`,
`upload/`, `profile/` or `backups/` under `raw/photos`; no `.opdshelf/` under
`raw/books`; no `.stversions` under `raw/files` (Syncthing writes versions to
`/var/lib/state/syncthing/versions`). Hidden entries are part of a tree's format only
where this table says so.

## Cache

`tank/cache` at `/var/lib/cache` is the third of the pool's three lifecycle
roots, after `tank/raw` at `/var/srv` and `tank/state` at `/var/lib/state`. It
holds only rebuildable data: the pinned model blob at
`/var/lib/cache/agent/model`, Immich's derived media and machine-learning cache
at `/var/lib/cache/immich/media` and `/var/lib/cache/immich/ml-cache`,
Valkey's append-only queue at `/var/lib/cache/immich/valkey`, and the local
mise `mbx-cache` filesystem store at `/var/lib/cache/mbx-cache`. Each is a
directory inside the root, not a dataset row. It is a lifecycle root and never a
backup root, so no Restic repository walks it. The paths are bounded by ZFS
project quotas from the storage table, applied by `cache-quota.service`, and
the demand is regenerated rather than restored.

`mbx-cache` runs with `--storage filesystem` and keeps its data in the
container's `/var/lib/mbx-cache`, backed by `/var/lib/cache/mbx-cache` on
`tank/cache`. The host directory is owned by the image's nonroot uid/gid
`65532:65532` with mode `0750`, and its blobs follow
`blobs/<algorithm>/<hash[..2]>/<hash>/<size>`. The directory carries a hard 50G
ZFS project quota (project id `7003`) with no reservation; a full quota rejects
new uploads and regenerates content rather than threatening the pool. Because
the pool root disables atime, the `init-zpool` command turns `atime=on` back on
for `tank/cache`, so blob reads update last access. The `homelab.conf` tmpfiles rule
for `/var/lib/cache/mbx-cache/blobs` uses the age-by selector `aA:30d`: files
and directories age by atime only, so `systemd-tmpfiles --clean` culls blobs and
stale empty hash directories older than 30 days while keeping fresh files and
anything inside a non-empty directory. The upstream
`--sweep-metadata-older-than-days` timer runs at 35 days (N+5) daily at 04:30
after blob cleanup and ages metadata rows by `created_at`, not
`last_accessed_at`; a missing blob whose row remains is a cache miss that
self-heals on the next lookup.

The declared non-dataset write locations are `host_write_roots` in the same
table: control, repository and cache -- `/var/lib/homelab`, `/var/lib/restic`
and `/var/cache/restic`. That inventory is enumeration, not protection: it
names the paths a unit or a script may write that are neither a dataset nor a
restore unit, and a path the walk cannot see is not therefore refused.

## Enforcement

`python3 -m homelab.server.check` derives every dataset path from the table and
fails a Quadlet under `units/materia/state/components/` that mounts an immutable
dataset read-write, that mounts a `/srv` path no dataset row covers, that names
an unclean source path, or that hides a volume in `PodmanArgs=`, where the table
cannot see it.
`dataset_mount_findings`, `dataset_volume_finding` and `dataset_for_path` in the
table are the same rule the check calls, and `units/tooling/tests/test_storage_checks.py`
tests them directly with fixture Quadlets.

A writable mount is an access proxy, not a proof of content: the layout column
above is what a reviewer and the apply runbook check the tree against.
