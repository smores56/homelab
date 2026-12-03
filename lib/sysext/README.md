# `lib/sysext`

One recipe builds every host's runtime system extension. The extension is the
runtime contract: workload units, Quadlets, user units, programs and their
configs under `/usr`; the boot contract stays in the bootc image and `/etc` is
never overlaid.

## Payload

`lib/sysext/stage.sh --host server --out build/sysext` copies `hosts/<host>/sysext/payload.tsv`
into a `/usr` tree. The table is `<source from the repository root> <path in the
payload>`, tab-separated; a destination ending in `/` keeps the source's
basename. Nothing is authored twice for the extension.

`lib/sysext/check-boundary.sh` is the line: it refuses a row whose name the
image also installs (the extension merges above the image, so the sysext would
silently win while the image's `/etc` symlink outlives a rollback) and a row
whose name is in the host's `deploy-units.txt` (greenboot requires it before it
marks a boot good, so it cannot live in the plane a deploy swaps).

The image stops shipping a row with `lib/sysext/prune-image.sh
--manifest <path> --root <dir>`, one step that deletes each row's destination
under the image root and names no unit itself: the table is the only list, so
the Containerfile never mentions a pruned name and the boundary check keeps its
meaning. A destination outside `/usr` is refused, and a row the image never had
is tolerated. Because the image cannot `systemctl enable` a unit it no longer
ships, every payload unit with an `[Install]` section is started by a tmpfiles
`L` line in the host's rootfs, pointing at the `/usr` path the merge installs. A
Quadlet needs no such line: the generator reads the file, writes the unit and
writes the wants symlink from the file's own `[Install]` section.

### `sysext-units.txt`

The staged tree also carries `/usr/share/smortress/sysext-units.txt`: the units
the payload ships, one row per name, sorted, ASCII, no header, tab-separated as
`<name>\t<unit|quadlet>`. The kind is there because the name alone does not say
what a reader is looking at: `foo.service` is a unit file in one row and the
output of podman's generator in the next, and only the first can be handed to
`systemd-analyze verify`. The name is the basename of every row whose destination
is a direct child of `/usr/lib/systemd/system/` — a drop-in below that directory
is a file, not a unit, and is not listed — and its kind is `unit`. A row under
`/usr/share/containers/systemd/` is a Quadlet: the name listed is the unit
podman's generator writes for it (`foo.container` is `foo.service`, and every
other kind inserts itself, so `foo.network` is `foo-network.service`), and its
kind is `quadlet`. The file is written on every stage: empty when the payload
ships no unit, and absent from an extension built before the manifest existed,
which a reader must treat as "no units to start".

The list has no second source: it is the payload rows, read back. The updater
starts what it names after a merge, because `daemon-reload` makes a new unit
visible without starting it; nothing else has to know which units moved out of
the image.

## Build

```sh
lib/sysext/build.sh --host server --source hosts/server/sysext \
  --out /tmp/sysext --key verity-key.pem --cert verity-cert.pem
```

`--source` is a `/usr` tree (it must contain `usr/`). The recipe stages a copy,
adds `usr/lib/extension-release.d/extension-release.<host>` from
`lib/hosts.d/<host>.env` (`SYSEXT_ID`, `SYSEXT_VERSION_ID`), and runs
`systemd-repart --make-ddi=sysext`. The result is `<host>.sysext.raw` plus its
SHA-256.

`systemd-repart` needs `mkfs.erofs` (`erofs-utils`) and systemd 254 or later.

`lib/sysext/label.sh` runs between staging and packing. systemd merges files
verbatim and never relabels them, and a merged *directory* takes the
extension's label over the host's, so a payload built without the host's policy
does not merely arrive unlabeled: it downgrades `/usr/lib` and every other
directory it touches, and a confined domain loses `search` hours after boot,
where no test looks. The labels are therefore read from the target's own
`file_contexts` with `setfiles` (no SELinux-enabled kernel needed) and every
shipped inode is then checked against the label that policy assigns it; the
recipe fails rather than publish a payload the policy does not cover.

The staging tree is created under `--out`, not on `/tmp`: the labeler writes
`security.selinux`, which a container's own overlay refuses but the caller's
filesystem stores. That is also why the publish job runs in a Fedora container
with `selinux-policy-targeted` installed.

## Publish

`.github/workflows/publish-sysext.yml` is called per host with `host` and
`source`. It builds and signs with the `SYSEXT_VERITY_KEY` /
`SYSEXT_VERITY_CERT` environment secrets in the `server-image` environment and
publishes:

- release tag `sysext-<host>-latest` (prerelease, updated with `--clobber`)
- asset `<host>.sysext.raw` and `<host>.sysext.raw.sha256`

The verity signature is inside the DDI, so the fetch is transport only; the
host's merge verifies authorship.

## Apply

```sh
sudo install -m 0644 server.sysext.raw /var/lib/extensions/server.sysext.raw
sudo systemd-sysext refresh
sudo systemctl daemon-reload
```

Two units run those steps for the host, and they are the same program in two
modes:

- `<prefix>-sysext-update.timer` runs `scripts/sysext-update.sh`, which fetches
  the release, checks the published sha256, installs the image atomically beside
  the previous one and merges it when the digest moved. A night the digest did
  not move prints `already at <digest>` — the operator's signal that nothing was
  published — and still runs the apply pass below.
- `<prefix>-sysext-boot.service` runs it with `--boot`, which fetches nothing: it
  merges what the timer put on disk (`systemd-sysext refresh` with the same
  `--image-policy=root=verity+signed`) and runs the same pass. It is ordered
  `After=systemd-sysext.service systemd-tmpfiles-setup.service` and
  `Before=timers.target multi-user.target shutdown.target`, so the wants symlinks
  tmpfiles wrote are honoured in the boot that writes them: a `daemon-reload`
  after `timers.target` has been reached pulls no newly enabled timer in, and
  nothing this unit starts can be needed before it has run. `DefaultDependencies=no`
  is part of that ordering: the defaults put a service after `basic.target`, and
  `basic.target` is only reached once the units it wants — `timers.target` among
  them — have started, so the `Before=` would be a cycle.

`systemd-sysext` merges the extension over `/usr` at boot and on `refresh`; it
does not reload PID 1, so the explicit `daemon-reload` is what makes new units
and Quadlets visible. Before anything is started, every unit named in the merged
`sysext-units.txt` is checked with `systemd-analyze verify` (`timeout 60`, its
output going to the updater's journal); a unit that does not verify means none
of them is started. That is validate-and-page, like a start that fails: the run
exits nonzero, which is what runs `OnFailure=`, and nothing is rolled back —
the merge and the `.prev` image stay where the run left them. The check is
against the host as merged, so it also answers for `ExecStart=` paths and
dependencies: a program neither the image nor the extension ships, or an
ordering cycle, is a failure rather than a unit that dies on its first start.

A row whose kind is `quadlet` is skipped with a line saying so: `systemd-analyze`
parses unit files, and the unit a generator derives from a Quadlet does not exist
until a generator run, so asking it about that name answers `Unit ... not found`
and stops the whole pass before anything starts. Quadlet validity is the repo's
own `tests/core/app-quadlets-*.bats` suites' job — `app-quadlets-generator.bats`
runs podman's generator over every Quadlet the tree ships — not the host's. The
row is still started below, because a generated unit is a unit.

A reload makes them visible and starts nothing, so the apply pass starts, after
the reload, every unit named in the merged `sysext-units.txt` that
`systemctl is-enabled --quiet` reports enabled
(the wants symlink the image's tmpfiles wrote, or the one the generator wrote from
a Quadlet's `[Install]`; a generated unit reports `generated`, which is enabled)
and `is-active --quiet` reports
not running, each bounded by `timeout 120`. A start that fails is written to the
journal and the run exits nonzero — that is what pages — while the merge and the
`.prev` image stay exactly as they were: the updater validates and pages, it
does not roll back. The public certificate for `ImagePolicy=root=verity+signed`
ships in the image (T3); T1 proved the merge with `root=verity` and the T2
recipe.
