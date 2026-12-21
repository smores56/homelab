# The laptop unit (`units/hosts/laptop`)

The bootc image for the smorespro laptop: Fedora's minimal `fedora-bootc` base
plus an Umbriel session with the Noctalia shell. Built, signed, and published to
`ghcr.io/smores56/homelab/laptop` by `.github/workflows/publish-laptop-image.yml`.

This host tree was its own repository, `smorespro-image`, until SDLC #1011
merged it into `homelab`; the merge commit carries that repository's
history, so `git log --follow` on any file here reaches it.

The design and the task graph live in the private ledger: `sdlc show 732`.

## Contract

| File | Owns |
| --- | --- |
| `state/pins.env` | every external reference this image owns: the `FEDORA_VERSION` knob the base tag follows, the NymVPN pin a refresh edits, and the manual image pins. The shared CI pins (cosign) keep one copy in `units/platform/state/pins.env`; the extension's pins are `state/sysext/zellij.env`, `state/sysext/1password.env` and `state/sysext/zen.env` |
| `image/Containerfile` | the derived image: one explicit package set, the Flatpak runtime, the Fedora closure for the extension's 1Password and Zen payloads, config copy, unit enables, `bootc container lint`; it consumes the published `units/python-base` runtime and builds the workspace venv in a `python-runtime` stage |
| `state/rootfs/` | files copied into `/`: greetd autologin, portal override, the NymVPN unit and its polkit action, the Tailscale operator unit, the key-only root sshd drop-in and public firewalld zone without `ssh` for the Warpgate target, the `login`, `sudo` and `polkit-1` PAM stacks, the shared FIDO2 mapping all three read, the 1Password sysusers, policy and browser allowlist, and the thin POSIX shims for the runtime modules |
| `state/sysext/` | the laptop's runtime extension recipe (SDLC #1265): `payload.tsv` for the files this repository authors (the fallback Umbriel config, the loop-volume-hiding udev rule, the native Zen desktop entry and native-messaging manifests), `packages.txt` for the single extension package set (the Umbriel pair, Ghostty and its terminfo, Luciole and the GTK3 dark base), `zellij.env` for the terminal release, `1password.env` for the pinned 1Password vendor RPM, `zen.env` for the browser tarball, `zen/distribution/policies.json` for its force-install policy, `usr/` for the authored files themselves, and the recipe scripts `stage.sh`, `check-boundary.sh`, `label.sh`, `build.sh`, `payload-inputs.sh`, `terra-pair.sh`, `rpm-payload.sh`, `zellij-payload.sh`, `onepassword-payload.sh` and `zen-payload.sh`. `publish-laptop-sysext.yml` / `publish-sysext.yml` stage and sign this recipe |
| `state/scripts/sysext-update.sh` | the thin POSIX shim copied to `/usr/libexec/sysext-update`; it execs the installed venv's `homelab.tooling.cli sysext-update` |
| `src/homelab/laptop/` | the host Python package: runtime modules `bootc_update_reminder.py`, `dp_edid_reprobe.py`, `firewall_zones.py` and `session.py`, plus the static check driver `check.py` |
| `tests/` | broad behavior pytest suites over the image, sysext recipe, pins, runtime modules and shell-shim contracts |
| `homelab-tooling build-image laptop` | at the repository root, beside every other host's: the local build, which never pushes or signs. The build context is the repository root, because the signature policy, its host registry table, the public key and the sudoers gate are in `units/platform/state/` |
| `homelab-tooling refresh-pins laptop` | also at the repository root: resolves the NymVPN release and prints the base tag's current digest; `--check` for the watcher, `--write` to move the NymVPN pin |
| `runbook.md` | the steps only a hand at the keyboard can do: token enrolment for the disk keyslot, rotating the shared FIDO2 mapping used by login, sudo and polkit, the reboot that applies a staged update, the compositor extension's inspection and rollback, the image rebuild/publish/stage rollout, the fresh-install Flatpak verification, and the Warpgate root-target rollout, firewall/key checks and proof sequence (§12) |
| `python3 -m homelab.laptop.check` | the one static-check driver (also runnable as `uv run --locked --all-packages python3 -m homelab.laptop.check` from the repository root); the pytest suite under `tests/` checks its behavior and the unit invariants whenever the laptop tree changes |

## Rules

- The image is self-contained for the login, not for the desktop. The fallback
  Umbriel config (`state/sysext/usr/share/umbriel/config.toml`, behind the
  `/etc/umbriel/config.toml` symlink) starts only what this Containerfile
  installs, so a host that has never seen `dotfiles` still gets a usable session;
  `dotfiles` layers an interactive environment on top, and nothing here reads
  it. The compositor and the portal themselves arrive with the extension, and
  `start-session` (the thin shim for `homelab.laptop.session`) falls back to a
  login shell when it is not there.
- The base tracks the `fedora-bootc` release tag (`FEDORA_VERSION=45` in
  `state/pins.env`), not a digest. Quay garbage-collects the manifests behind
  that tag within hours, so a pinned digest rots into `manifest unknown`: three
  build failures in one day is what moved this repository off pinning. Each
  build resolves the tag and records the result in the
  `org.opencontainers.image.base.digest` label, so every published image still
  says exactly which base it was built on. The trade is deliberate: two builds
  of the same commit can differ in base packages, so the base is not
  reproducible. What stands in for that is `python3 -m homelab.laptop.check`,
  the cosign signature on the image this repository builds, and `bootc rollback`
  on the laptop.
- No secrets, private keys, or per-machine state enter the image. The one
  carve-out is `/etc/u2f_mappings`: it is public credential data (a key handle
  and a public key per token, useless without the token itself, and bound to
  this hostname), not a secret and not machine state, and shipping it is what
  lets a fresh host gate sudo on a touch and the lock screen on the PIN without
  a hand at the keyboard.
- The shipped policy rejects by default, requires a signature only for this
  image's repository, and allows unsigned pulls from `docker.io`, `quay.io`,
  and `registry.fedoraproject.org` so `podman pull` and local builds keep
  working next to the signature check.
- The signing key is the `homelab` keypair; only its public half is
  committed here. Policy scoping (`signedIdentity: matchRepository`) is what
  keeps the two image families from trusting each other's signatures.
- Host packages only come from this repository. `rpm-ostree install` on the
  running laptop is never the answer.

## Rebuilds

Nothing rebuilds the image on a schedule. A build happens when this repository
changes, and a change to `units/hosts/laptop/**` is what publishes a new image. The
base needs no refresh step: the next build picks up whatever
`fedora-bootc:${FEDORA_VERSION}` resolves to, and the digest it got is on the
image. The compositor's extension is the one artifact with a cadence of its own
(below).

The image's Python runtime and built unit wheels come from the shared
`units/python-base` base image through the `python-runtime` stage: `image/Containerfile`
takes `ARG PYTHON_BASE_IMAGE=ghcr.io/smores56/homelab/python-base:latest`, runs
`uv sync --frozen --package homelab-laptop --no-dev --no-editable` into
`/usr/libexec/homelab/venv`, and copies `/usr/libexec/homelab/python` plus that venv into
the final image with the venv on `PATH`. Publish the matching python-base image
when the shared runtime changes, then rebuild this image. The static checks are:

```sh
uv run --locked --all-packages python3 -m homelab.laptop.check
uv run --locked --all-packages pytest units/hosts/laptop/tests -q
```

A NymVPN release is the one thing worth moving by hand:

```sh
uv run --locked --all-packages homelab-tooling refresh-pins laptop          # the base tag's current digest, informationally
uv run --locked --all-packages homelab-tooling refresh-pins laptop --check  # is there a newer NymVPN release?
uv run --locked --all-packages homelab-tooling refresh-pins laptop --write  # move that pin
```

then commit the `state/pins.env` change. The scheduled watcher opens an issue
when `--check` sees a newer release; it has nothing to say about the base.

## Runtime and remaining shell files

The final image copies the shared `units/python-base` runtime under
`/usr/libexec/homelab/python` and the workspace venv under `/usr/libexec/homelab/venv`,
with `/usr/libexec/homelab/venv/bin` first on the image `PATH`. bootc does not
project that image `ENV PATH` into host sessions, so `/usr/bin/homelab-tooling`
is a thin shim for the operator CLI. Every host command invokes that installed
venv Python; there is no distro Python dependency and no
`PYTHONPATH`/tooling-source-tree assumption. Runtime logic lives in Python under
`src/homelab/laptop/`.

Only these thin POSIX shims remain under `state/`, and each is documented here
with its reason:

| Shell file | Reason |
| --- | --- |
| `state/rootfs/usr/libexec/bootc-update-reminder` | execs `/usr/libexec/homelab/venv/bin/python -m homelab.laptop.bootc_update_reminder`; the user unit's fixed `ExecStart=` path needs a tiny shell entrypoint after `/usr` is mounted |
| `state/rootfs/usr/libexec/dp-edid-reprobe` | execs `/usr/libexec/homelab/venv/bin/python -m homelab.laptop.dp_edid_reprobe`; fixed early-systemd `ExecStart=` path before greetd |
| `state/rootfs/usr/libexec/firewall-zones` | execs `/usr/libexec/homelab/venv/bin/python -m homelab.laptop.firewall_zones`; fixed unit `ExecStart=` path before firewalld |
| `state/rootfs/usr/bin/homelab-tooling` | execs `/usr/libexec/homelab/venv/bin/python -m homelab.tooling.cli "$@"`; bootc does not apply the image `ENV PATH` to host sessions, so `/usr/bin` makes the operator CLI reachable in every shell |
| `state/rootfs/usr/bin/start-session` | execs `/usr/libexec/homelab/venv/bin/python -m homelab.laptop.session`; greetd invokes the fixed wrapper path for the session |
| `state/scripts/sysext-update.sh` | execs `/usr/libexec/homelab/venv/bin/python -m homelab.tooling.cli sysext-update "$@"`; copied to `/usr/libexec/sysext-update` for the rendered sysext units |

## Updates

The laptop never reboots itself. The image follows
`ghcr.io/smores56/homelab/laptop:latest` and stages whatever that tag names:
the rendered `image-update.service` runs `bootc upgrade`, and on this host it
takes no argument (`units/platform/state/hosts.d/laptop.env` sets `PLANE_UPGRADE_ARGS` empty), so
the run stages a deployment and returns. `image-update.timer` is the one
trigger: `OnCalendar=daily` and `Persistent=true`, because a laptop that is shut
or asleep at its window is the normal case rather than an outage.
`ostree-finalize-staged` applies the staged deployment at the next shutdown a
person asked for, and relinks the SELinux policy store while it does, so a moved
`policy.35` mtime after that shutdown is expected and is not a local write.

The base's own updaters are both masked at build time. The vendor
`bootc-fetch-apply-updates.timer` is `bootc upgrade --apply` an hour after boot
and again every 8h with jitter, mid-session into the disk's FIDO2 prompt, and
rpm-ostree's automatic timer would race it for the same deployment. One updater,
one window, and it is the fleet's rule: the laptop's render passes no argument
where the servers pass `--apply`.

A staged deployment waits for a person, so the session has to say so.
`bootc-update-reminder.service` is a user unit enabled globally at build time --
greetd's autologin session is not a login shell, so `/etc/profile.d` would never
run for the only user this laptop has -- and at the start of every session it
reads `rpm-ostree status`, shows a `notify-send` reminder naming the version
`image-update` staged, and writes the marker the prompt reads:

| Marker | Content |
| --- | --- |
| `~/.local/state/bootc-update-pending` | `version=<staged version>` and `command=sudo systemctl reboot` |

Nothing else writes that file, and the reminder removes it as soon as
`rpm-ostree status` shows no staged deployment, so the prompt can never ask for a
reboot that would do nothing.

Only a publish and a reboot prove the live half (SDLC #1020):

```sh
systemctl list-timers image-update.timer       # the next daily window
systemctl cat image-update.service             # one ExecStart, and it omits --apply
rpm-ostree status                                 # a staged deployment, booted one unchanged
uptime -s                                         # the session that staged it survived
cat ~/.local/state/bootc-update-pending           # what the fresh session was told
```

`runbook.md` walks the same thing with a hand at the keyboard.

## The compositor's runtime extension

Umbriel, its portal, Ghostty, Luciole and the GTK3 dark base are a signed system
extension, not image content (SDLC #1265). The image keeps the login contract
(greetd, `start-session`, the `/etc/umbriel/config.toml` symlink) and the Fedora
dependency closure the packages link against; the extension carries
`/usr/bin/umbriel`, the portal, the user units, the fallback config,
`/usr/bin/ghostty`, `/usr/bin/luciole` and `adw-gtk3-theme`. A compositor,
terminal or extension payload update is therefore two things the laptop does on
its own -- the scheduled publish and the next fetch -- plus one login for the
compositor, with no image build and no reboot.

The GUI apps Flathub ships are user Flatpaks declared in the desktop-linux mise
profile, not extension or image packages. The profile adds the user Flathub
remote, installs Bazaar as the storefront and the desktop app set, and manages
the `dev.mise.flatpak-update-timer.timer` user timer whose service runs
`flatpak update --user --noninteractive --assumeyes` daily; `XDG_DATA_DIRS`
exposes the user and system Flatpak desktop entries to the session. Luciole is
the default `inode/directory` handler and the FileChooser portal backend; the
dotfiles `portals.conf` selects `luciole;gtk` for that interface and keeps
`default=umbriel;gtk` for the others. Fastmail is one of those Flatpaks: it is
the default mailto, calendar-file and webcal handler and the `Mod+E`/`Mod+C`
app. Noctalia's calendar keeps its Fastmail CalDAV file credential. A udev rule
in the extension marks the image's loop partitions and dm-verity mappers
`UDISKS_IGNORE`, so Luciole's devices view lists real drives and not the
read-only volumes every update leaves behind.

The single `laptop.sysext.raw` stream is also the home of the native 1Password
and Zen apps: `design:credential-boundary` owns both, and both ride the
extension under `/opt`. 1Password comes from the pinned vendor RPM in
`state/sysext/1password.env` (its app under `/opt/1Password`, the `/usr/bin` symlinks
and its desktop file and icons); the image keeps the PAM/polkit/sysusers
contract, the polkit action, the browser allowlist and its Fedora dependency
closure. Zen rides it under `/opt/zen` with its launcher, desktop entry,
icons, native-messaging manifests and force-install policy, staged from
`state/sysext/zen.env`. OpenCode remains the separate self-updating AppImage
under `~/.local/opt/opencode-desktop`.

### Recipe

`units/hosts/laptop/state/sysext/stage.sh --host laptop --out build/sysext` copies the
`payload.tsv` rows into a `/usr` tree: `<source from the repository root>
<path in the payload>`, tab-separated; a destination ending in `/` keeps the
source's basename and every destination is under `/usr`. `check-boundary.sh`
holds that table to the image boundary: it refuses a row the image also
installs, a row or Quadlet unit in the host's deploy wait list
(`deploy-units.txt`, which carries greenboot's required set), and an image
Quadlet whose unit is not the boot path, because the extension merges above
`/usr` and `/opt`.

The package table (`packages.txt`) resolves its current signed RPMs at publish
time: `terra-pair.sh` writes the resolved set to `laptop.nevra`, and
`rpm-payload.sh` extracts each verified RPM's `/usr` and optional `/opt` trees
into the same payload directory, dropping `/etc`, `/var` and `/run`. `stage.sh`
layers the repository's `/usr`-only rows over that tree so an authored file wins
over the RPM's copy while the `/opt` hierarchy keeps the package's modes and
symlinks. Pinned releases outside an RPM are staged before those rows:
`zellij-payload.sh` from `state/sysext/zellij.env`; `onepassword-payload.sh` from
`state/sysext/1password.env` (verifying its URL, sha256 and RPM signature,
extracting `/usr` and `/opt` through `rpm-payload.sh`, reproducing the RPM
`%post`'s `/usr/bin` symlinks and MCP backwards-compat alias, applying
`chrome-sandbox` 4755 and the helper groups that a sysext build never runs,
without shipping the vendor auto-update repo); and `zen-payload.sh` from
`state/sysext/zen.env` (verifying the tarball and landing
`/opt/zen`, its `/usr/bin/zen` launcher, desktop entry, icons,
force-install policy and native-messaging manifests). The payload carries files
only: the laptop has no unit or Quadlet rows to stage, so there are no unit
lists, Quadlet digests or apply hooks.

### Labels

`label.sh` runs between staging and packing. `systemd-sysext` merges files
verbatim and never relabels them, and a merged directory takes the extension's
label over the host's: a payload built without the target's policy downgrades
`/usr/lib` and every directory it touches. The labels are read from the target's
own `file_contexts` with `matchpathcon` and written with `setfattr`; every shipped
inode under `/usr` and an optional `/opt` tree is checked against the label the
policy assigns it, and the recipe fails rather than publish a payload the policy
does not cover. The staging tree lives beside `--out`, not on `/tmp`: the
`security.selinux` xattr is what a container's overlay refuses and the caller's
filesystem stores.

### Build

```sh
units/hosts/laptop/state/sysext/build.sh --host laptop --source build/sysext/payload \
  --out /tmp/sysext --key verity-key.pem --cert verity-cert.pem \
  --release-image quay.io/fedora/fedora-bootc:45
```

`--source` is a `/usr` tree (it must contain `usr/`); an optional `opt/` tree is
copied with it and labeled with the rest of the stage. The recipe adds
`usr/lib/extension-release.d/extension-release.laptop` from the host facts in
`units/platform/state/hosts.d/`, runs `systemd-repart --make-ddi=sysext`, and
writes `laptop.sysext.raw`. The verity signature is inside the DDI, so the
release asset is transport only; the host's merge verifies authorship. No host
image ships a signed baseline DDI.

**Publish.** `.github/workflows/publish-laptop-sysext.yml` runs at 00:30, 06:30,
12:30 and 18:30 UTC, half an hour behind Terra's own rebuilds, and on demand. The
shared definition validates the host and runs `check-boundary.sh`, resolves the
current signed package set from the release repos and Terra's repodata (a NEVRA
URL is pruned, so a pin rots), stages the pinned 1Password RPM through
`units/hosts/laptop/state/sysext/onepassword-payload.sh` (which
verifies its URL, sha256 and signature, extracts `/usr` and `/opt`, and
reproduces the RPM `%post`'s symlinks, setuid sandbox and setgid helper groups
without shipping the vendor repo), stages the pinned Zellij release, stages the
pinned Zen tarball into `/opt/zen` with its launcher, icons and policy,
and compares the set and input digest (`payload-inputs.sh`, which covers every
file under `units/hosts/laptop/state/sysext/`, the manifest sources and host facts)
with the `laptop.nevra` line published beside the DDI: an unchanged set builds
nothing. A moved payload runs `ldd` against the published laptop image before
signing, so an update that grew a library the image lacks fails the publish
instead of the login. The build takes `file_contexts` from the Fedora release
the host runs, stages, labels and builds the DDI in a privileged step, and signs
with `SYSEXT_VERITY_KEY` and `SYSEXT_VERITY_CERT` from the `server-image`
environment. It publishes the prerelease `sysext-laptop-latest` with
`laptop.sysext.raw`, `laptop.sysext.raw.sha256` and `laptop.nevra`, and never
runs for a pull request: the key is a secret and the release write is a
push-path action.

**Acquisition.** A boot whose merged tree does not carry `/usr/bin/start-umbriel`
fetches the extension before greetd starts: `sysext-first-boot.service`
is conditioned on that capability, runs `/usr/libexec/sysext-update` under a
five-minute bound, and greetd is ordered behind it. The DDI lands on persistent
`/var`, so every later boot merges it with no network at all and the condition
is false. A boot that cannot fetch -- no network, or a fetch that overruns the
bound -- starts `start-session`, which runs `/bin/sh -l` as `smores`, and the
04:00 timer tries again; nothing needs a hand. There is no baseline copy in the
image: the fetch is the acquisition.

**Apply.** There is no apply hook and no unit list: the payload is files and
binaries under `/usr` and `/opt`, not units to start. The nightly merge replaces
`/usr` under a live session, the session keeps the compositor it started with,
and the next login runs the new one. `systemctl restart greetd` applies it
immediately, from a TTY.

`sysext-update.timer` runs `homelab.tooling.cli sysext-update` for the host's
`SYSEXT_ONCALENDAR`: on the timer it fetches the release, checks the published
sha256 and leaves the installed image untouched when the digest did not move,
verifies the extension's release file matches this host's os-release before
moving the rollback, installs the new DDI atomically beside
`laptop.sysext.raw.prev`, merges with
`systemd-sysext refresh --image-policy=root=signed`, and probes the merged
release file. `sysext-boot.service` runs the same program with `--boot`: it
merges the image already on disk, fetches nothing, and probes the merged release
file.

**Recovery.** The merge verifies the DDI's verity signature against the trust
anchor the image ships, so a bad or unsigned DDI does not merge and the shell
starts. A fetch that replaced an installed image keeps the previous one at
`/var/lib/extensions/laptop.sysext.raw.prev`; copy it back and refresh:

```sh
sudo cp /var/lib/extensions/laptop.sysext.raw.prev \
  /var/lib/extensions/laptop.sysext.raw
sudo systemd-sysext refresh --always-refresh=yes --image-policy=root=signed
```

then log out and in again (or, from a TTY, `sudo systemctl restart greetd`). A
host that has only ever had one image installed has no `.prev`: delete the file
and the next boot's fetch replaces it. No bootc action is involved either way:
the extension is not a deployment, and `bootc rollback` does not move it.
`runbook.md` section 7 walks the same steps with a hand at the keyboard.

**The Fedora release gap.** `extension-release.laptop` carries `ID=fedora`,
`VERSION_ID=45` and `ARCHITECTURE`, and systemd matches all three as exact
strings. A Fedora release upgrade (or a different architecture) makes the
installed DDI silently not merge, so the first boot of the new release reaches
the shell until `SYSEXT_RELEASE_IMAGE` (and the base in
`units/hosts/laptop/state/pins.env`) names the new release, that push publishes the new
release's extension, and the timer installs it. That gap is the accepted cost of not binding a DDI to a base
digest; the same gap exists on the way back.

## Package sources

The image installs from the Fedora 45 repositories configured in the base tag it
builds from. Because the base is a tag, the kernel, glibc and systemd are
whatever that tag resolved to at build time, and packages added here resolve
from Fedora 45 updates at the same moment; the image's
`org.opencontainers.image.base.digest` label and its
`/usr/share/image-manifest/package-manifest` are how a given build is identified
after the fact.

Five exceptions, all absent from Fedora:

- NymVPN publishes no RPM (`.deb`, AUR, AppImage, Flatpak and a shell installer
  only), so the Containerfile vendors the pinned release tarball: the daemon and
  the CLI, checked against the per-architecture sha256 in `pins.env`.
  `homelab-tooling refresh-pins` is what moves that pin.
- 1Password publishes an RPM but no Fedora package, and its Flatpak cannot use
  system authentication, the browser link or the SSH agent. The native,
  hash-pinned stable-channel RPM is a payload of the laptop sysext under
  `/opt/1Password`, pinned in `state/sysext/1password.env`; the image installs its
  Fedora dependency closure and owns the PAM/polkit/sysusers contract, policy
  and browser allowlist. The vendor auto-update repo is never shipped, so the
  sysext pin is the update path.
- Zen Browser publishes no RPM. The laptop's runtime extension unpacks its
  hash-pinned release tarball into `/opt/zen` because a Flatpak browser cannot
  connect to the native 1Password app; Zen uses its `~/.zen` profile. The
  version, tarball URL and sha256 live in `state/sysext/zen.env`, and
  `units/hosts/laptop/state/sysext/zen-payload.sh` stages the tree, `/usr/bin/zen`,
  desktop entry, icons, force-install policy and native-messaging manifests at
  publish time. The image installs none of it.
- Zellij publishes no RPM, but upstream 0.46.1 ships the desktop terminal
  (`zellij terminal`): the extension stages the upstream GNU tarball.
  `state/sysext/zellij.env` pins the release, the publish verifies it against the
  `.sha256sum` the release published beside it, and the image installs no
  zellij. The custom zellij-build line is no longer used.
- Umbriel, its portal, Ghostty and Luciole ship no Fedora package; they come
  from Terra. The nightly Umbriel/portal pair, Ghostty and stable Luciole ride
  the runtime extension, and the image owns only their Fedora dependency
  closure (`gtk4-layer-shell`, `ncurses-term`, `gvfs` and `udisks2`) so the
  publish's `ldd` gate passes. Ghostty's palette, font and opacity are a
  dotfile; Luciole is the default directory handler and FileChooser backend.

ImageMagick and jq come from Fedora; the compositor, portal, Ghostty, Luciole,
`adw-gtk3-theme` and the pinned 1Password and Zen apps ride the extension. Bazaar,
Fastmail, MuseScore Studio and the other GUI apps are user Flatpaks. Old native app data and the
retired Obsidian and GIMP AppImages are left in place until the fresh-install
verification in
[`runbook.md`](runbook.md#10-fresh-install-flatpak-cutover-and-verification)
confirms the replacements.
