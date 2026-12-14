# The laptop image (`hosts/laptop`)

The bootc image for the smorespro laptop: Fedora's minimal `fedora-bootc` base
plus an Umbriel session with the Noctalia shell. Built, signed, and published to
`ghcr.io/smores56/homelab/laptop` by `.github/workflows/publish-laptop-image.yml`.

This host tree was its own repository, `smorespro-image`, until SDLC #1011
merged it into `homelab`; the merge commit carries that repository's
history, so `git log --follow` on any file here reaches it. The migration
runbook is [`switch.md`](switch.md).

The design and the task graph live in the private ledger: `sdlc show 732`.

## Contract

| File | Owns |
| --- | --- |
| `pins.env` | every external reference this file owns: the `FEDORA_VERSION` knob the base tag follows, the NymVPN pin a refresh edits, and the manual 1Password and Waterfox pins. The shared CI pins (cosign) keep one copy in `infra/lib/pins.env`; the terminal's release is the extension's pin in `sysext/zellij.env` |
| `Containerfile` | the derived image: one explicit package set, RPM Fusion's Steam and Discord, the hash-pinned 1Password RPM and Waterfox tarball, config copy, unit enables, `bootc container lint` |
| `rootfs/` | files copied into `/`: greetd autologin, portal override, the NymVPN unit and its polkit action, the Tailscale operator unit, the `login`, `sudo` and `polkit-1` PAM stacks, the shared FIDO2 mapping all three read, the 1Password policy and browser allowlist, the native Waterfox desktop entry and native-messaging manifests, and the session-start reminder |
| `sysext/` | the runtime extension's payload (SDLC #1265): `payload.tsv` for the files this repository authors (the fallback Umbriel config), `packages.txt` for the extension package set (the Umbriel pair, Ghostty, Krita, VLC, Transmission and the GTK3 dark base), `zellij.env` for the terminal release, and `usr/` for the authored files themselves |
| `infra/scripts/build-image.sh laptop` | at the repository root, beside every other host's: the local build, which never pushes or signs. The build context is the repository root, because the signature policy, its host registry table, the public key and the sudoers gate are in `infra/lib/` |
| `infra/scripts/refresh-pins.sh laptop` | also at the repository root: resolves the NymVPN release and prints the base tag's current digest; `--check` for the watcher, `--write` to move the NymVPN pin |
| runbook.md | the steps only a hand at the keyboard can do: token enrolment for the disk keyslot, rotating the shared FIDO2 mapping used by login, sudo and polkit, the reboot that applies a staged update, and the compositor extension's inspection and rollback |
| `check.sh` + `check/` | the one driver and its per-subject sections: static checks over the files above; `hosts/laptop/tests/laptop-image.bats` runs the driver in CI whenever the laptop tree changes |
| `switch.md` | the pre-bootc migration runbook: keep a way back, verify the digest against the shipped policy, switch, first-boot checklist, and the pull-failure escape hatch |

## Rules

- The image is self-contained for the login, not for the desktop. The fallback
  Umbriel config (`sysext/usr/share/umbriel/config.toml`, behind the
  `/etc/umbriel/config.toml` symlink) starts only what this Containerfile
  installs, so a host that has never seen `dotfiles` still gets a usable session;
  `dotfiles` layers an interactive environment on top, and nothing here reads
  it. The compositor and the portal themselves arrive with the extension, and
  `start-session` falls back to a login shell when it is not there.
- The base tracks the `fedora-bootc` release tag (`FEDORA_VERSION=45` in
  `pins.env`), not a digest. Quay garbage-collects the manifests behind
  that tag within hours, so a pinned digest rots into `manifest unknown`: three
  build failures in one day is what moved this repository off pinning. Each
  build resolves the tag and records the result in the
  `org.opencontainers.image.base.digest` label, so every published image still
  says exactly which base it was built on. The trade is deliberate: two builds
  of the same commit can differ in base packages, so the base is not
  reproducible. What stands in for that is `check.sh`, the cosign
  signature on the image this repository builds, and `bootc rollback` on the
  laptop.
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
changes, and a change to `hosts/laptop/**` is what publishes a new image. The
base needs no refresh step: the next build picks up whatever
`fedora-bootc:${FEDORA_VERSION}` resolves to, and the digest it got is on the
image. The compositor's extension is the one artifact with a cadence of its own
(below).

A NymVPN release is the one thing worth moving by hand:

```sh
infra/scripts/refresh-pins.sh laptop          # the base tag's current digest, informationally
infra/scripts/refresh-pins.sh laptop --check  # is there a newer NymVPN release?
infra/scripts/refresh-pins.sh laptop --write  # move that pin
```

then commit the `pins.env` change. The scheduled watcher opens an issue
when `--check` sees a newer release; it has nothing to say about the base.

## Updates

The laptop never reboots itself. The image follows
`ghcr.io/smores56/homelab/laptop:latest` and stages whatever that tag names:
the rendered `image-update.service` runs `bootc upgrade`, and on this host it
takes no argument (`infra/lib/hosts.d/laptop.env` sets `PLANE_UPGRADE_ARGS` empty), so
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

Umbriel, its portal, Ghostty and the desktop apps are a signed system extension,
not image content (SDLC #1265). The image keeps the login contract (greetd,
`start-session`, the `/etc/umbriel/config.toml` symlink) and the Fedora
dependency closure the packages link against; the extension carries
`/usr/bin/umbriel`, the portal, the user units, the fallback config,
`/usr/bin/ghostty` and the desktop apps. A compositor, terminal or app update is
therefore two things the laptop does on its own -- the scheduled publish and the
next fetch -- plus one login for the compositor, with no image build and no
reboot.

The same extension carries the desktop apps: Krita, VLC, Transmission and
`adw-gtk3-theme`. Their main RPMs ship no `/etc` defaults and no GSettings
schemas, so the extension can own them; the image installs only their Fedora
dependency closure. `adw-gtk3-dark` is the GTK3 dark base. Thunar is the file
manager and stays in the image, with tumbler: both ship `/etc/xdg` defaults.
Thunderbird and Evince stay there too: Thunderbird ships `/etc` defaults and
Evince needs a compiled GSettings schema. A udev rule in the extension marks the
image's loop partitions and dm-verity mappers `UDISKS_IGNORE`, so Thunar's
Devices lists real drives and not the read-only volumes every update leaves
behind.

**Publish.** `.github/workflows/publish-laptop-sysext.yml` runs at 00:30, 06:30,
12:30 and 18:30 UTC, half an hour behind Terra's own rebuilds, and on demand. The
shared definition resolves the current signed package set from the release
repos and Terra's repodata (a NEVRA URL is pruned, so a pin rots), verifies the
RPM signature and sha256, extracts `/usr` only, and compares the set with the
`laptop.nevra` line published beside the DDI: an unchanged set builds nothing. A
moved package set runs `ldd` against the published laptop image before signing,
so a nightly that grew a library the image lacks fails the publish instead of
the login.

**Acquisition.** A boot whose merged tree does not carry `/usr/bin/start-umbriel`
fetches the extension before greetd starts: `sysext-first-boot.service`
is conditioned on that capability, runs `/usr/libexec/sysext-update` under a
five-minute bound, and greetd is ordered behind it. The DDI lands on persistent
`/var`, so every later boot merges it with no network at all and the condition
is false. A boot that cannot fetch -- no network, or a fetch that overruns the
bound -- starts `start-session`, which runs `/bin/sh -l` as `smores`, and the
04:00 timer tries again; nothing needs a hand. There is no baseline copy in the
image: the fetch is the acquisition.

**Apply.** `SYSEXT_APPLY=0`: nothing in the payload is a file a running service
has already read. The nightly merge replaces `/usr` under a live session, the
session keeps the compositor it started with, and the next login runs the new
one. `systemctl restart greetd` applies it immediately, from a TTY.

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
`hosts/laptop/pins.env`) names the new release, that push publishes the new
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

Six exceptions, all absent from Fedora:

- NymVPN publishes no RPM (`.deb`, AUR, AppImage, Flatpak and a shell installer
  only), so the Containerfile vendors the pinned release tarball: the daemon and
  the CLI, checked against the per-architecture sha256 in `pins.env`.
  `infra/scripts/refresh-pins.sh` is what moves that pin.
- 1Password publishes an RPM but no Fedora package, and its Flatpak cannot use
  system authentication, the browser link or the SSH agent. The image installs
  the native, hash-pinned stable-channel RPM; `rootfs/` replaces the generated
  policy and browser allowlist with this host's user and Waterfox. The pin is
  manual.
- Waterfox publishes no RPM. The image unpacks its hash-pinned release tarball
  into `/opt/waterfox` because a Flatpak browser cannot connect to the native
  1Password app; the same `~/.waterfox` profile the Flatpak used carries over.
  The pin is manual.
- Zellij publishes no RPM, but upstream 0.46.1 ships the desktop terminal
  (`zellij terminal`): the extension stages the upstream GNU tarball.
  `sysext/zellij.env` pins the release, the publish verifies it against the
  `.sha256sum` the release published beside it, and the image installs no
  zellij. The custom zellij-build line is no longer used.
- Ghostty publishes no Fedora package. It rides the runtime extension with
  Zellij, and the image installs its Fedora dependency closure (`gtk4-layer-shell`
  and `ncurses-term`) so the publish's `ldd` gate passes. Its palette, font and
  opacity are a dotfile.
- Steam and Discord are RPM Fusion nonfree packages. The image installs the
  release package to trust the repo, installs `steam`, `steam-devices` and
  `discord`, then removes the release package; the 32-bit closure and the udev
  rules stay. Both clients update themselves after that.

ImageMagick and jq come from Fedora; the desktop apps and preview stack ride
the extension, while Thunderbird and Evince stay in the image.
