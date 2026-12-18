# `infra/lib/sysext`

One recipe builds every host's runtime system extension. The extension is the
runtime contract: workload units, Quadlets, user units, programs and their
configs under `/usr`, plus an RPM payload's `/opt` tree; the boot contract stays
in the bootc image and `/etc` is never overlaid. The design is SDLC #1234; the
operator procedure is `hosts/server/runbook.md` §5.16-§5.17.

## Payload

`infra/lib/sysext/stage.sh --host server --out build/sysext` copies the host's table
into a `/usr` tree. The table is `hosts/<host>/sysext/payload.tsv`:
`<source from the repository root> <path in the payload>`, tab-separated. A
destination ending in `/` keeps the source's basename; every destination must be
under `/usr`. The file is authored once, where the image authors it, so the two
cannot drift into different copies.

A row the image also installs is refused by `infra/lib/sysext/check-boundary.sh`: the
extension merges above the image, so two copies mean the sysext silently wins
while the `/etc` symlink the image wrote outlives a rollback. The boundary check
also refuses a row in the host's `deploy-units.txt` (greenboot requires it before
it marks a boot good) and a unit under `units/systemd/` that neither the image
nor the payload owns. The image stops shipping a row with
`infra/lib/sysext/prune-image.sh --manifest <path> --root <dir>`; the table is the only
list, so a Containerfile never names a pruned file.

A host with a package table (`hosts/<host>/sysext/packages.txt`) resolves its
current signed RPMs at publish time: `infra/lib/sysext/terra-pair.sh` writes the
resolved set to `<host>.nevra`, and `infra/lib/sysext/rpm-payload.sh` extracts each
verified RPM's `/usr` and optional `/opt` trees into the same payload directory,
dropping `/etc`, `/var` and `/run`. `stage.sh` layers the repository's `/usr`-
only rows over that tree, so an authored file wins over the RPM's copy while the
`/opt` hierarchy keeps the package's modes and symlinks. A pinned release outside
an RPM is staged before those rows: `infra/lib/sysext/zellij-payload.sh` from the
host's `sysext/zellij.env`, `infra/lib/sysext/onepassword-payload.sh` from the
host's `sysext/1password.env` (verifying the URL, sha256 and RPM signature,
extracting `/usr` and `/opt` through `rpm-payload.sh`, adding the `/usr/bin`
symlinks and reproducing the RPM `%post`'s setuid `chrome-sandbox` and setgid
helper groups, which a sysext build never runs; the app's
PAM/polkit/sysusers/allowlist contract stays in the image and the vendor
auto-update repo is never shipped), and `infra/lib/sysext/waterfox-payload.sh`
from `hosts/<host>/sysext/waterfox.env`, which verifies the tarball and lands
`/opt/waterfox`, its `/usr/bin/waterfox` launcher, icons and force-install
policy.

The staged tree names what it ships, because `systemctl daemon-reload` after a
merge makes a new unit visible and starts nothing:

- `sysext-units.txt` — every system unit, one name per line;
- `sysext-quadlets.txt` — the generated units a Quadlet row produces, kept
  separate because `systemd-analyze verify` has no file to read for them;
- `sysext-user-units.txt` — the owner's user units, started in the user manager;
- `sysext-quadlet-digests.txt` — each Quadlet path and its digest, the baseline
  the updater diffs to restart exactly the containers whose definition moved.

The lists are read back from the payload rows; there is no second table to
maintain. `hosts/server/sysext/retire.list` is the opposite list: a unit the tree
dropped, with the date it left, so the updater stops, disables and unlinks the
`/etc` wants link the image's enable list can no longer remove.

## Labels

`infra/lib/sysext/label.sh` runs between staging and packing. `systemd-sysext` merges
files verbatim and never relabels them, and a merged directory takes the
extension's label over the host's: a payload built without the target's policy
does not merely arrive unlabeled, it downgrades `/usr/lib` and every directory it
touches, and a confined domain loses `search` hours after boot. The labels are
read from the target's own `file_contexts` with `matchpathcon` and written with
`setfattr`; every shipped inode under `/usr` and an optional `/opt` tree is
checked against the label the policy assigns it, and the recipe fails rather
than publish a payload the policy does not cover. The staging tree lives beside
`--out`, not on `/tmp`: the `security.selinux` xattr is what a container's
overlay refuses and the caller's filesystem stores.

## Build

```sh
infra/lib/sysext/build.sh --host server --source hosts/server/sysext \
  --out /tmp/sysext --key verity-key.pem --cert verity-cert.pem \
  --release-image quay.io/fedora/fedora-bootc:45
```

`--source` is a `/usr` tree (it must contain `usr/`); an optional `opt/` tree is
copied with it and labeled with the rest of the stage. The recipe adds
`usr/lib/extension-release.d/extension-release.<host>` from the host facts in
`infra/lib/hosts.d/`, runs `systemd-repart --make-ddi=sysext`, and writes
`<host>.sysext.raw`. The verity signature is inside the DDI, so the release
asset is transport only; the host's merge verifies authorship.

No host image in this repository ships a signed baseline DDI: the edge's runtime
is generated Materia state applied on its first sync (network-first bootstrap),
and the server and laptop fetch their extension at first boot through
`sysext-first-boot.service`. `sysext-update --boot` still installs an optional
`/usr/share/sysext-baseline.raw` when an image provides one, then merges the
extension already on disk without fetching.

## Publish

`.github/workflows/publish-sysext.yml` is the reusable definition, called by
`publish-server-sysext.yml` and `publish-laptop-sysext.yml` when
`infra/scripts/check/publish-scope.sh` says their payload changed. The edge moved
to Materia and has no extension caller. It:

1. validates the host and runs `infra/lib/sysext/check-boundary.sh`;
2. resolves the package set and compares the `<host>.nevra` line and the
   `infra/lib/sysext/payload-inputs.sh` digest (which covers every file under
   `hosts/<host>/sysext/`, including the pinned payload env files) with the
   published release, so a night nothing moved publishes nothing;
3. stages any pinned RPM or release payload into the same tree;
4. proves every executable in the payload (`/usr` and `/opt`) resolves its
   libraries against the host image's rootfs;
5. takes `file_contexts` from the Fedora release the host runs;
6. stages, labels and builds the DDI in a privileged step, then signs with
   `SYSEXT_VERITY_KEY` and `SYSEXT_VERITY_CERT` from the `server-image`
   environment.

It publishes the prerelease `sysext-<host>-latest` with `<host>.sysext.raw`,
`<host>.sysext.raw.sha256` and, for a package payload, `<host>.nevra`. The
definition never runs for a pull request: the key is a secret and the release
write is a push-path action.

## Apply

`sysext-update.timer` runs `infra/scripts/sysext-update.sh` for the host's
`SYSEXT_ONCALENDAR`:

- fetch the release, check the published sha256, and leave the installed image
  untouched when the digest did not move;
- install the new DDI atomically beside the previous one (`<host>.sysext.raw.prev`
  is the rollback);
- merge with `systemd-sysext refresh --image-policy=root=signed`;
- `daemon-reload`, then start every enabled unit in the payload's lists that is
  not active, recreating the Quadlets whose digests moved and stopping the units
  `retire.list` names;
- run the host's `SYSEXT_APPLY_HOOK` after a replaced merge when the host names
  one; no host names one today (the edge's `caddy-apply` moved to Materia).

`sysext-boot.service` runs the same program with `--boot`: it merges the image
already on disk (or a baseline an image provides) and applies it, fetching
nothing before the session starts. A host whose image carries no baseline
fetches its extension at first boot through `sysext-first-boot.service`.

Before anything is started, every name in `sysext-units.txt` is checked with
`systemd-analyze verify` against the host as merged. On the timer path a unit
that does not verify starts none of them: the run exits nonzero, `OnFailure=`
pages, and the merge and `.prev` stay where they are. At boot the loadable set is
one transaction, so a name that will not load pages and the rest still start;
that path is filling a machine whose timers wait behind it. The updater
validates and pages; it does not roll back. A Quadlet name is skipped by the
verifier because its unit does not exist until the generator runs;
`tests/core/app-quadlets-*.bats` hold those definitions before they ship.
