# dotfiles

My setup for three machines, managed entirely by mise: tools, dotfiles,
desktop apps and the bootstrap. The engine lives under `units/dotfiles/engine/`
in `homelab`; shared profile payloads live in `units/dotfiles/{common,personal}/`,
and host-specific profiles live with their host units under
`units/hosts/laptop/state/dotfiles/desktop-linux/` and
`units/hosts/work/state/dotfiles/{desktop-macos,work}/`. Shared user secrets are
encrypted in the homelab central vault at
`units/materia/state/secrets/vault.yml`, not in `units/dotfiles/engine/state/`.
Paths below are relative to `units/dotfiles/engine/state/` (the engine state
tree); prefix them with `units/dotfiles/engine/state/` when running from the
repository root.

The human-interaction-only rule holds this domain together: it is the
human-interactive environment, and a script or a config here is something a
person runs or edits by hand, never something a machine depends on. Machine
configuration is the machine domains of `homelab`, they never depend on a
checkout here, and
[their conventions page](https://github.com/smores56/homelab/blob/main/docs/conventions.md)
is the boundary between the two.

Two exceptions are owner-domain jobs, never root/Materia updaters: the
15-minute fetch timer runs the full bootstrap unattended after it fast-forwards
the homelab checkout, and a failure leaves a marker in the prompt for the next
retry.

| Machine | What it is | Environments |
| --- | --- | --- |
| `smortress` | Fedora CoreOS server | `personal` |
| `smorespro` | Fedora bootc desktop (Umbriel + Noctalia) | `desktop-linux,personal` |
| `smoreswork` | macOS work laptop | `desktop-macos,work` |

## Set up a machine

You need `curl`, `git`, `tar` and `gzip`. On the work Mac, apps are
admin-managed: mise installs the user tools, and the shell keeps an existing
`/opt/homebrew/bin` fallback on PATH for tools already installed there (the
gcloud SDK directory likewise); nothing here installs Homebrew or casks.
`claude-grid` calls `baseten` from PATH or falls back to
`/opt/homebrew/bin/baseten`.

On a personal Linux machine, one command does everything. It clones into
`~/Repos`, which is a real directory on every machine; no machine's `/srv`
tree is linked into `$HOME`. The server's `/srv` is `sudo`-gated and the
machine keeps its own workspace there, separate from the operator's clones.

`~/Sync` exists only on the Linux desktop: it is the laptop's file plane for
the Materia-managed Syncthing container, owned by the user at mode 700 so the
`agent` account cannot read the notes or vault. `smortress` has no copy in the
account, and the work Mac creates none.

```sh
curl -fsSL https://bootstrap.sammohr.dev | sh
mise bootstrap --only user   # sets the login shell; asks for your password
```

The checkout is `~/Repos/github.com/smores56/homelab`; shared dotfiles profiles
`common` and `personal` are user-scope units under `units/dotfiles/`, while the
host-specific `desktop-linux`, `desktop-macos` and `work` profiles live inside
the `units/hosts/laptop` and `units/hosts/work` host units. The only link into
the checkout is `~/.config/mise`, which points at
`units/dotfiles/engine/state/global`, so the machine config is mise's global
config and every `mise` command works from any directory.

On the work Mac, clone `homelab` to
`~/Repos/github.com/smores56/homelab` and run
`units/dotfiles/engine/state/scripts/install-mise.sh`. The work Mac installs
none of the personal dotfiles outputs from the central vault and has no SOPS
identity, tailnet route or YubiKey enrolment.

The selected profiles are local machine state: the top-level `env` list in
`<config>/miserc.local.toml` inside the linked global directory (gitignored),
which mise reads before any config. `miserc.toml`'s `env_conf_d` gate loads only
the one-level `conf.d/<profile>/mise.<profile>.toml` fragment for each selected
profile plus the always-on `common` group; each fragment roots its group at the
profile's `home/**` payload and includes that profile's include-allowed mise
config, while keeping tracking in engine config. A fresh machine seeds the
selection once from the host preset table in `global/presets.toml` (`smorespro`
→ `desktop-linux,personal`, `smoreswork` → `desktop-macos,work`, `smortress` →
`personal`, and `smoresnet` → `personal`). `smoresnet` stays root-only with no
dotfiles bootstrap target until an owner account exists. An unknown host gets
`common` only, and an existing local selection is never overwritten by a preset
change. `DOTFILES_ENVS` (or `MISE_ENV`/`-E`) is an explicit one-run override;
`scripts/detect-envs.sh --save` treats `DOTFILES_ENVS` as the operator's
explicit reseed and exits 3 when it writes. `--check` preflights profile names,
missing profile units/configs/payloads and conflicting target ownership. Put
local `[env]` variables in `config.local.toml`, not `miserc.local.toml`: TOML
cannot mix the top-level `env` selection array with an `[env]` table.
`install-mise.sh` seeds the selection for you.

The user domain is Python first: `units/dotfiles/engine/src/homelab/dotfiles/`
holds the CLIs for secret decryption, user dirs, sudo handles, desktop theme,
the zjstatus plugin and the bootstrap task, exposed as
`homelab-dotfiles-*` console entrypoints. `state/scripts/` keeps one thin POSIX
shim per converted tool and dispatches to those modules. Raw shell remains only
for glue that runs before mise/Python exists (`bootstrap.sh`, `install-mise.sh`,
`detect-envs.sh`), the cbonsai and YubiKey detector build scripts, the ad hoc
Umbriel focus-or-tab source helper, interactive launchers, JXA/Claude hooks and
the C++ helper source; their headers document why.

| If it fails with | Do this |
| --- | --- |
| `on macOS, clone to ~/Repos/...` | run `~/Repos/github.com/smores56/homelab/units/dotfiles/engine/state/scripts/install-mise.sh` instead |
| `unknown profile ...`, `<name> is a reserved platform environment name`, or `missing profile ...` | fix the selection/checkout or run `DOTFILES_ENVS=<set> sh units/dotfiles/engine/state/scripts/detect-envs.sh --save` from the checkout, then re-run |
| `conflicting dotfile target ownership` | choose compatible profiles (personal and work both own `machine.inc`), then reseed with an explicit `DOTFILES_ENVS` set |
| `has an [env] table` | move local environment variables to `config.local.toml`, leaving only the top-level `env = [...]` selection in `miserc.local.toml` |
| `not a plain clone` | remove the old checkout and re-run |
| `~/Repos is a symlink` | copy the tree it names with `rsync`, remove the link, then re-run |
| mise refusing to replace a file | sort out the conflict by hand, then re-run |

## Day to day

```sh
d                    # converge the machine (mise bootstrap --prune-dotfiles --yes)
dc                   # jump to the checkout
td                   # edit the shared todo list in tuxedo (desktop-linux)
mise dot diff        # preview what an apply would change
a                    # OpenCode over smortress (personal)
al                   # OpenCode over this machine's local service (personal)
as                   # OpenCode over the assistant (personal)
gc owner/repo        # clone a repository under ~/Repos (personal)
```

`d` is `mise bootstrap --prune-dotfiles --yes`: bootstrap applies the dotfiles
with their pre and post hooks, so it clears the failed-apply marker and prunes
links to files the checkout no longer has. It never fetches the checkout, so
`git pull` there first. The 15-minute owner timer keeps the checkout current,
fast-forwards clean checkouts and, whenever the homelab checkout HEAD moved or
a prior bootstrap failure marker remains, runs the full non-interactive
`mise bootstrap --prune-dotfiles --yes` under a wall-clock limit. A failed run
leaves `~/.local/state/dotfiles-apply.failed` and the prompt's
`dotfiles apply failed` marker; the next tick retries until it succeeds. The
same command is the repair path: bootstrap also applies secrets, user units,
tools, repositories and the login shell, so a machine that drifted from its
checkout converges in one run.

Personal repositories are plain clones under `~/Repos/<host>/<owner>/<repo>`,
with the default branch checked out there; task worktrees live inside the repo
at `.worktrees/<slug>`. The root is a plain directory owned by the invoking
user on every machine; no machine layer links it into `$HOME`:

```sh
git -C <repo> worktree add .worktrees/<slug> -b smores/<slug> origin/main
```

`r` jumps to a repository's clone root, `w` to one of its worktrees. Work
repositories on the Mac are plain clones in `~/Blitzy`.

## What each environment adds

Everything builds on `common`; each environment only adds. Shared profiles
(`common`, `personal`) are state-only user-scope units; host-specific profiles
live inside the host unit that owns them (`laptop` for `desktop-linux`, the
non-bootc `work` pseudo-host for `desktop-macos` and `work`). No two machines'
private groups overlap: work and personal share only `common`.

| Environment | Machines | Adds |
| --- | --- | --- |
| `common` | all | fish, mitos, local-only zellij session `main`, yazi and its preview stack, lazygit, gh-stack, `sdlc`, the shared env, global mise config, the wallpaper mirror helper and the terminal font installer |
| `personal` | smortress, smorespro | personal git identity, the tailnet `smortress` route, and the `r`/`gc`/`sm`/`sn` helpers |
| `desktop-linux` | smorespro | clipboard and trash helpers, the `td` todo abbreviation, the GUI Flatpaks (Bazaar, Steam, Discord, Krita, VLC, Transmission, Evince, Obsidian, GIMP, Fastmail, MuseScore Studio, OpenCode), rclone, the daily wallpaper mirror timer, sudo agent/YubiKey units, the runtime layers' Luciole, GTK3 dark base and native Zen, the native 1Password app (`design:credential-boundary` owns Zen and 1Password), and the Rosé Pine Moon theme with Noctalia's app templates |
| `desktop-macos` | smoreswork | AeroSpace, the screenshot helper, Zellij.app, macOS defaults, the zsh login shell, rclone and the daily launchd wallpaper mirror |
| `work` | smoreswork | work env and git identity, work remotes over https, Claude Code (rules, settings, skills, `ccline`), Docker Desktop; no personal vault outputs |

fish is the interactive shell. Login shells stay the system's own (bash on
Fedora, zsh on macOS) and only load `~/.config/shell/env.sh`, which fish
imports too. OpenCode's `shell` is `~/.config/shell/opencode/bash`: it sources
that file for the agent's non-interactive commands and hands interactive
terminals to `$SHELL`.

Git commits as `Sam Mohr <sam@sammohr.dev>` on personal checkouts and
`<smohr@blitzy.com>` on work ones; the work Mac is work everywhere except its
personal clones under `~/Repos`, which push with a hand-placed
`~/.config/gh/personal-pat`. Each
machine has one GitHub token, used by git over https through `gh`: on personal
machines it is `~/.config/gh/token`, exported as `GH_TOKEN`; on the work Mac it
is set by hand with `gh auth login` and never comes from the vault.

## Secrets

Owner-only files are rendered by the `owner-secrets` Materia component on
smortress and the laptop, not by the dotfiles bootstrap. The engine holds no
decryption helper and writes no credential file; its bootstrap converges the
dotfiles tree only. The `owner-secrets` component is assigned to smortress and
the laptop only and is absent from the edge and the work Mac (manual 1Password).

The renderer is prepared for exactly five mode-`0600` files owned by
`1000:1000` under `/var/home/smores`, but all five component-scoped leaves are
**pending the owner/operator SOPS migration** because the tracked vault cannot
be re-encrypted without the admin age identity. Its manifest declares
`Secrets = []` and the service fails closed for missing Podman secrets until the
migration in `docs/secrets.md` adds the leaves and manifest entries:

| Future vault leaf (pending migration) | Output file | Source value today |
| --- | --- | --- |
| `components.owner-secrets.github-token` | `~/.config/gh/token` | existing `dotfiles.engine.github.personal_pat` value |
| `components.owner-secrets.smortress-private-key` | `~/.ssh/id_smortress` | existing `dotfiles.engine.ssh.smortress_private_key` value |
| `components.owner-secrets.opencode-server-password` | `~/.config/opencode/server-password` | existing `dotfiles.engine.opencode.remote_password` value; shared by the coding and assistant wrappers |
| `components.owner-secrets.fastmail-caldav-password` | `~/.config/noctalia/fastmail-caldav-password` | existing `dotfiles.engine.fastmail.calendar_app_password` value; matches `components.collectors.collectors-fastmail-calendar-password` |
| `components.owner-secrets.sops-age-key` | `~/.config/sops/keys.age` | owner-supplied wrapped age key; no vault leaf source exists today |

The existing `dotfiles.engine.*` leaves remain encrypted in the tracked vault
untouched until that same migration; the two retired values
`dotfiles.engine.tinyfish.api_key` and `dotfiles.engine.zellij.web_token` are
unconsumed and are removed with the migration. The renderer removes the retired
owner copies (`~/.config/opencode/.env`, `remote-password`,
`assistant-password`, `~/.config/zellij/web-token`) once it runs. The
`~/.local/bin/sops-age-key` wrapper remains the only consumer of
`~/.config/sops/keys.age`; it offers the FIDO2 handle from
`~/.config/sops/fido2-identity.txt` or falls back to the passphrase-wrapped
admin identity. The wrapper never runs for root and refuses retired plaintext
identity paths.

The owner's own OpenCode settings are outside the machine configuration:
TinyFish is a built-in websearch provider, and the owner desktop sets any
provider key by hand with `opencode service set env TINYFISH_API_KEY '<value>'`
(never in a committed config, shell snippet or service file). The two OpenCode
client wrappers read the same owner-only
`~/.config/opencode/server-password` file once `owner-secrets` renders it; there
are no separate `remote-password` or `assistant-password` files.

The `agent-coding` container on smortress and smorespro is separate from that
owner environment. Both hosts use rootful numeric containers with no OS agent
or assistant accounts, no account installer, no subordinate id ranges and no
named ACLs: the assistant runs as `User=967:967` with state at
`/var/lib/state/agent/local` (never mounting `Documents`), and the coding agent
runs as `User=1000:1000` with state at `/var/lib/state/agent/coding` and the
owner's `Documents` mounted read-write. Each mounts shared configuration
read-only from its Materia component's `templates/coding/` directory (assistant
`opencode.json`/`AGENTS.md`; coding `AGENTS.md`, `opencode.json`,
`mise-agent.toml`, one-coordinator plugin, shell wrapper and the server-only
`ssh-config.txt`), and each has its own bounded `/tmp` tmpfs. No shared config
is copied into writable state.

The coding entrypoint renders only the minimal `0600` `service.json` into its
own state from the mounted `materia-agent-coding-password` Podman secret
(`materia-agent-laptop-coding-password` on the laptop), links the read-only
shared files into `~/.config` and `~/.ssh`, installs the pinned mise profile
(OpenCode `2.6.6` and agent-browser `0.45.0`) into `/var/lib/state/agent/coding/.local`,
and execs OpenCode `serve`. The assistant's `agent-config.service` writes only
the minimal `service.json` from `materia-agent-assistant-password`; its
`TINYFISH_API_KEY` arrives as a Podman environment secret, and `service.json`
carries only the port, password and `SHELL`. The laptop coding component also
runs the same rootful numeric model with its own state, read-only config and
local-only server; the server component's templates carry the Warpgate broker
`ssh-config.txt` (`User agent:%n`, `IdentityFile ~/.ssh/id_ed25519_warpgate`,
`StrictHostKeyChecking yes`), and no broker key/config is seeded on the laptop.
The agent has no `gh`, GitHub PAT, `GH_TOKEN`, TinyFish key or `/run/secrets`
mount inside the coding container; its GitHub and web-search work uses the
brokered `agent-tools` MCP endpoint (`http://10.89.79.2:18014/mcp` on smortress,
`https://agent-tools.stonecat-jazz.ts.net/mcp` on smorespro) and the reviewed
TinyFish search tool. Live inspection proves the rootful numeric ownership, mount
absence and MCP reachability on both hosts; the five owner-file checks remain
gated until the owner migration renders those files.

The global rules are
`units/dotfiles/common/state/home/.config/opencode/AGENTS.md`, copied 0444 as
`~/.config/opencode/AGENTS.md` and restored at boot; the work profile's
`.agents/skills/claude-bg` skill deploys through the normal dotfile group.

On a personal machine `opencode` is a shim in `~/.local/bin`: it runs the owner's
mise-managed `opencode` shim (`~/.local/share/mise/shims/opencode`, falling back
to `~/.opencode/bin/opencode`) against this machine's agent server at
`127.0.0.1:49374` with
the coding password above, so it works with the tailnet down.
`OPENCODE_REMOTE=1` (or an explicit `--server`) opts into
`https://agent.stonecat-jazz.ts.net`; `smortress` always uses its local
endpoint. `opencode-local` is a named alias for the local path, and a stopped
server is an error rather than a second server as the owner.
`opencode-assistant` is its sibling for `https://assistant.stonecat-jazz.ts.net`,
with its own 600 password file and no fallback to the coding one.
The work Mac has no remote route: there `opencode`
is the local client, and its `a` abbreviation runs it. On a personal machine
`a` is the coding server, `al` this machine's local service, and `as` the
assistant.

The assistant container mounts the personal data plane and the book library, so
the remote CLI needs a working directory the container also has. Run a smoke
turn from `/tmp`; in OpenCode, select a server-side directory
(`/srv/files`) for a real session.

The boundary is checked live on each host with the normal Podman, systemd and
proxy inspection commands in `units/hosts/server/runbook.md`: rootful numeric
`967:967` assistant and `1000:1000` coding ownership, the numeric state
datasets, read-only shared config from Materia, per-workload `/tmp` tmpfs, the
coding container's Documents-only write mount and absence of `/srv`/owner-home
mounts, the assistant's absence of Documents, absence of OS agent/assistant
accounts and homes, the rendered owner files (after the owner migration), the
local-first default, and the MCP/egress boundary.

The laptop GUI is OpenCode desktop, Flathub's `ai.opencode.opencode` app
declared in the desktop-linux mise profile, with the `github:sst/opencode` CLI
on the host as a mise user tool (`ubi` was removed from mise). The app's state
lives under `~/.var/app/ai.opencode.opencode`; the dotfiles apply retires the
old AppImage launcher, seed helper, desktop entry and custom icons through
absent entries, along with the older Rune and Dev clients.

Each server carries one project: its own state root (coding state is
`/var/lib/state/agent/coding`, assistant state is `/var/lib/state/agent/local`).
Keep each server database to its single project; OpenCode has no
project-delete API, so remove extra project rows directly from the server
database as its owning UID (the assistant state is owned by numeric `967:967`
and the coding state by `1000:1000`).

OpenCode desktop is the Flathub `ai.opencode.opencode` Flatpak declared in the
`desktop-linux` mise profile; the host CLI is `github:sst/opencode`. The Flathub
manifest (checked in the migration spike) shares network, home, `/media`, `/mnt`
and `/run/media`, IPC, Wayland/X11, pulseaudio and DRI, sets `ELECTRON_TRASH=gio`
and `XCURSOR_PATH`, prepends `~/.local/bin` to `PATH` in its launcher, and talks
to `org.freedesktop.Flatpak`. Shell commands spawned inside the app run in the
sandbox; use `flatpak-spawn --host <command>` for installed host tools, or
disable that with `flatpak override --user
--no-talk-name=org.freedesktop.Flatpak ai.opencode.opencode`. Extra filesystem
and environment needs use `flatpak override --user --filesystem=<path>
ai.opencode.opencode` or `flatpak override --user --env=KEY=VALUE
ai.opencode.opencode`; storage stays under `~/.var/app/ai.opencode.opencode`.
The image no longer carries FUSE 2. The coding agent's tools come from the
Materia component's read-only `mise-agent.toml` profile (OpenCode `2.6.6` and
agent-browser `0.45.0`) and are installed into `/var/lib/state/agent/coding/.local`
by the entrypoint; the old weekly updater and `~/.opencode/bin` copy are
retired.

Syncthing and Stremio on the laptop are not dotfiles services or tools: they
run as Materia system components (`syncthing-laptop` and `stremio`), with their
containers, declarative configuration and state under `/var/lib/state`. The
dotfiles keep `~/Sync` as the private file plane.

OpenCode provides its own browser control, so the dotfiles no longer start a
dedicated agent browser profile or register a local browse MCP server. Zen and
1Password are native on Linux: the browser has to be outside Flatpak to talk to
the native password app, and 1Password needs system authentication and the SSH
agent. `design:credential-boundary` owns them; Zen ships in the laptop runtime
extension under `/opt/zen`, and `native-1password-unlock` owns moving 1Password
into the same extension. Zen uses its `~/.zen` profile and the 1Password
extension, and `Mod+B` opens the native browser.

The desktop-linux profile adds the user Flathub remote, installs Bazaar and the
GUI Flatpaks, and runs `flatpak update --user` daily through the mise-managed
`dev.mise.flatpak-update-timer.timer` user timer. Flatpak apps keep their live
data under `~/.var/app`; old native app data and AppImages are left in place
until a person verifies the Flatpak replacements and cleans them up with the
laptop runbook's fresh-install checks.

The Linux desktop's file manager is Luciole, shipped by the runtime layers.
It is the `inode/directory` handler (`Mod+O` opens it through
`umbriel-run-or-raise`) and the FileChooser portal backend via
`~/.config/xdg-desktop-portal/portals.conf`, which keeps Umbriel's default
portal backends with GTK as fallback.

Fastmail is the default mailto, calendar-file and webcal handler and the
`Mod+E`/`Mod+C` app. Its Flatpak desktop entry advertises only mailto and
fastmail schemes, so the local `com.fastmail.Fastmail.desktop` override adds
the calendar and webcal MIME types while launching the same installed Flatpak;
Noctalia's calendar still reads its Fastmail CalDAV password from
`~/.config/noctalia/fastmail-caldav-password` independently.

Decrypting uses any enrolled YubiKey (`~/.config/sops/fido2-identity.txt`): sops
asks the identity command for each stanza's recipient, so one matching key costs
one touch and no PIN. With no key attached the passphrase-protected admin key
(`~/.config/sops/keys.age`) is offered instead. Neither file is ever committed.

A touch is a bearer grant: with a token attached, the handle file is enough to
derive that key for as long as the attacker keeps it. Keep the tokens with you
and treat the handle file as sensitive metadata. It holds one block per key, a
`# public key: age1…` comment followed by its `AGE-PLUGIN-FIDO2-HMAC-1…` line.

The generated repository `.sops.yaml` is the one policy: its single creation
rule is keyed to `units/materia/state/secrets/vault.yml` with the canonical five
recipients (admin, the shared machine key, and the three YubiKeys). SOPS matches
absolute paths, so the rule is suffix-matched and the policy check rejects any
other tracked ciphertext. Render it from those canonical recipients with
`uv run --locked --all-packages homelab-tooling sops-policy render --profile platform >.sops.yaml`;
never hand-edit it, and do not keep a per-machine policy copy.
`homelab-tooling check-sops-drift` checks the committed policy and the tracked
ciphertext against the canonical render.

## Theme and wallpapers

`theme` is the color scheme helper: it lists the base16 schemes that also have a
Mitos editor theme, writes a flat scheme state file the global config loads as
mise vars, derives diff backgrounds, and re-renders Ghostty, Zellij, Mitos and
Claude templates (plus ccline where deployed). Rosé Pine Moon is the default,
and a failed render rolls back to the previous scheme.

`wallpapers` mirrors the fixed public tree `https://wallpapers.sammohr.dev/`
into `~/Pictures/Wallpapers` with rclone. The Linux laptop runs it daily from
`dev.mise.wallpapers-timer.timer` (`Persistent=true`), and the work Mac runs it
daily from the `wallpapers` launchd agent. The sync is exact and refuses an
unreachable, empty or missing-aspect source before deleting anything; native
Noctalia and macOS rotation own playback, so there is no post-sync compositor
poke or tailnet discovery.

## Rebuild a machine

**Before wiping a disk**, back up the FIDO2 credential handles; they can't be
recovered afterwards. Copy them, `~/.ssh` and `~/.config/sops` somewhere
off the machine:

```sh
cp -a ~/.ssh ~/.config/sops /media/<usb>/
```

The credential-handle backup itself is the sequence in homelab's
`docs/recovery-kit.md`; it needs the YubiKey that created the handle.

Then install the OS ([the laptop
runbook](https://github.com/smores56/homelab/blob/main/units/hosts/laptop/runbook.md)
for the desktop), restore those two directories, and run the setup above.

On a new machine or after a YubiKey reset, add that key's block and re-encrypt.
Answer no to "require a PIN for decryption" and yes to "separate identity"; a
PIN-requiring credential prompts on every unwrap and shares the retry counter
with the login stack.

```sh
age-plugin-fido2-hmac -g >> ~/.config/sops/fido2-identity.txt
chmod 600 ~/.config/sops/fido2-identity.txt
grep '^# public key:' ~/.config/sops/fido2-identity.txt   # the recipients
```

Add the new recipient to the canonical recipient list in homelab's
`units/tooling/src/homelab/tooling/secrets.py` in the operator checkout, render
the policy, and rekey the central vault:

```sh
# in the homelab checkout as the operator
uv run --locked --all-packages homelab-tooling sops-policy render --profile platform >.sops.yaml
uv run --locked --all-packages homelab-tooling secrets-operator rekey --rotate
```

With every key unplugged, this asks for the passphrase exactly once; with one
key attached, it asks for one touch and no PIN:

```sh
sops --config .sops.yaml --decrypt units/materia/state/secrets/vault.yml >/dev/null && echo admin-ok
sops --config .sops.yaml --decrypt units/materia/state/secrets/vault.yml >/dev/null && echo yubikey-ok   # touch the one key
```

The token's OTP application is off, so a stray touch types nothing: `sudo`, sops
and passkeys all use FIDO2, and the OTP interface is only a USB keyboard. That
state lives in the token, so keep it set on the YubiKey itself.

A few things are set once per host, outside the repository:

- every Linux host: `sudo tailscale up`, with MagicDNS and HTTPS certificates on
- smorespro: `sudo tailscale set --operator=$USER` so the bar's Tailnet widget
  can manage the tailnet; the image also re-applies this at boot
- smorespro: `noctalia msg color-scheme-set community "Rose Pine Moon"`, since
  Noctalia's GUI state overrides its config file
- personal machines: `opencode service set env SHELL "$HOME/.local/share/mise/shims/fish"`
  picks the shell the configured wrapper hands interactive terminal tabs to.
  The agent's shell tool runs the wrapper's bash, which sources the shared env,
  so commands keep POSIX syntax and see `GH_TOKEN`. Setting or unsetting the
  value stops the service, and its next start reads it
- smortress authorizes root only for the keys pinned in homelab's
  `units/hosts/server/state/rootfs/etc/ssh/sudo_authorized_keys`, and the bootstrap's
  `scripts/check-sudo-pins.sh` compares them with this machine's handles and
  with what its agent holds. A handle the image does not pin authenticates
  nothing, and a pin no handle answers leaves a retired key authorized, so
  drift is a bootstrap line naming the key: fetch a resident handle with
  `ssh-keygen -K` and rename it `id_smortress_sudo_<n>`, or pin or retire it in
  that file (fetch that checkout first). The tap rides on
  `units/dotfiles/personal/state/home/.ssh/smortress.conf` overriding the global 1Password
  `IdentityAgent` with `~/.ssh/agent.sock`: `ssh -A` forwards the
  `IdentityAgent` socket, not `SSH_AUTH_SOCK`, and 1Password's agent holds no
  `sk-ssh-ed25519` credential.

## Maintenance

Tools are pinned and locked in engine `global/`; an unlocked tool won't
install. Included profile configs keep their lockfiles there too
(`mise.desktop-linux.lock`, `mise.desktop-macos.lock`, `mise.work.lock`) with
sidecars under `locks/`. Bump one at a time, then relock. The build-only
toolchain for the cbonsai source and YubiKey detector fallback lives in
`state/mise.build.toml`/`state/mise.build.lock` (zig, ncurses headers, Go).
`auto_env` loads `mise.linux.toml` on Linux by itself, so the first pass runs
on the laptop:

```sh
mise lock --global --platform linux-x64,linux-arm64,macos-arm64
```

The Mac-side files are inactive on a Linux host, so the second pass selects
them: `desktop-linux,personal` locks the laptop profile, `macos` loads
`mise.macos.toml`, and `desktop-macos,work` locks the work desktop and `ccline`:

```sh
MISE_ENV=desktop-linux,personal mise lock --global --platform linux-x64,linux-arm64
MISE_ENV=macos,desktop-macos,work mise lock --global --platform macos-arm64
```

Run the gate with `mise run check`: it selects the affected workspace tests
plus the lint and static checks in every scenario. The single CI gate scopes
its user child jobs with `MISE_SCOPE=user` so only user-scope unit tests run;
its machine test children set `MISE_SCOPE=machine`. Run engine tests directly with
`mise run //units/dotfiles/engine:test` or
`uv run --locked --all-packages pytest units/dotfiles/engine/tests`.

Flatpak apps keep their live data under `~/.var/app`; old native app data and
AppImages are left in place until a person verifies the Flatpak replacements
and cleans them up by hand.

### Background git maintenance

Every checkout under a machine's repos root joins `git maintenance` when it is
cloned, through `~/.config/git/template/hooks/post-checkout`. A personal root is
`~/Repos` at three levels (`<host>/<owner>/<repo>`); the work Mac's is
`~/Blitzy` at one, and both come from the lane's `repos_root`/`repos_depth`.

`git maintenance` keeps the object store current, but its prefetch task writes
only `refs/prefetch/`, so no remote-tracking branch ever moves. That is why the
prefetch task is off (`maintenance.prefetch.enabled=false` in
`~/.config/git/local.inc`) and `~/.local/bin/git-fetch-all` runs every 15
minutes instead: `dev.mise.git-fetch-timer.timer` on Linux and the
`dev.mise.git-fetch` launchd agent on the Mac. It fetches every registered
remote and prunes branches deleted upstream, then fast-forwards a clean
checkout sitting on its upstream — a dirty tree, a local commit or a merge in
progress is left alone. When the homelab checkout HEAD moved (or the failure
marker from an earlier run still exists) it runs the full non-interactive
`mise bootstrap --prune-dotfiles --yes` with no stdin, every askpass pointed at
`false` and a five-minute limit; a failure or timeout writes the marker the
prompt shows and the next tick retries. The script exits nonzero on a fetch
failure; a dead registration is skipped.

## One coordinator live proof

Scratch OpenCode server runs on `OpenCode 2.5.1` (`opencode v2.5.1`) with an
isolated `HOME`/`XDG_*` tree and a mock model provider. The local plugin folder
is auto-discovered under `~/.config/opencode/plugins/one-coordinator` with no
`opencode.json` plugin entry. Commands are summarized with task/session IDs,
statuses and outcomes only; no snapshots, transcripts, raw report bodies, file
contents or secrets are recorded here.

### Core server proof

- `python3 /tmp/opencode/proof_core_scenarios.py`: passed. Coordinator
  `ses_d698a9394ffekrh5BNHh3Jiefw` (neutral folder) drove the task ledger.
  `test_task_ledger_transitions`: `t1` queued→dropped; claiming it done again
  was refused; filtered `list_tasks` matched. `test_finish_task_refuses_active_or_blocked_worker`:
  `t2` refused done while waiting-permission; `t9` refused done while busy;
  after permission resolution and its report, `t2` closed done with worker
  session `ses_d698a3fcbffeF25stXllCrr497` retained and unarchived.
  `test_delegate_bounded_prompt`: `t2` prompt was 723 characters, carried its
  task brief, named note, boundaries and report contract, and omitted the
  global brief and unnamed note. `test_worker_permissions_explicit`: with host
  `session.permissions = "autoaccept"`, `t2` worker `ses_d698a3fcbffeF25stXllCrr497`
  was a top-level `[t2] Write A` session in canonical `repo-a` with explicit
  edit/shell `ask` rules and produced one real waiting-permission prompt.
  `test_delegate_canonical_and_overlap_lock`: writer `t3`
  (`ses_d698a318affetS31PMvZGsCBX0`) held `repo-a`; attempts `t4` (descendant),
  `t5` (equal) and `t6` (ancestor) were refused naming the overlapping open
  writer; read worker `t7` (`ses_d698a1762ffeq3lqCGpe4EumFf`) shared `repo-a`;
  writer `t8` (`ses_d698a10abffeXlK3v3SaBd3edg`) succeeded in sibling `repo-b`.
  `test_delegate_serialized_race`: concurrent `t10`/`t11` delegates on `repo-c`
  left one open (`t10`/`ses_d6989fd9fffeoqYxAXg03rPYnL`) and one queued
  (`t11`), with the other call refused for overlap.
  `test_follow_up_preserves_seen_ids` and `test_report_relay_dedupe_bounds`:
  `t8` stored and indexed round 1 and bounded/truncated round 2 once each,
  retained 2 seen message IDs across `follow_up`, delivered labelled untrusted
  previews with `read_report`/`finish_task` guidance, omitted full report text
  from snapshots and notices, and `read_report` returned full stored text with
  untrusted framing. `test_brief_note_tools`: partial brief update preserved
  other fields, empty update was refused, recall matched case-insensitively and
  omitted non-matches, and forget removed a known note once and rejected the
  unknown ID.
- `python3 /tmp/opencode/proof_active_block.py` (`test_active_block_freshness`): passed. Coordinator
  `ses_d698a9394ffe70Zws3lXLV0cEg` received exactly one
  `<context key="coordinator.active">` block on normal turns (908 characters),
  on the tool continuation immediately after `set_brief`, and on the next turn
  with the updated goal/step; queued brief text, note bodies and report text
  were absent. Non-coordinator session
  `ses_d698a54ccffeKxBryT3FJ1g9HM` received no block. Native
  `POST /api/session/ses_d698a9394ffe70Zws3lXLV0cEg/compact` returned 200 and
  emitted one native compaction summary request; the first post-compaction
  coordinator request still received the fresh block. Worker
  `ses_d698a634fffeQjk8WvDk6z4dWW` owned `t2` round 1.
- `python3 /tmp/opencode/test_task7_live.py` (`test_notices_outbox_reconcile`, `test_coordinator_target_validation`): passed. Coordinator
  `ses_d698a3668ffed7hiA6c0phYVWH` drove worker `t1`
  (`ses_d698a6c20ffeuQOM9rdRkdmLPu`, write): two waiting-permission episodes
  enqueued and delivered one notice each across rounds 1–2, and
  `test_coordinator_target_validation` refused archived `ses_d698a3325ffem7qwTQxkQ5mCLU`,
  worker `t1` and a missing session with `invalid_target` while preserving the
  selected coordinator. Worker `t2` (`ses_d698a5f8fffeL4UAsDXVLtFE07`, write)
  produced two waiting-question episodes with one notice each; worker `t3`
  (`ses_d698a52c9ffexZYNnaSwvbER66`, read) produced two error episodes with one
  notice each. Deleting the first coordinator cleared only the pointer, kept
  brief/notes/4 tasks/reports, and left `t4` (`ses_d698a3bb6ffePNB99yNK6Ky7re`)
  report notice pending with attempts and lastError; selecting new coordinator
  `ses_d698a3668ffed7hiA6c0phYVWH` flushed pending notices to zero and cleared
  `relayError`.
- `python3 /tmp/opencode/test_task7_restart.py` (`test_notices_outbox_reconcile` restart recovery): passed. Seeded coordinator
  `ses_d698a9004ffeWaM9DeQ5LvDEv0`; startup reconcile captured unreported
  `t1` (`ses_d698a8ffdffeFcmXHkJztbeQmX`) once as report ready, marked
  `t2` error (`ses_d698a8e37ffee83ZRirdSp09S5`, one notice), retained open
  missing worker `t3` (`ses_d698a8c66ffe77GxFNjkb3QChB`) as Session gone,
  cleared stale `t4` blocked episode (`ses_d698a8d89ffeSNylxeZ0xaVNhS`), left
  ghost report `t5` readable as incomplete body. A server restart added no
  duplicate report or notice; `follow_up` on `t4` re-entered waiting-permission
  and delivered one new notice.

### GUI and deployment proof

Local environment: `opencode v2.5.1` CLI server half; no OpenCode Desktop/Rune
host is installed in the `agent-coding` container. The contract `1.22` plugin
API reference was used for manifest and Rune API preflight; it does not
replace the operator-run desktop proof below.

Manifest/API preflight (contract 1.22 reference):

- Local root `plugin.toml` shape is documented with `id = "one-coordinator"`,
  `name`, `version`, `contract = "1.22"`, `entry = "init.ts"` and only
  `capabilities = ["server-rpc"]`; no package build or `opencode.json` entry.
- Reference 1.22 documents `plugin.defineWindow`, `ctx.AddPanel` with
  `mobile: { title, order, kind: "drawer", icon }`, server-scoped
  `Server.RpcAsync(..., { server })`, `Server.OnEvent(prefix, { server })`,
  `Sessions.Get(sessionId, server)`, `Sessions.List({ server, directory })`,
  `Tabs.Open({ server, sessionId })`, synchronous `AddTitlebarItem.show`,
  `AddCommand`, `Layout.TogglePanel`, `ctx.FocusChanged`, `ctx.Disposing`, and
  the built-in `ui.*` widgets used (`box/row/col`, `text`, `markdown`,
  `badge`, `button`, `tabs`, `segmented`, `table`, `collapsible`, `field`,
  `loader`) with semantic tokens only.
- Static contracts reject custom theme/shader/CSS/`ui.hex`/dialog/popover/
  full-window/sidebar-slot APIs, `Sessions.SetOwner`, hidden rows and extra
  capabilities.
- Information hierarchy contracts require Overview to lead with actionable
  **Needs you** and **Reports to review** sections before **Big picture**,
  annotate each Needs-you row with its reason and directory, use compact
  timestamps, give Worker and Working-on distinct table columns, show note
  source badges and filter counts, and suppress zero tab badges.

Local deployment checks:

- `uv run --locked --all-packages pytest units/dotfiles/engine/tests/test_one_coordinator.py units/dotfiles/engine/tests/test_configs.py -q`:
  passed (one-coordinator and config contract coverage).
- `bash -n units/dotfiles/engine/tests/apply-lane.sh` exit 0; `shellcheck`
  on `apply-lane.sh` and the Materia agent seed scripts exit 0.
- `python3 /tmp/opencode/verify_deployed_server.py`: passed. Ten load-time
  plugin files were copied at mode `0644` under an isolated
  `~/.config/opencode/plugins/one-coordinator` with no `opencode.json` plugin
  entry; `opencode v2.5.1` `serve` started, `snapshot` returned coordinator
  null, and neutral session `ses_d69760617ffez5EyenUX2xijWZ` was accepted by
  `setCoordinator` and returned by `snapshot`. This proves auto-discovery and
  the server half with manifest/window files and fixed owner-style copies; it
  does not exercise Rune.
- Plugin folder copy coverage enumerates all 10 `.ts`/`.toml` load-time files
  and matches both owner `dotfiles.toml` `mode = "copy"`/`0644` entries and the
  `templates/coding/plugins/one-coordinator` tree in both Materia agent
  components. Shared config is mounted read-only from Materia and linked by the
  coding entrypoint; no seed script copies it into writable state.
  `apply-lane.sh` asserts fixed owner copies are mode `644`.

Operator-run Rune proof (UNRESOLVED — required before claiming live GUI proof):

No OpenCode Desktop/Rune host or privileged owner/agent deployment run is
available in this container. `test_panel_read_only_overview_workers_notes` and
`test_panel_native_controls` were not run; the scenarios below remain
unverified and are recorded as unresolved for operator execution.

- Deployment/loading: owner Rune desktop loads the fixed `0644` copies from
  `~/.config/opencode/plugins/one-coordinator` without a build step or
  `opencode.json` plugin entry; the coding-server config is mounted read-only
  from the component's `templates/coding/plugins/one-coordinator` tree and
  linked into `/var/lib/state/agent/coding/.config/opencode/plugins` by the
  entrypoint, and the running agent OpenCode server loads the server half;
  manifest `contract = "1.22"` and `capabilities = ["server-rpc"]` are accepted
  without extra capability.
- Coordinator setup/core loop: a neutral-folder session selected with
  `Coordinator: Use this session` appears in snapshot/panel/titlebar; neutral
  setup/recovery applies with no auto-selection or routine rotation. Brief and
  note tools, `t1` write / `t2` read / `t3` queued tasks, top-level worker
  titles/directories, bounded briefs, overlap/ancestor/descendant and
  race/read-share/separate-writer delegates, `follow_up` seen IDs, explicit
  worker permissions overriding host `session.permissions = "autoaccept"`
  with a native user-resolved permission prompt, worker/non-coordinator tool
  refusal, and `finish_task` busy/blocked refusal without deletion, archival
  or stop remain to be observed against the desktop host; the equivalent
  server scenarios passed in the core scratch proof above.
- Relay/outbox/recovery: report body-before-index, bounded untrusted preview
  wake, duplicate-event/follow-up suppression, `read_report` framing,
  snapshot preview-only privacy, one notice per waiting-permission/question/
  error episode, failed-wake retry/flush and deleted-pointer preservation,
  invalid-target refusal, startup reconcile once/no duplicates, stale-marker
  clearing and later re-entry notice, missing worker `Session gone`,
  `relayError` surfacing/clearing, and ignoring queued/closed tasks remain to
  be observed in the integrated Rune build; the core scratch proof passed
  these server behaviors.
- Context, compaction and native controls: outgoing coordinator requests
  before/after brief, tool continuation, non-coordinator/auxiliary absence,
  first request after native automatic compaction, fresh active block and
  exclusions remain to be inspected in the operator build (core scratch proof
  passed native `POST /api/session/{id}/compact` and post-compaction
  freshness). Rune proof must confirm the Coordinator tab sits beside built-in
  Review/Browser/Terminal, narrow window folds into the native More drawer with
  no full-screen/sidebar takeover, Overview/Workers/Notes render in empty/
  no-coordinator/populated/error states with exact host status badges (Queued,
  Needs you, Working, Error, Report ready, Idle, Done/Dropped, Session gone),
  relay-error/pending warnings, bounded previews, notes filter and read-only
  behavior; missing-session Needs-you rows are badge-only with no Open action;
  click-through calls server-scoped `Tabs.Open` only for open live workers
  (queued/closed/missing do nothing); titlebar counts/toggle work from
  coordinator and worker sessions with neutral setup label; command selection
  and recovery after deletion work; refresh on mount/focus/active-server
  change/`rpc.one-coordinator.changed`/`Sessions.Changed` without ledger
  refetch on host status; server switching scopes RPC/events/titlebar/panel;
  and light/dark themes show native widgets/tokens with no custom styling,
  `Sessions.SetOwner`, hidden rows or extra capability.
