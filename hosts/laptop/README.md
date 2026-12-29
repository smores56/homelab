# The laptop source (`hosts/laptop`)

The bootc image for `smorespro`: `ghcr.io/ublue-os/ucore-minimal:stable` plus
the laptop login, network/firmware boundary, PAM/polkit/FIDO2 contract and
three unsigned runtime system-extension layers. Built and published to
`ghcr.io/smores56/homelab/laptop` by the shared publish workflow.

## Contract

| File | Owns |
| --- | --- |
| `host.toml` | Role metadata: `role = "laptop"`, `hostname = "smorespro"`. |
| `boot/pins.env` | external references this image owns: `BASE_IMAGE` (`ghcr.io/ublue-os/ucore-minimal:stable`) and `FEDORA_VERSION=45`; shared tool pins live in `hosts/shared/pins.env`. Layer pins are `layers/laptop-credential-apps/1password.env` and `zen.env`. User tools and desktop Flatpaks are declared in the dotfiles mise profiles |
| `image/Containerfile` | committed static Containerfile deriving from upstream `ucore-minimal:stable`; keeps boot/login/network/firmware contract, Flatpak client with masked system helper, config copy, unit enables, `bootc container lint` and a discarded `validate` stage running `homelab-control build-check laptop`. The desktop/session runtime stack lives in the three unsigned sysext layers, not the image. A `python-runtime` stage builds the tiny `homelab-boot` venv inline from pinned uv and Debian |
| `boot/rootfs/` | files copied into `/`: greetd autologin, portal override, root sshd drop-in and public/tailnet firewalld zones for the Warpgate target, the `login`, `sudo` and `polkit-1` PAM stacks, shared FIDO2 mapping, 1Password sysusers/policy/browser allowlist, boot tmpfiles, kernel args, Tang/FIDO2/passphrase LUKS candidate config, `image-update-window` guard and thin POSIX shims |
| `boot/systemd/` | image-owned units: `materia-update.service`/`.timer`, `tailscale-operator.service`, `firewall-zones.service`, `sysext-boot.service`, `sysext-first-boot.service`, `sysext-update.service`/`.timer`, `image-update.service`/`.timer` |
| `boot/luks/` | candidate unlock contract: Tang over home Wi-Fi first (short timeout), then YubiKey FIDO2 PIN+touch, then offline recovery passphrase; no TPM2. Live proof is pending `task:proof-tang-wifi-initramfs`; FIDO2 plus passphrase is the documented fallback |
| `layers/` | three unsigned layers: `laptop-desktop-runtime`, `laptop-session-apps`, `laptop-credential-apps`, each with `manifest.toml`, `payload.tsv`, `packages.txt` and pins/authored files, plus `layers.toml`; shared recipes live in `hosts/shared/sysext/` |
| `src/homelab/laptop/` | runtime modules `dp_edid_reprobe.py`, `firewall_zones.py` and `session.py` |
| `tests/` | pytest suites over layers, update/window policy, image boundary, PAM/FIDO2/fingerprint, LUKS candidate, runtime modules and shell shims |
| `runbook.md` | operator steps: unlock and recovery, FIDO2 mapping, sudo gate, Tailnet widget operator grant, Syncthing/Stremio, night-window updates, layer rollback, 1Password/Zen, Flatpak verification, rebuild/publish, Warpgate target (§12) and Materia host health/drift (§13) |

## Rules

- The image is self-contained for login, not the desktop. The fallback
  Umbriel config behind `/etc/umbriel/config.toml` starts only what the image
  and runtime layers install; dotfiles layer an interactive environment on top
  and nothing here reads it. The compositor and portal arrive with the session
  layer, and `start-session` falls back to a login shell when absent.
- The base tracks the upstream `ucore-minimal:stable` tag; each build records
  the resolved digest in `org.opencontainers.image.base.digest`. The gate is
  `homelab-control build-check laptop` plus `bootc rollback`.
- No secrets, private keys, Wi-Fi PSKs or per-machine state enter the image.
  `/etc/u2f_mappings` is public credential data. The LUKS Wi-Fi profile is a
  placeholder template; real SSID/PSK are staged root-only only at proof time.
- Runtime extensions are unsigned. No signing key, certificate, verity trust
  anchor or signed drop-in ships. Integrity checks are checksum/digest
  verification, extension-release metadata, `/usr` and `/opt` boundary,
  SELinux labeling and the `.prev` rollback copy.
- Container policy is the single static minimal policy
  (`hosts/shared/containers/policy.json`); there are no signing,
  verity or per-host tables.
- Host packages only come from this repository; `rpm-ostree install` on a
  running laptop is never the answer.

## Runtime layers

The runtime plane is three unsigned system-extension layers:

- `laptop-desktop-runtime`: non-login desktop/session runtime stack and shared
  Fedora closure (PipeWire/WirePlumber/ALSA, mesa/VA-API, fonts, portals,
  GTK/NSS/at-spi/gdk-pixbuf/libdrm, keyring/libsecret, power/thermald/upower/
  libinput, speech-dispatcher, xdg-user-dirs/utils, gvfs/udisks2, xwayland,
  Noctalia/session libraries, the loop-hide udev rule and tmpfiles). It is the
  closure owner.
- `laptop-session-apps`: Umbriel, `xdg-desktop-portal-umbriel`, fallback
  config, Noctalia, Luciole, `adw-gtk3-theme` and Ghostty.
- `laptop-credential-apps`: native 1Password and Zen `/opt` trees, launchers,
  icons, policies and native-messaging manifests.

A compositor, terminal or extension payload update is the scheduled publish
plus the next fetch and one login, with no image build or reboot. Each layer
has its own asset `<host>-<layer>.sysext.raw`, `.prev`, release stream and
`extension-release.<host>-<layer>`.

### Recipe

- `hosts/shared/sysext/stage.sh --host laptop --layer <layer> --out <dir>`
  resolves the manifest and copies `payload.tsv` rows under `/usr` or `/opt`
  (`/etc` is forbidden).
- `packages.txt` resolves the current signed RPMs at publish; the runtime layer
  resolves the dependency closure of every sibling layer. `rpm-payload.sh`
  extracts verified RPM `/usr` and `/opt` trees, `stage.sh` layers authored
  rows over them, and pinned releases outside RPM (`onepassword-payload.sh`,
  `zen-payload.sh`) are staged before them. Payloads carry files and binaries
  only; unit lifecycle comes from manifest metadata (`enable_units`,
  `enable_user_units`). Scriptlet effects (`sysusers`, `tmpfiles`, `udev_reload`)
  run after a changed merge; the tmpfiles pass selects only writable prefixes so
  the base image's read-only-root `root.conf` rule never fails it. The one
  build-time scriptlet effect is GLib schemas: `stage.sh` runs
  `glib-compile-schemas` over a payload's `/usr/share/glib-2.0/schemas` so
  GSettings reads the schemas the layer ships.
- `label.sh` labels every shipped inode under `/usr` and optional `/opt` from
  the target policy between staging and packing.
- `build.sh --host laptop --layer <layer> --source <tree> --out <dir>
  --release-image <image>` adds `extension-release.<host>-<layer>`, labels the
  stage and packs an unsigned GPT DDI with an `erofs` root partition via
  `systemd-repart`, writing `<layer>.sysext.raw`.
- `check-boundary.sh --host laptop --image <Containerfile>` refuses payload
  collisions between layers or the image, `/etc` paths, boot-path Quadlets and
  deploy-wait-list units.
- Publish runs in `.github/workflows/publish.yml` at 00:30, 06:30, 12:30,
  18:30 UTC and on demand. The shared definition resolves signed packages,
  rejects a moved payload that fails `ldd` closure, labels and builds the DDI,
  and publishes `sysext-<host>-<layer>-latest` with `.sysext.raw`,
  `.sysext.raw.sha256` and `.nevra`; unchanged inputs build nothing.

### Acquisition, apply and recovery

- `sysext-first-boot.service` is conditioned on missing `/usr/bin/pipewire`
  (the desktop-runtime closure, so a legacy single-layer extension supplying
  `/usr/bin/start-umbriel` cannot mask the missing layer), fetches all three
  required layers under a five-minute bound, probes their capabilities, and
  orders greetd behind it. If the fetch fails, `start-session` falls back to
  `/bin/sh -l` and the 04:00 timer retries. No baseline copy ships.
- `sysext-update.timer` runs `homelab.boot.cli sysext-update` on the
  host's `SYSEXT_ONCALENDAR`; it compares release streams and sha256, keeps
  unchanged layers, verifies extension metadata, installs atomically beside
  `.prev`, refreshes `systemd-sysext`, and probes changed layers. A probe
  failure restores only that layer's `.prev`. `sysext-boot.service --boot`
  refuses to fetch and merges existing layers. Both paths retire a stale
  host-prefixed legacy `<host>.sysext.raw` and `.prev` that is no longer a
  configured layer. Boot-time merges run `systemd-sysext --no-reload refresh`
  and reload the manager (and dbus-broker when active) themselves, so a unit
  listed in `EXTENSION_RELOAD_OR_RESTART_UNITS` and ordered after
  `multi-user.target` (`power-profiles-daemon.service`) cannot deadlock
  early boot; the timer's live path keeps the native reload-or-restart
  lifecycle.
- `extension-release.<host>-<layer>` carries exact `ID=fedora`,
  `VERSION_ID=45` and architecture strings; a Fedora release change leaves old
  layers unmerged until `SYSEXT_RELEASE_IMAGE` and the base name the new release
  and the new layer publishes.

## Materia host

The laptop is a Materia host, not an exception: rootful Podman socket,
`materia-update.service`/`.timer` server-mode controller with its backstop unit and the central
runtime vault on the same terms as smortress and the edge. The static image installs the minimal container policy,
`policycoreutils` and `podman`, labels `/var/lib/materia/scripts` `bin_t`, and
ships no boot-vault or boot-secrets content. The controller pulls
`https://github.com/smores56/homelab` branch `state` at its root after
`network-online.target`, decrypts the central vault with SOPS using the
operator-staged root-only machine age identity at
`/var/lib/homelab/age/keys.txt`, and writes
`/var/lib/materia/first-sync.complete` only after a successful sync. The
tailnet join is manual (`sudo tailscale up --ssh=false --operator=smores`); no
auth key, join unit or first-sync marker enters the image.

`smorespro` runs `agent-laptop` and `owner-secrets`. `owner-secrets` is prepared
to render five mode-0600 owner files under `/var/home/smores` owned by that
home's numeric uid/gid once the owner migration adds the five
`components.owner-secrets.*` leaves in `docs/secrets.md`; until then its
manifest declares `Secrets = []` and the service is inert/disabled.
`agent-laptop` runs the rootful numeric `agent-coding` Quadlet as `1000:1000`
from the upstream Wolfi base with state at `/var/lib/state/agent/coding`,
Documents read-write via the tmpfiles ACL for uid 1000 and the owner, and
shared config read-only from the component; its entrypoint links config,
installs the pinned mise profile (OpenCode `2.6.6`, agent-browser `0.45.0`)
through the egress proxy and uses `agent-laptop-coding-password`. It also
carries the credential-injecting `agent-laptop-agentgateway` broker and
secret-free `agent-laptop-agentgateway-egress` proxy on
`agent-laptop-gateway.network`/`agent-laptop-egress.network`; the two broker
credentials are owner-migration gates until `components.agent-laptop.*` exist,
so the broker service is inert/disabled while the egress proxy stays active for
the coding entrypoint. There is no server-only assistant, local model,
collector, OS agent account, account installer, linger, subuid range or user
manager. The controller is not ordered against greetd, so network or sync
failure leaves the local shell and login usable; the persistent backstop timer and
`sudo systemctl restart materia-update.service` retry it. Health and drift checks
are in `runbook.md` §13.

## Updates and packages

- `image-update.timer`: `OnCalendar=*-*-* 03:00:00`, `Persistent=false`.
  `image-update.service` runs `ExecCondition=/usr/libexec/image-update-window`
  (hour 03 only) and `bootc upgrade --soft-reboot=auto`; when bootc prepares
  `/run/nextroot` the `ExecStartPost` calls `systemctl reboot` for a userspace
  soft reboot. Kernel or boot-contract changes stage without `/run/nextroot`
  and wait for a person. Vendor updaters (`bootc-fetch-apply-updates.timer`,
  `rpm-ostreed-automatic.timer`, `ublue-update`) and Flatpak's system helper
  are masked.
- Nothing rebuilds the image on a schedule. A change to
  `hosts/laptop/**` or `publish.yml` publishes; the base tag needs no
  refresh (`homelab-control refresh-pins laptop [--check]` reports the resolved
  digest without writing).
- The image's Python runtime is built inline from pinned uv and
  `debian:trixie-slim`; only `homelab-boot` is installed into
  `/usr/libexec/homelab/venv` with `/usr/libexec/homelab/python` beside it. No
  custom python-base image, check modules or full tooling package reach the
  image.
- The runtime and desktop tools not in layers: Zellij, jq, ImageMagick,
  wl-clipboard and OpenCode CLI are mise user tools; other GUI apps are user
  Flatpaks from the `desktop-linux` profile, while OpenCode desktop is the
  official self-updating Linux install seeded once into
  `~/.local/opt/opencode-desktop` by that profile's post-packages hook;
  Syncthing and Stremio are Materia components (`syncthing-laptop`, `stremio`).
  Tailscale is in the base image and joined manually, with
  `tailscale-operator.service` preserving the operator grant.
- Remaining runtime shell files under `boot/` and `hosts/shared/sysext/`:
  `boot/rootfs/usr/libexec/image-update-window`,
  `boot/rootfs/usr/libexec/dp-edid-reprobe`,
  `boot/rootfs/usr/libexec/firewall-zones`,
  `boot/rootfs/usr/bin/start-session` and
  `hosts/shared/sysext/sysext-update.sh`. Only `sysext-update.sh` execs the
  helper venv; the rest are standalone POSIX shell.

## Validation

```sh
uv run --locked --all-packages pytest hosts/laptop/tests -q
mise run check
```
