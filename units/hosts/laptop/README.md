# The laptop unit (`units/hosts/laptop`)

The bootc image for the smorespro laptop: Fedora's minimal `fedora-bootc` base
plus an Umbriel session with the Noctalia shell. Built, signed, and published to
`ghcr.io/smores56/homelab/laptop` by `.github/workflows/publish.yml`.

This host tree was its own repository, `smorespro-image`, until SDLC #1011
merged it into `homelab`; the merge commit carries that repository's
history, so `git log --follow` on any file here reaches it.

The design and the task graph live in the private ledger: `sdlc show 732`.

## Contract

| File | Owns |
| --- | --- |
| `state/pins.env` | every external reference this image owns: the `FEDORA_VERSION` knob the base tag follows. The shared CI pins (cosign) keep one copy in `units/platform/state/pins.env`; the runtime layers' pins are `state/sysext/layers/laptop-credential-apps/1password.env` and `zen.env`, and `state/sysext/layers/laptop-network/tailscale.env`. User tools and desktop Flatpaks are declared and locked in the dotfiles mise profiles |
| `image/modules.txt` + `image/fragments/` | the host's module selection and host-specific Containerfile deltas; `homelab-tooling` renders them with the shared template and selected modules into a temporary build context at build time (no Containerfile is committed). The derived image keeps the boot/login/network/firmware contract, the Flatpak client with its masked system helper, config copy, unit enables and `bootc container lint`; the desktop/session runtime stack and its dependency closure live in the sysext layers, never the image. It consumes the published `units/python-base` runtime and builds the workspace venv in a `python-runtime` stage |
| `state/rootfs/` | files copied into `/`: greetd autologin, portal override, the key-only root sshd drop-in and public/tailnet firewalld zones for the Warpgate target, the `login`, `sudo` and `polkit-1` PAM stacks, the shared FIDO2 mapping all three read, the 1Password sysusers, policy and browser allowlist, the boot tmpfiles, and the thin POSIX shims for the runtime modules |
| `state/systemd/` | the laptop's image-owned controller units copied to `/usr/lib/systemd/system/`: `materia-update.service`/`materia-update.timer` for the rootful Materia host and `tailscale-up.service` for the operator-staged tailscale auth key |
| `state/sysext/` | the laptop's four runtime system-extension layers (SDLC #1265): `layers/laptop-desktop-runtime`, `layers/laptop-session-apps`, `layers/laptop-credential-apps` and `layers/laptop-network`, each with its own `manifest.toml`, `payload.tsv`, `packages.txt` and pins/authored files (`1password.env`, `zen.env`, `zen/distribution/policies.json`, `tailscale.env`); the shared recipe scripts live in `units/platform/state/sysext/` and the laptop scripts are compatibility entry points. `publish.yml` / `publish-sysext.yml` stage and sign each layer as `<host>-<layer>.sysext.raw` with its own release stream, digest and `.prev` |
| shared `units/platform/state/modules/sysext-support/` | the verity trust anchor, signed `systemd-sysext` drop-in, `/usr/libexec/sysext-update` shim, updater/first-boot units and rendered per-host layer config; selected by every host |
| `src/homelab/laptop/` | the host Python package: runtime modules `bootc_update_reminder.py`, `dp_edid_reprobe.py`, `firewall_zones.py` and `session.py`, plus the static check driver `check.py` |
| `tests/` | broad behavior pytest suites over the image, sysext recipe, pins, runtime modules and shell-shim contracts |
| `homelab-tooling build-image laptop` | at the repository root, beside every other host's: the local build, which renders the host into a temporary context and never pushes or signs. The temporary context carries the selected module sources, the host fragments and every COPY source the rendered image names |
| `homelab-tooling refresh-pins laptop` | also at the repository root: resolves the moving base tag and prints its current digest, or reports it with `--check`; it never writes a pins file |
| `runbook.md` | the steps only a hand at the keyboard can do: token enrolment for the disk keyslot, rotating the shared FIDO2 mapping used by login, sudo and polkit, the reboot that applies a staged update, the compositor extension's inspection and rollback, the image rebuild/publish/stage rollout, the fresh-install Flatpak verification, and the Warpgate root-target rollout, firewall/key checks and proof sequence (§12) |
| `python3 -m homelab.laptop.check` | the one static-check driver (also runnable as `uv run --locked --all-packages python3 -m homelab.laptop.check` from the repository root); the pytest suite under `tests/` checks its behavior and the unit invariants whenever the laptop tree changes |

## Rules

- The image is self-contained for the login, not for the desktop. The fallback
  Umbriel config (`state/sysext/layers/laptop-session-apps/usr/share/umbriel/config.toml`,
  behind the `/etc/umbriel/config.toml` symlink) starts only what the image and
  runtime layers install, so a host that has never seen `dotfiles` still gets a
  usable session; `dotfiles` layers an interactive environment on top, and
  nothing here reads it. The compositor and the portal themselves arrive with
  the session layer, and `start-session` (the thin shim for
  `homelab.laptop.session`) falls back to a login shell when it is not there.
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

## Materia host

The laptop is a Materia host, not an exception: it runs the rootful Podman
socket, the `materia-update.service`/`materia-update.timer` controller and the
central runtime vault on the same terms as smortress and the edge. The image
module selection keeps `materia-runtime` and `container-policy`, builds the
`bin_t` label for `/var/lib/materia/scripts`, installs `policycoreutils` and
`podman`, and selects no `boot-secrets` module and no boot-vault module. The controller pulls
`https://github.com/smores56/homelab` at `units/materia/state` after
`network-online.target`, decrypts the central vault with SOPS using the
operator-staged, root-only machine age identity at `/var/lib/homelab/age/keys.txt`,
and writes `/var/lib/materia/first-sync.complete` only after a successful sync.
`tailscale-up.service` reads the operator-staged tailscale auth key at
`/etc/homelab/tailscale-authkey` as a systemd credential and writes
`/var/lib/homelab/tailscale-enrolled` after a successful join. Neither key nor
the first-sync marker ever enters the image.

The shared `principals` component declares the laptop's `agent` principal,
private home, linger, subordinate IDs and ACLs, and the laptop's native
`agent-laptop` Materia component seeds the rootless agent-coding Quadlet,
pinned mise tools, one-coordinator plugin, credential-free OpenCode config and
its `agent-laptop-coding-password` secret, plus the secret-free
agentgateway/MCP relay for the reviewed GitHub and TinyFish MCP tools; it
contains no server-only assistant, local model or collector. The
controller is intentionally not ordered against greetd, so network unavailability
or a failed sync leaves the local shell and login usable; the persistent timer
and `sudo systemctl start materia-update.service` retry it. Health and drift
checks are in `runbook.md` §13 and the static checks cover the manifest,
controller unit, staged keys and failure ordering.

## Rebuilds

Nothing rebuilds the image on a schedule. A build happens when this repository
changes, and a change to `units/hosts/laptop/**` is what publishes a new image. The
base needs no refresh step: the next build picks up whatever
`fedora-bootc:${FEDORA_VERSION}` resolves to, and the digest it got is on the
image. The compositor's extension is the one artifact with a cadence of its own
(below).

The image's Python runtime comes from the shared `units/python-base` base image
through the `python-runtime` stage: the selected `boot-helper-runtime` module
fragment takes `ARG PYTHON_BASE_IMAGE=ghcr.io/smores56/homelab/python-base:latest`,
stages only the tiny `units/boot-helper` package, runs `uv sync --frozen
--package homelab-boot-helper --no-dev --no-editable` into
`/usr/libexec/homelab/venv`, and copies `/usr/libexec/homelab/python` plus that
venv into the final image with the venv on `PATH`. No `check*.py` module or full
`homelab-tooling` package reaches the venv or image. Publish the matching
python-base image when the shared runtime changes, then rebuild this image. The
static checks are:

```sh
uv run --locked --all-packages python3 -m homelab.laptop.check
uv run --locked --all-packages pytest units/hosts/laptop/tests -q
```

The base tag needs no refresh step. To see the digest the tag currently
resolves to:

```sh
uv run --locked --all-packages homelab-tooling refresh-pins laptop
uv run --locked --all-packages homelab-tooling refresh-pins laptop --check
```

Neither command writes anything; the laptop pins file carries only
`FEDORA_VERSION` and `BASE_IMAGE`, and the scheduled pin watcher is gone.

## Runtime and remaining shell files

The final image copies the shared `units/python-base` runtime under
`/usr/libexec/homelab/python` and the tiny boot-helper venv under
`/usr/libexec/homelab/venv`, with `/usr/libexec/homelab/venv/bin` first on the
image `PATH`. There is no `/usr/bin/homelab-tooling` and no distro Python
dependency or `PYTHONPATH`/tooling-source-tree assumption. The bootc reminder,
DP EDID re-probe, firewall zone install and session wrapper are standalone
POSIX shell; only `sysext-update.sh` execs the helper venv.

Only these runtime shell files remain under `state/`, and each is documented
here with its reason:

| Shell file | Reason |
| --- | --- |
| `state/rootfs/usr/libexec/bootc-update-reminder` | execs `/usr/libexec/homelab/venv/bin/python -m homelab.laptop.bootc_update_reminder`; the user unit's fixed `ExecStart=` path needs a tiny shell entrypoint after `/usr` is mounted |
| `state/rootfs/usr/libexec/dp-edid-reprobe` | execs `/usr/libexec/homelab/venv/bin/python -m homelab.laptop.dp_edid_reprobe`; fixed early-systemd `ExecStart=` path before greetd |
| `state/rootfs/usr/libexec/firewall-zones` | execs `/usr/libexec/homelab/venv/bin/python -m homelab.laptop.firewall_zones`; fixed unit `ExecStart=` path before firewalld |
| `state/rootfs/usr/bin/homelab-tooling` | execs `/usr/libexec/homelab/venv/bin/python -m homelab.tooling.cli "$@"`; bootc does not apply the image `ENV PATH` to host sessions, so `/usr/bin` makes the operator CLI reachable in every shell |
| `state/rootfs/usr/bin/start-session` | execs `/usr/libexec/homelab/venv/bin/python -m homelab.laptop.session`; greetd invokes the fixed wrapper path for the session |
| `units/platform/state/sysext/sysext-update.sh` | execs `/usr/libexec/homelab/venv/bin/python -m homelab.boot_helper.cli sysext-update "$@"`; copied to `/usr/libexec/sysext-update` by `sysext-support` for every host |
| `state/scripts/sysext-update.sh` | legacy compatibility entry point beside the shared updater shim; the image copies `units/platform/state/sysext/sysext-update.sh` through `sysext-support` |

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

## The compositor's runtime layers

The runtime plane is four signed system-extension layers, not image content
(SDLC #1265): `laptop-desktop-runtime` carries the non-login desktop/session
runtime stack and the shared Fedora closure (PipeWire/WirePlumber/ALSA, mesa/VA-API,
fonts, portals, GTK/NSS/at-spi/gdk-pixbuf/libdrm, keyring/libsecret,
power/thermald/upower/libinput, speech-dispatcher, xdg-user-dirs/utils, gvfs/udisks2,
xwayland, Noctalia/session libraries, the loop-hide udev rule and its tmpfiles);
`laptop-session-apps` carries Umbriel, `xdg-desktop-portal-umbriel`, the fallback
config, Noctalia, Luciole, `adw-gtk3-theme` and Ghostty;
`laptop-credential-apps` carries the native 1Password and Zen `/opt` trees,
launchers, icons, policies and native-messaging manifests; `laptop-network`
carries only Tailscale (the pinned binaries, daemon and operator units, and
state tmpfiles). The image keeps the login contract (greetd, `start-session`,
the `/etc/umbriel/config.toml` symlink) and the network/firmware boundary. A
compositor, terminal or extension payload update is therefore two things the
laptop does on its own -- the scheduled publish and the next fetch -- plus one
login for the compositor, with no image build and no reboot.

Zellij, jq, ImageMagick, wl-clipboard, Syncthing and the OpenCode CLI are mise
user tools declared in the dotfiles global and Linux tool tables (`github:sst/opencode`,
which replaces the removed `ubi:sst/opencode` backend). Syncthing is
also rendered as the `desktop-linux` user service `dev.mise.syncthing.service`
(`mise bootstrap` installs it from `~/.local/share/mise/shims/syncthing`) rather
than an image package or a global enablement. Ghostty is not on Flathub (the
spike found no `com.mitchellh.ghostty` appstream entry), so it stays in
`laptop-session-apps` with `ghostty-terminfo`; the fallback terminal binding is
`spawn ghostty`.

The GUI apps Flathub ships are user Flatpaks declared in the desktop-linux mise
profile, not extension or image packages. The profile adds the user Flathub
remote, installs Bazaar as the storefront and the desktop app set (including
`ai.opencode.opencode` for OpenCode desktop), and manages
the `dev.mise.flatpak-update-timer.timer` user timer whose service runs
`flatpak update --user --noninteractive --assumeyes` daily; `XDG_DATA_DIRS`
exposes the user and system Flatpak desktop entries to the session. Luciole is
the default `inode/directory` handler and the FileChooser portal backend; the
dotfiles `portals.conf` selects `luciole;gtk` for that interface and keeps
`default=umbriel;gtk` for the others. Fastmail is one of those Flatpaks: it is
the default mailto, calendar-file and webcal handler and the `Mod+E`/`Mod+C`
app. Noctalia's calendar keeps its Fastmail CalDAV file credential. The desktop-runtime layer's udev rule marks the image's loop partitions and
dm-verity mappers `UDISKS_IGNORE`, so Luciole's devices view lists real drives
and not the read-only volumes every update leaves behind. It belongs to the
system runtime layer rather than an app layer; the updater reloads udev and
retriggers block devices after a changed desktop-runtime merge, and the runbook
documents the manual reload.

`laptop-credential-apps` is the home of the native 1Password and Zen apps:
`design:credential-boundary` owns both, and both ride the layer under `/opt`.
1Password comes from the pinned vendor RPM in
`state/sysext/layers/laptop-credential-apps/1password.env` (its app under
`/opt/1Password`, the `/usr/bin` symlinks and its desktop file and icons); the
image keeps the PAM/polkit/sysusers contract (including the fixed 1500/1501
helper GIDs), the polkit action, the browser allowlist and `rpm-payload.sh`
preserves the setuid/setgid modes while `build.sh` labels every layer from the
target SELinux policy. Zen rides it under `/opt/zen` with its launcher, desktop
entry, icons, native-messaging manifests and force-install policy, staged from
`state/sysext/layers/laptop-credential-apps/zen.env`. OpenCode desktop is the
Flathub `ai.opencode.opencode` app declared in the `desktop-linux` mise profile;
its old AppImage launcher, seed helper and icons are absent entries removed by
an apply, and the image no longer carries FUSE 2. Its Flathub sandbox shares
home, `/media`, `/mnt`, `/run/media` and the network, runs shell commands in the
sandbox (`flatpak-spawn --host` reaches host tools; disabling that is
`flatpak override --user --no-talk-name=org.freedesktop.Flatpak
ai.opencode.opencode`), and stores state in `~/.var/app/ai.opencode.opencode`;
extra filesystem or environment settings use `flatpak override --user
--filesystem=...` or `--env=...`.

### Recipe

`units/platform/state/sysext/stage.sh --host laptop --layer laptop-session-apps --out build/sysext`
resolves the named layer manifest and copies its `payload.tsv` rows into a
`/usr` tree: `<source from the repository root> <path in the payload>`,
tab-separated; a destination ending in `/` keeps the source's basename and every
destination is under `/usr` or `/opt` (`/etc` is forbidden). Each layer has its
own host-qualified asset `<host>-<layer>.sysext.raw`,
`extension-release.<host>-<layer>`, release stream and `.prev`; `layer.py` and
the shared scripts enforce the convention. Check
`units/platform/state/sysext/check-boundary.sh --host laptop --image <Containerfile>`
loads every layer manifest and any generated payload file lists: it refuses a
path the image also installs, a file path shipped by another layer (directories
may overlap), a `/etc` path, a row or Quadlet unit in the host's deploy wait
list (`deploy-units.txt`, which carries greenboot's required set), and an image
Quadlet whose unit is not the boot path, because the extensions merge above
`/usr` and `/opt`. Collisions fail CI and publish.

The package table (`packages.txt`) resolves its current signed RPMs at publish
time: `terra-pair.sh` writes the resolved set to `<host>-<layer>.nevra`. The
`laptop-desktop-runtime` layer is the closure owner (`closure = true`): its
`terra-pair.sh --resolve --closure-dir --image-packages` invocation resolves the
dependency closure of every sibling layer's package table and extracts
transitive packages that neither a layer table nor the bootc image (its base
plus explicit image packages) already provides, while sibling layers extract
only their directly listed RPMs. `rpm-payload.sh` extracts each verified RPM's `/usr` and
optional `/opt` trees into the layer payload, dropping `/etc`, `/var` and
`/run`. `stage.sh` layers the repository's `/usr`-only rows over that tree so an
authored file wins over the RPM's copy while the `/opt` hierarchy keeps the
package's modes and symlinks. Pinned releases outside an RPM are staged before
those rows: `onepassword-payload.sh` from
`state/sysext/layers/laptop-credential-apps/1password.env` (verifying its
URL, sha256 and RPM signature, extracting `/usr` and `/opt` through
`rpm-payload.sh`, reproducing the RPM `%post`'s `/usr/bin` symlinks and MCP
backwards-compat alias, applying `chrome-sandbox` 4755 and the helper groups
that a sysext build never runs, without shipping the vendor auto-update repo);
`zen-payload.sh` from
`state/sysext/layers/laptop-credential-apps/zen.env` (verifying the tarball and
landing `/opt/zen`, its `/usr/bin/zen` launcher, desktop entry, icons,
force-install policy and native-messaging manifests); and `tailscale-payload.sh`
from `state/sysext/layers/laptop-network/tailscale.env` (verifying the tarball
and landing `/usr/bin/tailscale` and `/usr/bin/tailscaled`, with the daemon,
operator unit and tmpfiles authored in the network layer). The payloads carry
files and binaries only: unit lifecycle and enablement are declared by the layer
manifest metadata, `enable_units` and `enable_user_units`, never by an `/etc`
payload or apply hook. Scriptlet effects that RPM `%post`/`%preun` would run are
explicit: the desktop layer's `sysusers`, `tmpfiles` and `udev_reload` flags and
the network layer's `tmpfiles` flag run after a changed merge; setuid/setgid
modes survive cpio extraction and `label.sh` labels each layer with the target
policy before packing.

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
units/platform/state/sysext/build.sh --host laptop --layer laptop-session-apps \
  --source build/sysext/payload --out /tmp/sysext --key verity-key.pem \
  --cert verity-cert.pem --release-image quay.io/fedora/fedora-bootc:45
```

`--source` is a `/usr` tree (it must contain `usr/`); an optional `opt/` tree is
copied with it and labeled with the rest of the stage. The recipe resolves the
named layer manifest, adds
`usr/lib/extension-release.d/extension-release.<host>-<layer>` from the host facts in
`units/platform/state/hosts.d/` and the manifest's declared
`EXTENSION_RELOAD_MANAGER` / `EXTENSION_RESTART_UNITS` /
`EXTENSION_RELOAD_OR_RESTART_UNITS` metadata, labels the stage from the target
policy, runs `systemd-repart --make-ddi=sysext`, and writes
`<host>-<layer>.sysext.raw`. The verity signature is inside the DDI, so the
release asset is transport only; the host's merge verifies authorship. No host
image ships a signed baseline DDI.

**Publish.** `.github/workflows/publish.yml` runs at 00:30, 06:30,
12:30 and 18:30 UTC, half an hour behind Terra's own rebuilds, and on demand. Its
matrix invokes the shared definition once per layer (`laptop-desktop-runtime`,
`laptop-session-apps`, `laptop-credential-apps`, `laptop-network`). The shared
definition validates the host and runs `check-boundary.sh --host` (so every
layer manifest and generated payload is compared), resolves the current signed
package set from the release repos and Terra's repodata (a NEVRA URL is pruned,
so a pin rots), stages the pinned releases owned by that layer through
`onepassword-payload.sh`, `zen-payload.sh` and `tailscale-payload.sh`, and
compares the set and input digest
(`payload-inputs.sh`, which covers the layer manifest, the host source tree,
the shared `units/platform/state/sysext/` recipes, the manifest sources, host
facts and sibling package tables for the closure owner) with the `<host>-<layer>.nevra`
line published beside the DDI: an unchanged layer builds nothing. A moved payload
runs `ldd` before signing against the host image rootfs plus the closure layer's
payload, so an update that grew a library the runtime closure lacks fails the
publish instead of the login. The build takes `file_contexts`
from the Fedora release the host runs, stages, labels and builds the DDI in a
privileged step, and signs with `SYSEXT_VERITY_KEY` and `SYSEXT_VERITY_CERT`
from the `server-image` environment. It publishes the prerelease
`sysext-<host>-<layer>-latest` with `<host>-<layer>.sysext.raw`, `<host>-<layer>.sysext.raw.sha256`
and `<host>-<layer>.nevra`, and never runs for a pull request: the key is a secret and
the release write is a push-path action.

**Acquisition.** A boot whose merged tree does not carry `/usr/bin/start-umbriel`
fetches all four required layers before greetd starts:
`sysext-first-boot.service` is conditioned on that capability, runs
`/usr/libexec/sysext-update --first-boot` under a five-minute bound, probes every
required layer's capability, and greetd is ordered behind it. The DDIs land on
persistent `/var`, so every later boot merges them with no network at all and
the condition is false. A boot that cannot fetch -- no network, or a fetch that
overruns the bound -- starts `start-session`, which runs `/bin/sh -l` as
`smores`, and the 04:00 timer tries again; nothing needs a hand. There is no
baseline copy in the image: the fetch is the acquisition.

**Apply.** Each layer's manifest declares any unit lifecycle in its release
metadata (`EXTENSION_RELOAD_MANAGER=1`, `EXTENSION_RESTART_UNITS=...`,
`EXTENSION_RELOAD_OR_RESTART_UNITS=...`); `enable_units` writes
`/etc/systemd/system/<target>.wants` symlinks and `enable_user_units` writes
`/etc/systemd/user/<target>.wants` symlinks, so layered unit enablement never
ships an `/etc` payload (the desktop layer enables PipeWire, WirePlumber and the
speech-dispatcher socket for the user manager; the network layer enables
`tailscaled.service` and `tailscale-operator.service`). The updater applies the
declared scriptlet effects after a changed layer merges: `systemd-sysusers` and
`systemd-tmpfiles --create` for the desktop/network layers' accounts and state
directories, and `udevadm control --reload` plus a block-device change trigger
for the desktop layer's loop-hide rule. The layers carry only files and binaries
under `/usr` and `/opt`: the nightly merge replaces them under a live session,
the session keeps the compositor it started with, and the next logout/login (or
`systemctl restart greetd` from a TTY) runs the new one.

`sysext-update.timer` runs `homelab.boot_helper.cli sysext-update` for the host's
`SYSEXT_ONCALENDAR`: on the timer it compares each configured layer's release
stream and published sha256, leaves an installed layer untouched when its digest
did not move, verifies each release file matches this host's os-release before
moving that layer's rollback, installs changed DDIs atomically beside their
layer `.prev`, runs one `systemd-sysext refresh --image-policy=root=signed`,
and probes every changed layer's merged release file and metadata. A probe
failure restores only that layer's `.prev`, refreshes and probes again. Each
layer's files are `<host>-<layer>.sysext.raw` and `<host>-<layer>.sysext.raw.prev`
(`laptop-desktop-runtime`, `laptop-session-apps`, `laptop-credential-apps`,
`laptop-network`). `sysext-boot.service` runs the same program with `--boot`:
it refuses to fetch and merges the layers already on disk under the same
policy.

**Recovery.** The merge verifies each DDI's verity signature against the trust
anchor the image ships, so a bad or unsigned DDI does not merge and the shell
starts. A fetch that replaced an installed layer keeps the previous one at
`/var/lib/extensions/<host>-<layer>.sysext.raw.prev`; the updater automatically restores
the failing layer, or copy it back and refresh (the example uses the desktop
runtime layer; any of the four layers is identical):

```sh
sudo cp /var/lib/extensions/laptop-desktop-runtime.sysext.raw.prev \
  /var/lib/extensions/laptop-desktop-runtime.sysext.raw
sudo systemd-sysext refresh --image-policy=root=signed
```

then log out and in again (or, from a TTY, `sudo systemctl restart greetd`). A
layer that has only ever had one image installed has no `.prev`: delete its file
and the next first-boot/timer fetch replaces it. No bootc action is involved
either way: the extension is not a deployment, and `bootc rollback` does not
move it. `runbook.md` section 7 walks the same steps with a hand at the keyboard.

**The Fedora release gap.** Each `extension-release.<host>-<layer>` carries
`ID=fedora`, `VERSION_ID=45` and `ARCHITECTURE`, and systemd matches all three as
exact strings. A Fedora release upgrade (or a different architecture) makes the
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

The exceptions and layer apps:

- 1Password publishes an RPM but no Fedora package, and its Flatpak cannot use
  system authentication, the browser link or the SSH agent. The native,
  hash-pinned stable-channel RPM is a payload of `laptop-credential-apps` under
  `/opt/1Password`, pinned in
  `state/sysext/layers/laptop-credential-apps/1password.env`; the desktop-runtime
  layer owns the Fedora dependency closure and the image owns the
  PAM/polkit/sysusers contract, policy and browser allowlist. The vendor
  auto-update repo is never shipped, so the sysext pin is the update path.
- Zen Browser publishes no RPM. `laptop-credential-apps` unpacks its hash-pinned
  release tarball into `/opt/zen` because a Flatpak browser cannot connect to the
  native 1Password app; Zen uses its `~/.zen` profile. The version, tarball URL
  and sha256 live in
  `state/sysext/layers/laptop-credential-apps/zen.env`, and
  `units/platform/state/sysext/zen-payload.sh` stages the tree, `/usr/bin/zen`,
  desktop entry, icons, force-install policy and native-messaging manifests at
  publish time. The image installs none of it.
- Umbriel, its portal, Ghostty, Luciole and Noctalia ship no Fedora package;
  they come from Fedora/Terra. Umbriel/portal, Noctalia, Ghostty, Luciole and
  `adw-gtk3-theme` ride `laptop-session-apps`, while
  `laptop-desktop-runtime` owns their shared dependency closure
  (`gtk4-layer-shell`, `ncurses-term`, `gvfs`, `udisks2`, GTK/NSS and the rest)
  so the publish's `ldd` gate passes. Ghostty's palette, font and opacity are a
  dotfile; Luciole is the default directory handler and FileChooser backend.
  Ghostty remains here because the spike found Flathub does not ship it.
- Tailscale publishes no matching Fedora package at the pinned 1.106 release:
  `laptop-network`'s package table names `tailscale` for the distribution
  integration files, stages the hash-pinned upstream tarball as
  `/usr/bin/tailscale` and `/usr/bin/tailscaled` over it, authors the
  daemon/operator units and enables both;
  `state/sysext/layers/laptop-network/tailscale.env` is the pin. The image keeps
  NetworkManager, Wi-Fi/Bluetooth firmware, systemd-resolved, nftables, firewalld
  and the source-bound tailnet zone.

Zellij, jq, ImageMagick, wl-clipboard, Syncthing and the OpenCode CLI are mise
user tools; the compositor, portal, Noctalia, Ghostty, Luciole, `adw-gtk3-theme`
and the pinned 1Password and Zen apps ride the layers. Bazaar, Fastmail,
MuseScore Studio, OpenCode desktop and the other GUI apps are user Flatpaks. The
OpenCode Flatpak sandbox and filesystem/override verification lives in
[`runbook.md`](runbook.md#10-fresh-install-flatpak-cutover-and-verification);
old native app data and retired AppImages are left in place until a person
verifies the replacements.
