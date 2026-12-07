# Datasets

`/srv` is the datasource tree and `/var/lib/state` is the service-state tree.
Every dataset lives on the one pool, `tank`; the pool name is not part of a
dataset's identity. All raw content is in one dataset, `tank/raw`, mounted at
`/var/srv`; a `raw/<group>` below is a directory inside it. Service state is in
`tank/state`, with `tank/state/apps` as the tenant's child dataset.
`hosts/server/scripts/storage-layout.sh`
is the single table that names every dataset and state path, its mountpoint,
owner, mode, quota and restore unit. This page states what a raw tree may
contain and the one property a consumer's mount mode follows.

## The rule

A `raw/<group>` directory holds only what a human or another tool can read
without the application that wrote it: original files in standard formats, plain
text, and standard sidecars (`.xmp`). It never holds a database, a cache, a blob
store, a version history or other tool-private state. An application keeps its
own state in a directory under `tank/state` (`/var/lib/state/<service>`).

That is a rule about content, not about writers. An application that writes an
original, an upload or a sidecar is writing user content; an application that
writes a database, a cover cache, a thumbnail or a version history is keeping
state. The `state/apps` tenant tree (`/var/lib/state/apps`) is the one place
where per-application state is opaque by design, and the one state child
dataset: the tenant's ownership and quota are a hard boundary.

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
| `raw/git` | user-mutable | `<owner>/<repo>/<worktree>` |
| `raw/email` | user-mutable | `<YYYY>/<YYYYMMDDTHHMMSSZ>-<digest>.eml`, one file per message |
| `raw/calendar` | user-mutable | `<collection>/<uid>.ics` (vdir) |
| `raw/music` | immutable | `<Artist>/<Album>/<files>` |
| `raw/wallpapers` | immutable | free tree, served static |
| `raw/repo-archive` | immutable | reserved for the repo archive (#1198) |

`raw/photos` is exposed at `/data/library`, exactly where Immich's storage
template expects the library directory. Its derived media -- thumbnails,
transcodes, upload staging, avatars and Immich's own database dumps -- lives in
`state/immich-media`, an unrestored dataset, so it never enters a raw snapshot.

Derived state never appears in these trees: no `thumbs/`, `encoded-video/`,
`upload/`, `profile/` or `backups/` under `raw/photos`; no `.opdshelf/` under
`raw/books`; no `.stversions` under `raw/files` (Syncthing writes versions to
`/var/lib/state/syncthing/versions`). Hidden entries are part of a tree's format only
where this table says so.

## Cache

`tank/cache` at `/var/lib/cache` holds only rebuildable data: the pinned model
blob, Immich's derived media and machine-learning cache, Valkey's append-only
queue and the tenant's rootless Podman store. It is a lifecycle root and never a
backup root, so no Restic repository walks it. The paths are bounded by ZFS
project quotas from `storage-layout.sh`, applied by `cache-quota.service`, and
the demand is regenerated rather than restored.

## Enforcement

`hosts/server/check.sh` derives every dataset path from the table and
`hosts/server/check/access.sh` fails a Quadlet under
`hosts/server/units/quadlet/` that mounts an immutable dataset read-write, that
mounts a `/srv` path no dataset row covers, that names an unclean source path,
or that hides a volume in `PodmanArgs=`, where the table cannot see it. The
tenant's rendered Quadlets are validated by `scripts/apps-schema.py` instead.
`dataset_mount_findings`, `dataset_volume_finding` and `dataset_for_path` in the
table are the same rule the check calls, and `tests/core/storage-layout.bats`
tests them directly with fixture Quadlets.

A writable mount is an access proxy, not a proof of content: the layout column
above is what a reviewer and the apply runbook check the tree against.
