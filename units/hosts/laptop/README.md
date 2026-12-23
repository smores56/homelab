# The laptop unit (`units/hosts/laptop`)

The bootc image for `smorespro`: `ghcr.io/ublue-os/ucore-minimal:stable` plus
the laptop login, network/firmware boundary, PAM/polkit/FIDO2 contract and
three unsigned runtime system-extension layers. Built and published to
`ghcr.io/smores56/homelab/laptop` by the shared publish workflow.

This host tree was its own repository, `smorespro-image`, until SDLC #1011
merged it into `homelab`; the merge commit carries that repository's
history, so `git log --follow` on any file here reaches it.

The design and the task graph live in the private ledger: `sdlc show 732`.

## Contract

| File | Owns |
| --- | --- |
| `state/pins.env` | every external reference this image owns: `BASE_IMAGE` (the shared `ghcr.io/ublue-os/ucore-minimal:stable` stream) and `FEDORA_VERSION=45`; shared tool pins live in `units/platform/state/pins.env`. The runtime layers' pins are `state/sysext/layers/laptop-credential-apps/1password.env` and `zen.env`. User tools and desktop Flatpaks are declared and locked in the dotfiles mise profiles |
| `image/Containerfile` | the committed static Containerfile deriving from upstream `ghcr.io/ublue-os/ucore-minimal:stable`. The derived image keeps the boot/login/network/firmware contract, the Flatpak client with its masked system helper, config copy, unit enables, `bootc container lint` and a discarded `validate` stage running `homelab-tooling build-check laptop`; the desktop/session runtime stack and its dependency closure live in the three unsigned sysext layers, never the image. A `python-runtime` stage builds the pinned Python runtime and tiny `homelab-boot-helper` venv inline from upstream uv and Debian |
| `state/rootfs/` | files copied into `/`: greetd autologin, portal override, the key-only root sshd drop-in and public/tailnet firewalld zones for the Warpgate target, the `login`, `sudo` and `polkit-1` PAM stacks, the shared FIDO2 mapping all three read, the 1Password sysusers, policy and browser allowlist, the boot tmpfiles, base kernel args, the Tang/FIDO2/passphrase LUKS candidate config, the night-window guard `image-update-window`, and the thin POSIX shims for the runtime modules |
| `state/systemd/` | laptop image-owned units copied to `/usr/lib/systemd/system/`: `materia-update.service`/`.timer` for the rootful Materia host, `tailscale-operator.service`, `firewall-zones.service`, `sysext-boot.service`, `sysext-first-boot.service`, `sysext-update.service`/`.timer`, and the night-window `image-update.service`/`.timer` |
| `state/luks/` | the candidate disk-unlock contract: Tang over home Wi-Fi first (short timeout), then YubiKey FIDO2 PIN+touch, then offline recovery passphrase, with no TPM2. The NetworkManager Wi-Fi profile is a placeholder template; live proof is pending `task:proof-tang-wifi-initramfs`, with FIDO2 plus passphrase as the approved fallback |
| `state/sysext/` | the laptop's three unsigned runtime system-extension layers: `layers/laptop-desktop-runtime`, `layers/laptop-session-apps` and `layers/laptop-credential-apps`, each with its own `manifest.toml`, `payload.tsv`, `packages.txt` and pins/authored files (`1password.env`, `zen.env`, `zen/distribution/policies.json`), plus the static `layers.toml`; the shared recipe scripts live in `units/platform/state/sysext/` and the laptop scripts are compatibility entry points. `publish.yml` / `publish-sysext.yml` stage each layer as `<host>-<layer>.sysext.raw` with its own release stream, digest and `.prev` |
| shared `units/platform/state/systemd/` and `sysext/sysext-update.sh` | the `/usr/libexec/sysext-update` updater shim and static shared boot-plane units copied into the image; the laptop's per-host units/drop-ins live in `state/systemd/` |
| `src/homelab/laptop/` | the host Python package: focused runtime modules `dp_edid_reprobe.py`, `firewall_zones.py` and `session.py` |
| `tests/` | focused pytest suites over the layers, update/window policy, image boundary, PAM/FIDO2/fingerprint, LUKS candidate, runtime modules and shell-shim contracts |
| `homelab-tooling build-image laptop` | at the repository root, beside every other host's: the local build from the committed static Containerfile, which never pushes |
| `homelab-tooling refresh-pins laptop` | also at the repository root: resolves the moving base tag and prints its current digest, or reports it with `--check`; it never writes a pins file |
| `runbook.md` | the steps only a hand at the keyboard can do: disk unlock proof/fallback, rotating the shared FIDO2 mapping used by login, sudo and polkit, the night-window update drill, the compositor extension's inspection and rollback, the image rebuild/publish/stage rollout, the fresh-install Flatpak verification, and the Warpgate root-target rollout, firewall/key checks and proof sequence (§12) |

## Rules

- The image is self-contained for the login, not for the desktop. The fallback
  Umbriel config (`state/sysext/layers/laptop-session-apps/usr/share/umbriel/config.toml`,
  behind the `/etc/umbriel/config.toml` symlink) starts only what the image and
  runtime layers install, so a host that has never seen `dotfiles` still gets a
  usable session; `dotfiles` layers an interactive environment on top, and
  nothing here reads it. The compositor and the portal themselves arrive with
  the session layer, and `start-session` (the thin shim for
  `homelab.laptop.session`) falls back to a login shell when it is not there.
- The base tracks the upstream `ghcr.io/ublue-os/ucore-minimal:stable` stream
  tag (`BASE_IMAGE` in `state/pins.env`, with `FEDORA_VERSION=45` for the layer
  release contract), not a digest. Each build resolves the stream tag and
  records the result in the `org.opencontainers.image.base.digest` label, so
  every published image still says exactly which base it was built on. What
  stands in for reproducibility is `homelab-tooling build-check laptop` and
  `bootc rollback` on the laptop.
- No secrets, private keys, Wi-Fi PSKs or per-machine state enter the image.
  The one public credential allowlist is `/etc/u2f_mappings`: FIDO2 key handles
  and public keys bound to this hostname. The LUKS candidate Wi-Fi profile is a
  placeholder template; the real SSID/PSK are staged root-only only during the
  live proof and never committed.
- Runtime extensions are unsigned. No signing key, certificate, verity trust
  anchor, signed `systemd-sysext` drop-in or per-host signature policy is
  shipped. Integrity checks remain checksum/digest verification of published
  GitHub release assets, extension-release metadata matching, the `/usr` and
  `/opt` payload boundary, SELinux labeling, and the `.prev` rollback copy.
- The shipped container policy is the single static minimal default-allow
  policy (`units/platform/state/containers/policy.json`); there are no signing
  or verity keys, per-host policy tables or signature requirements.
- Host packages only come from this repository. `rpm-ostree install` on the
  running laptop is never the answer.

## Materia host

The laptop is a Materia host, not an exception: it runs the rootful Podman
socket, the `materia-update.service`/`materia-update.timer` controller and the
central runtime vault on the same terms as smortress and the edge. The static
image installs the minimal container policy, `policycoreutils` and `podman`,
builds the `bin_t` label for `/var/lib/materia/scripts`, and ships no
boot-secrets and no boot-vault content. The controller pulls
`https://github.com/smores56/homelab` at `units/materia/state` after
`network-online.target`, decrypts the central vault with SOPS using the
operator-staged, root-only machine age identity at `/var/lib/homelab/age/keys.txt`,
and writes `/var/lib/materia/first-sync.complete` only after a successful sync.
The tailnet join is manual (`sudo tailscale up --ssh=false --operator=smores`);
no Tailscale auth key, join unit or first-sync marker ever enters the image.

`smorespro` runs the `agent-laptop` and `owner-secrets` Materia components.
`owner-secrets` is prepared to render five mode-0600 owner files under
`/var/home/smores` (`.config/gh/token`, `.ssh/id_smortress`,
`.config/opencode/server-password`,
`.config/noctalia/fastmail-caldav-password`, `.config/sops/keys.age`) once the
owner migration adds the five `components.owner-secrets.*` leaves declared in
`docs/secrets.md`; until then its manifest declares no secrets, the oneshot
service is lazy/disabled and the renderer fails closed.
`agent-laptop` runs the rootful numeric `agent-coding` Quadlet as `1000:1000`
from the upstream Wolfi base with state at `/var/lib/state/agent/coding`,
Documents mounted read-write, and shared config mounted read-only from the
component; its entrypoint links the read-only config, installs the pinned mise
tools (OpenCode `2.6.6`, agent-browser `0.45.0`) through the egress proxy into
per-agent state and uses the `agent-laptop-coding-password` environment Podman
secret. It also carries the credential-injecting `agent-laptop-agentgateway`
broker for the reviewed GitHub and TinyFish MCP tools and the secret-free
`agent-laptop-agentgateway-egress` proxy; the two broker credentials are
owner-migration gates in `OWNER_MIGRATION_SECRETS` until the vault adds their
`components.agent-laptop.*` leaves. It contains no server-only assistant, local
model or collector, and no OS `agent` account, account installer, linger,
subuid range or user manager exists. The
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

The image's Python runtime is built inline from pinned upstream `uv` and
`debian:trixie-slim` stages in the committed Containerfile: a `python-runtime`
stage installs the managed Python and only the tiny `units/boot-helper` package
(`uv sync --frozen --package homelab-boot-helper --no-dev --no-editable` into
`/usr/libexec/homelab/venv`), then copies `/usr/libexec/homelab/python` and that
venv into the final image with the venv on `PATH`. No custom python-base image,
`check*.py` module or full `homelab-tooling` package reaches the venv or image.
The static checks are:

```sh
uv run --locked --all-packages homelab-tooling build-check laptop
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

The final image copies the inline-built Python runtime under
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
| `state/rootfs/usr/libexec/image-update-window` | standalone POSIX shell: refuses image updates outside the 03:00 local night window |
| `state/rootfs/usr/libexec/dp-edid-reprobe` | standalone POSIX shell: re-probes DisplayPort connectors whose EDID did not read at boot |
| `state/rootfs/usr/libexec/firewall-zones` | standalone POSIX shell: installs the image's firewalld zones |
| `state/rootfs/usr/bin/start-session` | standalone POSIX shell: execs the merged compositor or falls back to a login shell |
| `units/platform/state/sysext/sysext-update.sh` | execs `/usr/libexec/homelab/venv/bin/python -m homelab.boot_helper.cli sysext-update "$@"`; copied to `/usr/libexec/sysext-update` |
| `state/scripts/sysext-update.sh` | compatibility entry point beside the shared updater shim; the image copies `units/platform/state/sysext/sysext-update.sh` |

## Image updates

One updater owns the laptop and it runs only in the local night window:

- `image-update.timer`: `OnCalendar=*-*-* 03:00:00`, `Persistent=false`, so a
  laptop asleep or off at 03:00 does not catch up a missed timer at a daytime
  resume.
- `image-update.service`: `ExecCondition=/usr/libexec/image-update-window`
  checks the local hour is 03 before running
  `bootc upgrade --soft-reboot=auto`. When bootc prepares `/run/nextroot`
  (the staged deployment is soft-reboot capable), `ExecStartPost` calls
  `systemctl reboot`, which performs a userspace-only soft reboot into the new
  deployment. If the image changes the kernel or boot contract, bootc stages
  the deployment without preparing `/run/nextroot`, so nothing reboots and a
  person chooses the reboot.
- The base's vendor updaters (`bootc-fetch-apply-updates.timer`,
  `rpm-ostreed-automatic.timer`, and `ublue-update`) and Flatpak's system helper
  are masked at build time.

## The compositor's runtime layers

The runtime plane is three unsigned system-extension layers, not image content
(SDLC #1265): `laptop-desktop-runtime` carries the non-login desktop/session
runtime stack and the shared Fedora closure (PipeWire/WirePlumber/ALSA, mesa/VA-API,
fonts, portals, GTK/NSS/at-spi/gdk-pixbuf/libdrm, keyring/libsecret,
power/thermald/upower/libinput, speech-dispatcher, xdg-user-dirs/utils, gvfs/udisks2,
xwayland, Noctalia/session libraries, the loop-hide udev rule and its tmpfiles);
`laptop-session-apps` carries Umbriel, `xdg-desktop-portal-umbriel`, the fallback
config, Noctalia, Luciole, `adw-gtk3-theme` and Ghostty;
`laptop-credential-apps` carries the native 1Password and Zen `/opt` trees,
launchers, icons, policies and native-messaging manifests. The image keeps the
login contract (greetd, `start-session`,
the `/etc/umbriel/config.toml` symlink) and the network/firmware boundary. A
compositor, terminal or extension payload update is therefore two things the
laptop does on its own -- the scheduled publish and the next fetch -- plus one
login for the compositor, with no image build and no reboot.

Zellij, jq, ImageMagick, wl-clipboard and the OpenCode CLI are mise user tools
declared in the dotfiles global and Linux tool tables (`github:sst/opencode`,
which replaces the removed `ubi:sst/opencode` backend). Syncthing and Stremio
are Materia system components (`syncthing-laptop` and `stremio`) running rootful
system Podman containers, not dotfiles services or image packages. Syncthing
keeps `~/Sync` as its private two-way folder; both keep state under
`/var/lib/state`. Ghostty is not on Flathub (the spike found no
`com.mitchellh.ghostty` appstream entry), so it stays in `laptop-session-apps`
with `ghostty-terminfo`; the fallback terminal binding is `spawn ghostty`.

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
force-install policy and native-messaging manifests). The payloads carry files
and binaries only: unit lifecycle and enablement are declared by the layer
manifest metadata, `enable_units` and `enable_user_units`, never by an `/etc`
payload or apply hook. Scriptlet effects that RPM `%post`/`%preun` would run are
explicit: the desktop layer's `sysusers`, `tmpfiles` and `udev_reload` flags
run after a changed merge; setuid/setgid modes survive cpio extraction and
`label.sh` labels each layer with the target policy before packing.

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
  --source build/sysext/payload --out /tmp/sysext \
  --release-image quay.io/fedora/fedora-bootc:45
```

`--source` is a `/usr` tree (it must contain `usr/`); an optional `opt/` tree is
copied with it and labeled with the rest of the stage. The recipe resolves the
named layer manifest, adds
`usr/lib/extension-release.d/extension-release.<host>-<layer>` from the layer
manifest and the manifest's declared `EXTENSION_RELOAD_MANAGER` /
`EXTENSION_RESTART_UNITS` / `EXTENSION_RELOAD_OR_RESTART_UNITS` metadata,
labels the stage from the target policy, runs
`systemd-repart --make-ddi=sysext`, and writes `<host>-<layer>.sysext.raw`. The
DDI is unsigned; the release asset is transport only and no host image ships a
baseline DDI.

**Publish.** `.github/workflows/publish.yml` runs at 00:30, 06:30,
12:30 and 18:30 UTC, half an hour behind Terra's own rebuilds, and on demand. Its
matrix invokes the shared definition once per layer (`laptop-desktop-runtime`,
`laptop-session-apps`, `laptop-credential-apps`). The shared definition validates
the host and runs `check-boundary.sh --host` (so every layer manifest and
generated payload is compared), resolves the current signed package set from
the release repos and Terra's repodata (a NEVRA URL is pruned, so a pin rots),
stages the pinned releases owned by that layer through `onepassword-payload.sh`
and `zen-payload.sh`, and compares the set and input digest (`payload-inputs.sh`,
which covers the layer manifest, the static host Containerfile, host and
platform systemd state, the shared `units/platform/state/sysext/` recipes, the
manifest sources and sibling package tables for the closure owner) with the
`<host>-<layer>.nevra` line published beside the DDI: an unchanged layer builds
nothing. A moved payload runs `ldd` before building against the host image rootfs
plus the closure layer's payload, so an update that grew a library the runtime
closure lacks fails the publish instead of the login. The build takes
`file_contexts` from the Fedora release the host runs, stages, labels and builds
the unsigned DDI in a privileged step. It publishes the prerelease
`sysext-<host>-<layer>-latest` with `<host>-<layer>.sysext.raw`,
`<host>-<layer>.sysext.raw.sha256` and `<host>-<layer>.nevra`, and never runs
for a pull request.

**Acquisition.** A boot whose merged tree does not carry `/usr/bin/start-umbriel`
fetches all three required layers before greetd starts:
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
speech-dispatcher socket for the user manager). The updater applies the
declared scriptlet effects after a changed layer merges: `systemd-sysusers` and
`systemd-tmpfiles --create` for the desktop layer's accounts and state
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
layer `.prev`, runs one `systemd-sysext refresh`, and probes every changed
layer's merged release file and metadata. A probe failure restores only that
layer's `.prev`, refreshes and probes again. Each layer's files are
`<host>-<layer>.sysext.raw` and `<host>-<layer>.sysext.raw.prev`
(`laptop-desktop-runtime`, `laptop-session-apps`, `laptop-credential-apps`).
`sysext-boot.service` runs the same program with `--boot`: it refuses to fetch
and merges the layers already on disk.

**Recovery.** A failed probe restores the layer's `.prev`; the merge otherwise
accepts the unsigned DDI. A fetch that replaced an installed layer keeps the
previous one at `/var/lib/extensions/<host>-<layer>.sysext.raw.prev`; the updater
automatically restores the failing layer, or copy it back and refresh (the
example uses the desktop runtime layer; any of the three layers is identical):

```sh
sudo cp /var/lib/extensions/laptop-desktop-runtime.sysext.raw.prev \
  /var/lib/extensions/laptop-desktop-runtime.sysext.raw
sudo systemd-sysext refresh
```

then log out and in again (or, from a TTY, `sudo systemctl restart greetd`). A
layer that has only ever had one image installed has no `.prev`: delete its file
and the next first-boot/timer fetch replaces it. No bootc action is involved
either way: the extension is not a deployment, and `bootc rollback` does not
move it. `runbook.md` section 7 walks the same steps with a hand at the keyboard.

**The Fedora release gap.** Each `extension-release.<host>-<layer>` carries
`ID=ucore`, `VERSION_ID=45` and `ARCHITECTURE`, and systemd matches all three as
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
Zellij, jq, ImageMagick, wl-clipboard and the OpenCode CLI are mise user
tools; Syncthing and Stremio run as Materia system components. The compositor, portal, Noctalia, Ghostty, Luciole, `adw-gtk3-theme`
and the pinned 1Password and Zen apps ride the three layers; Tailscale is
installed by the base image, joined manually, and uses `tailscale-operator.service`
with `tailscaled.service.d/10-nftables.conf`. Bazaar, Fastmail,
MuseScore Studio, OpenCode desktop and the other GUI apps are user Flatpaks. The
OpenCode Flatpak sandbox and filesystem/override verification lives in
[`runbook.md`](runbook.md#10-fresh-install-flatpak-cutover-and-verification);
old native app data and retired AppImages are left in place until a person
verifies the replacements.

## Validation

```sh
uv run --locked --all-packages pytest units/hosts/laptop/tests -q
mise run check
```

`mise run check` is the repository gate. The focused tests assert the static
Containerfile contract, three unsigned layers and boundary rules, LUKS
candidate/fallback documentation, PAM/FIDO2/fingerprint policy, night-window
update guard, and runtime module behavior.
