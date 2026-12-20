# `infra/lib/sysext`

One recipe builds the laptop's runtime system extension. Only the laptop still
carries an extension: the server image ships its boot contract and host files
directly, its application workloads are native Materia component state, and the
edge's gateway runtime is native Materia component state. The extension is the
runtime contract for the laptop's `/usr` files and package payload's `/opt`
tree; the boot contract stays in the bootc image and `/etc` is never overlaid.
The design is SDLC #1234; the operator procedure is `units/laptop/runbook.md`
§7.

## Payload

`infra/lib/sysext/stage.sh --host laptop --out build/sysext` copies the host's
table into a `/usr` tree. The table is `units/laptop/state/sysext/payload.tsv`:
`<source from the repository root> <path in the payload>`, tab-separated. A
destination ending in `/` keeps the source's basename; every destination must be
under `/usr`. The file is authored once, where the image authors it, so the two
cannot drift into different copies.

A row the image also installs is refused by `infra/lib/sysext/check-boundary.sh`: the
extension merges above the image, so two copies mean the sysext silently wins
while the `/etc` symlink the image wrote outlives a rollback. The boundary check
also refuses a row in a host's deploy wait list (`deploy-units.txt`) when one
names the boot path.

The laptop's package table (`units/laptop/state/sysext/packages.txt`) resolves its
current signed RPMs at publish time: `infra/lib/sysext/terra-pair.sh` writes the
resolved set to `laptop.nevra`, and `infra/lib/sysext/rpm-payload.sh` extracts each
verified RPM's `/usr` and optional `/opt` trees into the same payload directory,
dropping `/etc`, `/var` and `/run`. `stage.sh` layers the repository's `/usr`-
only rows over that tree, so an authored file wins over the RPM's copy while the
`/opt` hierarchy keeps the package's modes and symlinks. A pinned release outside
an RPM is staged before those rows: `infra/lib/sysext/zellij-payload.sh` from the
host's `sysext/zellij.env`, `infra/lib/sysext/onepassword-payload.sh` from the
host's `sysext/1password.env` (verifying the URL, sha256 and RPM signature,
extracting `/usr` and `/opt` through `rpm-payload.sh`, adding the `/usr/bin`
symlinks and the MCP backwards-compat alias, applying chrome-sandbox 4755 and the
helper groups, which a sysext build never runs; the app's
auto-update repo is never shipped), and `infra/lib/sysext/waterfox-payload.sh`
from `units/laptop/state/sysext/waterfox.env`, which verifies the tarball and lands
`/opt/waterfox`, its `/usr/bin/waterfox` launcher, icons and force-install
policy.

The payload carries files only: the laptop has no unit or Quadlet rows to stage,
so there are no unit lists or Quadlet digests and the updater starts no unit and
runs no apply hook after a merge.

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
infra/lib/sysext/build.sh --host laptop --source build/sysext/payload \
  --out /tmp/sysext --key verity-key.pem --cert verity-cert.pem \
  --release-image quay.io/fedora/fedora-bootc:45
```

`--source` is a `/usr` tree (it must contain `usr/`); an optional `opt/` tree is
copied with it and labeled with the rest of the stage. The recipe adds
`usr/lib/extension-release.d/extension-release.laptop` from the host facts in
`units/platform/state/hosts.d/`, runs `systemd-repart --make-ddi=sysext`, and writes
`laptop.sysext.raw`. The verity signature is inside the DDI, so the release
asset is transport only; the host's merge verifies authorship.

No host image ships a signed baseline DDI. The laptop fetches its extension at
first boot through `sysext-first-boot.service`; `sysext-update --boot` merges the
extension already on disk without fetching.

## Publish

`.github/workflows/publish-sysext.yml` is the reusable laptop-only definition,
called by `publish-laptop-sysext.yml` when
`homelab-tooling publish-scope` says the laptop payload changed. It:

1. validates the host and runs `infra/lib/sysext/check-boundary.sh`;
2. resolves the package set and compares the `laptop.nevra` line and the
   `infra/lib/sysext/payload-inputs.sh` digest (which covers every file under
   `units/laptop/state/sysext/`, including the pinned payload env files) with the
   published release, so a night nothing moved publishes nothing;
3. stages any pinned RPM or release payload into the same tree;
4. proves every executable in the payload (`/usr` and `/opt`) resolves its
   libraries against the host image's rootfs;
5. takes `file_contexts` from the Fedora release the host runs;
6. stages, labels and builds the DDI in a privileged step, then signs with
   `SYSEXT_VERITY_KEY` and `SYSEXT_VERITY_CERT` from the `server-image`
   environment.

It publishes the prerelease `sysext-laptop-latest` with `laptop.sysext.raw`,
`laptop.sysext.raw.sha256` and `laptop.nevra`. The definition never runs for a
pull request: the key is a secret and the release write is a push-path action.

## Apply

`sysext-update.timer` runs the `sysext-update` command
(`units/tooling/src/homelab/tooling/sysext_update.py`) for the laptop's
`SYSEXT_ONCALENDAR`:

- fetch the release, check the published sha256, and leave the installed image
  untouched when the digest did not move;
- verify the extension's release file matches this host's os-release before
  moving the rollback;
- install the new DDI atomically beside the previous one (`laptop.sysext.raw.prev`
  is the rollback);
- merge with `systemd-sysext refresh --image-policy=root=signed` and probe the
  merged release file.

`sysext-boot.service` runs the same program with `--boot`: it merges the image
already on disk, fetches nothing, and probes the merged release file. A laptop
whose merged tree lacks `/usr/bin/start-umbriel` fetches its extension before
greetd starts through `sysext-first-boot.service`.
