# dotfiles

My setup for three machines, managed entirely by mise: tools, dotfiles,
desktop apps, and the bootstrap. It lives under `units/dotfiles/engine/` in `homelab`;
the engine code, shared mise configuration and engine state are there, with
deployable payloads and profile config in sibling `units/dotfiles/<profile>/`
units, imported with history from the historical `dotfiles` repository. Shared
user secrets are encrypted in the homelab central vault at
`units/materia/state/secrets/vault.yml`, not in `units/dotfiles/engine/state/`.
Paths below are relative to `units/dotfiles/engine/state/` (the engine state tree);
prefix them with `units/dotfiles/engine/state/` when running from the repository root.

The human-interaction-only rule holds this domain together: it is the
human-interactive environment, and a script or a config here is something a
person runs or edits by hand, never something a machine depends on. Machine
configuration is the machine domains of `homelab`, they never depend on a
checkout here, and
[their conventions page](https://github.com/smores56/homelab/blob/main/docs/conventions.md)
is the boundary between the two.

One exception: the hourly fetch job may run `mise dot apply --prune`
unattended after it fast-forwards the checkout. It cannot answer a prompt, so
it refuses rather than overwrites, and a failure shows in the prompt.

| Machine | What it is | Environments |
| --- | --- | --- |
| `smortress` | Fedora CoreOS server | `personal` |
| `smorespro` | Fedora bootc desktop (Umbriel + Noctalia) | `desktop-linux,personal` |
| `smoreswork` | macOS work laptop | `desktop-macos,work` |

## Set up a machine

You need `curl`, `git`, `tar` and `gzip`. On macOS, also install the Command
Line Tools and run `units/dotfiles/engine/state/scripts/install-homebrew.sh` once.

On a personal Linux machine, one command does everything. It clones into
`~/Repos`, which is a real directory on every machine; no machine's `/srv`
tree is linked into `$HOME`. The server's `/srv` is `sudo`-gated and the
machine keeps its own workspace there, separate from the operator's clones.

`~/Sync` exists only on the Linux desktop: it is the Syncthing file plane,
owned by the user at mode 700 so the `agent` account cannot read the notes or
vault. `smortress` has no copy in the account, and the work Mac creates none.

```sh
curl -fsSL https://bootstrap.sammohr.dev | sh
mise bootstrap --only user   # sets the login shell; asks for your password
```

The checkout is `~/Repos/github.com/smores56/homelab`; its user-scope dotfiles
group is `units/dotfiles/`, with engine state under `units/dotfiles/engine/state/`
and sibling profile units `common`, `personal`, `work`, `desktop-linux` and
`desktop-macos`. The only link into the checkout is `~/.config/mise`, which
points at `units/dotfiles/engine/state/global`, so the machine config is mise's
global config and every `mise` command works from any directory.

On the work Mac, clone `homelab` to `~/Repos/github.com/smores56/homelab` and
run `units/dotfiles/engine/state/scripts/install-mise.sh`.
`units/dotfiles/engine/state/scripts/install-homebrew.sh`
is the one step that asks for an admin password (it writes `/opt/homebrew`);
everything else runs as the user. The work Mac installs none of the personal
dotfiles outputs from the central vault and has no SOPS identity, tailnet route
or YubiKey enrolment.

The selected profiles are local machine state: the top-level `env` list in
`<config>/miserc.local.toml` inside the linked global directory (gitignored),
which mise reads before any config. `miserc.toml`'s `env_conf_d` gate loads only
the one-level `conf.d/<profile>/mise.<profile>.toml` fragment for each selected
profile plus the always-on `common` group; each fragment roots its group at the
sibling profile unit's `state/home/**`, includes that profile's include-allowed
`state/mise.<profile>.toml`, and keeps tracking in engine config. A fresh
machine seeds the selection once from the host preset table in
`global/presets.toml` (`smorespro` → `desktop-linux,personal`, `smoreswork` →
`desktop-macos,work`, `smortress` → `personal`, and `smoresnet` → `personal`).
`smoresnet` stays root-only with no dotfiles bootstrap target until an owner
account exists. An unknown host gets `common` only, and an existing local
selection is never overwritten by a preset change. `DOTFILES_ENVS` (or
`MISE_ENV`/`-E`) is an explicit one-run override; `scripts/detect-envs.sh --save`
treats `DOTFILES_ENVS` as the operator's explicit reseed and exits 3 when it
writes. `--check` preflights profile names, missing profile units/configs and
conflicting target ownership. Put local `[env]` variables in
`config.local.toml`, not `miserc.local.toml`: TOML cannot mix the top-level
`env` selection array with an `[env]` table. `install-mise.sh` seeds the
selection for you.

The historical checkout at `~/Repos/github.com/smores56/dotfiles` is a
compatibility redirect: the bootstrap links it to `homelab/units/dotfiles/engine/state`
when the path is free. A real checkout there is left alone, because it may hold
work; remove it when it is clean, and every command that names the old path
resolves through the link afterwards. Records from another checkout or old root are foreign to pruning; no
compatibility shim, legacy path exception or committed migration command is
shipped.

The user domain is Python first: `units/dotfiles/engine/src/homelab/dotfiles/` holds the CLIs
for secret decryption, user dirs, skills, sudo handles, desktop theme, Zellij
plugins, OpenCode projects, dotfile state and the bootstrap task, exposed as
`homelab-dotfiles-*` console entrypoints. `state/scripts/` keeps one thin POSIX
shim per converted tool and dispatches to those modules. Raw shell remains only
for glue that runs before mise/Python exists (`bootstrap.sh`, `install-mise.sh`,
`detect-envs.sh`, `install-homebrew.sh`), the build scripts/patches and C++
helper, interactive launchers, JXA/Claude hooks and the privileged
agent-account/boundary host tools; their headers document why.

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
with their pre and post hooks, so it also clears the failed-apply marker and
`bootstrap needed`, links the agent skills, and prunes links to files the
checkout no longer has. It never fetches the checkout, so `git pull` there
first. The hourly fetch still keeps the checkout current and runs unattended
`mise dot apply --prune` across the engine and selected profile live roots,
failing closed; `dotfiles apply failed` in the right prompt means it refused
(see `~/.local/state/dotfiles-apply.failed`), and `d` clears it.
The same command is the repair path: bootstrap also applies secrets, user
units, tools, repositories and the login shell, so a machine that drifted from
its checkout converges in one run.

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

Everything builds on `common`; each environment only adds. Each profile is a
state-only unit `units/dotfiles/<profile>/` with its deployable payload under
`state/home/**` and its include-allowed `state/mise.<profile>.toml` beside it;
no two machines' private groups overlap: work and personal share only `common`.

| Environment | Machines | Adds |
| --- | --- | --- |
| `common` | all | fish, mitos, zellij, yazi, lazygit, gh, `sdlc`, the shared env, global mise config, and the terminal font installer |
| `personal` | smortress, smorespro | personal git identity, the tailnet `smortress` route, and the `r`/`gc`/`sm`/`sn` helpers |
| `desktop-linux` | smorespro | clipboard and trash helpers, the `td` todo abbreviation, the GUI Flatpaks (Bazaar, Steam, Discord, Krita, VLC, Transmission, Evince, Obsidian, GIMP, Fastmail, MuseScore Studio, OpenCode), the Syncthing user service, the runtime layers' Luciole, GTK3 dark base and native Zen, the native 1Password app (`design:credential-boundary` owns Zen and 1Password), wallpapers, and the Rosé Pine Moon theme with Noctalia's app templates |
| `desktop-macos` | smoreswork | AeroSpace, the screenshot helper, Zellij.app, macOS defaults, the zsh login shell and the non-work casks |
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

Secrets shared across machines live in the homelab central SOPS vault at
`units/materia/state/secrets/vault.yml`, under `dotfiles.engine`. The assistant
output binds to `components.agent.agent-assistant-password` rather than a
duplicate dotfiles leaf. Edit the vault as the operator with
`sops --config .sops.yaml units/materia/state/secrets/vault.yml` and commit; the
helper maps the keys once to mode-600 files that only their one consumer reads.

| Vault key | What it is | Lands in |
| --- | --- | --- |
| `dotfiles.engine.tinyfish.api_key` | from 1Password | `~/.config/opencode/.env` (`TINYFISH_API_KEY=...`); owner shells and desktop only, never the coding agent |
| `dotfiles.engine.github.personal_pat` | fine-grained: Contents read/write on my repos, Issues read/write on `smores56/ai-sdlc-state`; approved temporary source of `components.agent.agent-coding-github-token` | `~/.config/gh/token` on personal machines |
| `dotfiles.engine.ssh.smortress_private_key` | one ECDSA P-384 private key for `ssh smortress` (the interim type until the fleet's sshd parses the ML-DSA hybrid); revoking a laptop is a tailnet change, rotating the key one sops edit | `~/.ssh/id_smortress`, mode 600 |
| `dotfiles.engine.zellij.web_token` | the smortress web terminal's login token (`zellij web --create-token`); it never expires, so this file is the one credential a machine keeps | `~/.config/zellij/web-token`, mode 600, read by `zellij-remote` |
| `dotfiles.engine.opencode.remote_password` | the coding OpenCode server's password (this machine's agent server and the phone's `agent.*` route) | `~/.config/opencode/remote-password`, mode 600, read by the `opencode` shim and OpenCode's seed helper |
| `components.agent.agent-assistant-password` | the assistant OpenCode server's password, shared with the server's assistant config, bound to this output without a duplicate leaf | `~/.config/opencode/assistant-password`, mode 600, read by the `opencode-assistant` shim and OpenCode's seed helper |
| `dotfiles.engine.fastmail.calendar_app_password` | a Fastmail app password with **Calendars** access | `~/.config/noctalia/fastmail-caldav-password` on `desktop-linux`, mode 600, read by the Noctalia calendar's file credential |

`dotfiles.engine.zellij.web_token` is optional: a vault without it installs no
token file and `zellij-remote` says so, rather than failing a bootstrap for a
machine that never attaches to the terminal. The two OpenCode passwords and the
Fastmail CalDAV password are optional in the same way: a vault without one
installs no new file and leaves any existing output in place unless `--prune`
is used; the matching consumer names the path it expected.

On a personal machine, `dotfiles.engine.tinyfish.api_key` and
`dotfiles.engine.ssh.smortress_private_key` are required: a vault without one of
them fails the run and leaves the files alone. A work machine installs none of
them, and `decrypt-secrets.sh` removes any copy an older run left behind.

Applying is presence-first: when every expected output is already present and
valid, bootstrap's `decrypt-secrets.sh` returns without checking a SOPS identity
or invoking SOPS, so a vault change is not re-decrypted by itself. Apply a
rotated value with
`sh units/dotfiles/engine/state/scripts/decrypt-secrets.sh --refresh`
(or by deleting the output) on the machine; `--prune` also forces a read and
removes optional outputs whose key is absent. A missing or invalid output is
repaired by the next normal bootstrap.

OpenCode gets the TinyFish key twice over: `~/.config/opencode/.env` (mode 600)
is read by `/shell/env.sh` for shells and one-off runs, and the shared
background service, which never inherits a shell, is given the same key with
`opencode service set env` (see `opencode service get env`). TinyFish is a
built-in web search provider, so `units/dotfiles/common/state/home/.config/opencode/opencode.json` only
names TinyFish as the search provider; it sets no model, so `/models` picks one
per session. Its `shell` names `~/.config/shell/opencode/bash`, so the agent's
non-interactive bash reads the shared environment and `GH_TOKEN` without a
service env entry; a terminal tab still ends up in `$SHELL`. Setting or
unsetting the service env stops the service, and its next start reads the new
values. The TUI settings live in
`units/dotfiles/common/state/home/.config/opencode/cli.json` (theme,
permissions, tabs); the machine-private `service.json` and the decrypted `.env`
sit beside it, unmanaged.

The `agent-coding` container on smortress and smorespro is separate from that
owner environment: it has no `gh`, GitHub PAT, `GH_TOKEN`, TinyFish key or
`/run/secrets` mount. The Materia `principals` component owns the `agent`
identity, private home, linger and cross-principal ACLs on both hosts (plus the
`assistant` identity on smortress), and the `agent`/`agent-laptop` components
seed the coding home. `agent-home-seed.service` (smortress) and
`agent-laptop-setup.service` (smorespro) install the shared
`templates/coding/opencode.json` without built-in websearch and with the
host-specific `agent-tools` remote MCP server
(`http://10.89.79.2:18014/mcp` on smortress,
`https://agent-tools.stonecat-jazz.ts.net/mcp` on smorespro, `oauth: false`,
`codemode: false`), the pinned `mise-agent.toml` profile, the one-coordinator
plugin and shell wrapper, and `service.json` from the component's
`agent-coding-password` Podman secret with only the port, password and
`SHELL=/bin/bash`. The profile pins OpenCode `2.6.6` and agent-browser
`0.45.0`; mise installs them in the agent's own data tree and the seed links
`~/.local/bin/opencode` and `~/.local/bin/agent-browser` to those pinned
paths. The seed removes legacy `~/.config/gh/token`,
`~/.config/opencode/.env`, `~/.config/shell/env.sh`, the `.bashrc`
`GH_TOKEN` loader, stale mise-installed `gh` installs/shims and the old
`~/.opencode/bin` updater. On smortress only, the same service also creates or
reuses the coding agent's Warpgate broker keypair at
`/var/home/agent/.ssh/id_ed25519_warpgate` (`0600`, with its public half
derived from the private key) and installs the component's managed
`templates/coding/ssh-config.txt` as `~/.ssh/config`: the hostnames
`smortress`, `smoresnet` and `smorespro` map to
`access.stonecat-jazz.ts.net:2222` as `User agent:%n` with the broker key,
`IdentitiesOnly yes`, `StrictHostKeyChecking yes` and `~/.ssh/known_hosts`.
The smortress `agent-coding` Quadlet also mounts `/var/home/agent/.ssh` at
`/opt/data/.ssh` because OpenSSH expands `~` from the image passwd entry
(`/opt/data`) rather than `HOME`, so `ssh smortress` reads the managed config,
broker key and `known_hosts` inside the container; `check-agent-boundary.sh`
verifies that mount and alias resolution. The enabled
`warpgate-agent-key.service` registers the public key on Warpgate user `agent`
after broker boot, and the seed starts it after key creation or rotation.
The `smorespro` coding agent has no `svc:access:2222` grant and gets no broker
key/config. Local Git is for clone, edit and commit;
GitHub branch, file, pull-request and issue work uses the brokered `agent-tools`
MCP GitHub tools, and web search uses its `search` tool. TinyFish
`fetch_content`, browser, monitor, dataset, deep-research, profile and wallet
tools stay denied. The owner's own `.config/gh/token`, `.config/opencode/.env`
and desktop TinyFish service setting remain owner-only and are never copied to
the agent. `check-agent-boundary.sh` proves the credential absence and MCP
reachability on both hosts; `units/hosts/server/runbook.md` §5.6 proves the
broker, guard and live tool list.
The global rules are
`units/dotfiles/common/state/home/.config/opencode/AGENTS.md`, copied 0444 as
`~/.config/opencode/AGENTS.md` and restored at boot; `scripts/link-sdlc-skills.sh`
merges the
`ai-sdlc` skills and the selected profile's `.agents/skills` into
`~/.agents/skills`, and the work profile gets the same set under
`~/.claude/skills`.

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

The boundary is checked live on each host with
`sudo units/dotfiles/engine/state/scripts/check-agent-boundary.sh`: the private `agent` account and its own
group, the owner's 700 home with the agent allowed only into `~/Documents`, the
agent's home read-only to the owner, `/srv` back on `smores`, the separate
`assistant` principal on smortress and its `/srv` ACLs, the coding container's
netns and mounts, the local-first default, and the TinyFish
query filter. The script is root-run because the negative checks use `runuser`,
`getfacl`, `podman inspect` and the proxy journal. The setup and proof live in
the owner's checkout; review them before running with `sudo`.

The laptop GUI is OpenCode desktop, Flathub's `ai.opencode.opencode` app
declared in the desktop-linux mise profile, with the `github:sst/opencode` CLI
on the host as a mise user tool (`ubi` was removed from mise). The app's state
lives under `~/.var/app/ai.opencode.opencode`; the dotfiles apply retires the
old AppImage launcher, seed helper, desktop entry and custom icons through
absent entries, along with the older Rune and Dev clients.

Each server carries one project: its own home (the coding server's is the
`agent` account's home). `sh units/dotfiles/engine/state/scripts/prune-opencode-projects.sh` names it `agent` on the
coding server, `assistant` on the assistant, and `laptop` on the laptop's local
server, then deletes every other project row (OpenCode has no project-delete
API; the helper writes the server database). The bootstrap hook runs it and
leaves the servers' own project stores alone. The
assistant's database lives under `/var/lib/state/agent/local` (mode 0750,
`core:core`), so its cleanup prints one `sudo -u core` command on smortress
instead of running it; running as `core` keeps the database and its WAL files
with their owner.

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
The image no longer carries FUSE 2. The agent account's tools come from the
Materia-seeded `mise-agent.toml` profile (OpenCode `2.6.6` and agent-browser
`0.45.0`) and are linked under `~/.local/bin`; the old weekly updater and
`~/.opencode/bin` copy are retired.

Syncthing on the laptop is the mise user tool `aqua:syncthing/syncthing` run by
the `desktop-linux` profile's `dev.mise.syncthing.service` (rendered by
`mise bootstrap` from `~/.local/share/mise/shims/syncthing`), not an image
package enabled globally.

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
state lives in the token, so `scripts/check-yubikey-interfaces.sh` is what makes
drift loud; its header carries the container recipe the host needs, since there
is no ykman or pcscd.

A few things are set once per host, outside the repository:

- every Linux host: `sudo tailscale up`, with MagicDNS and HTTPS certificates on
- smorespro: `sudo tailscale set --operator=$USER` so the bar's Tailnet widget
  can manage the tailnet; the image also re-applies this at boot
- smortress: `sudo tailscale serve --bg --set-path /wallpapers /srv/wallpapers`;
  smorespro mirrors that tree into `~/Pictures/Wallpapers` and Noctalia rotates
  it, so add wallpapers on smortress — the mirror deletes local extras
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
(`mise.desktop-linux.lock`, `mise.work.lock`) with sidecars under `locks/`.
Bump one at a time, then relock. `auto_env` loads `mise.linux.toml` on Linux by
itself, so the first pass runs on the laptop:

```sh
mise lock --global --platform linux-x64,linux-arm64,macos-arm64
```

The Mac-side files are inactive on a Linux host, so the second pass selects
them: `macos` loads `mise.macos.toml`, `desktop-macos` the GUI overlays, and
`work` pins `ccline`. It locks on the Mac's platform alone:

```sh
MISE_ENV=macos,desktop-macos,work mise lock --global --platform macos-arm64
```

Run the gate with `mise run check`: it selects the affected workspace tests
plus the lint and static checks in every scenario. The single CI gate scopes
its user child jobs with `MISE_SCOPE=user` so only user-scope unit tests run;
its machine test children set `MISE_SCOPE=machine`. Run user unit tests directly with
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
`~/.config/git/local.inc`) and `~/.local/bin/git-fetch-all` runs hourly instead:
`dev.mise.git-fetch-timer.timer` on Linux, `dev.mise.git-fetch` on the Mac. It fetches every
registered remote and prunes branches deleted upstream, then fast-forwards a
clean checkout sitting on its upstream — a dirty tree, a local commit or a merge
in progress is left alone. When it moved the dotfiles checkout it runs
`mise dot apply --prune` with no stdin, every askpass pointed at `false` and a
five-minute limit; a refusal or a timeout writes the marker the prompt shows.
A failed run is a failed unit or a line in
`~/Library/Logs/git-fetch.log`; a dead registration is skipped.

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

- `uv run --locked --all-packages pytest units/dotfiles/engine/tests/test_one_coordinator.py units/dotfiles/engine/tests/test_configs.py units/dotfiles/engine/tests/test_agent_scripts.py -q`:
  exit code 0, 46 collected tests passed (16 one-coordinator contracts, 17
  config contracts, 13 agent-script contracts).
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
  components. The component seeds reset the plugin directory and install
  agent-owned `0644` copies for every load-time file. `apply-lane.sh` asserts
  fixed owner copies are mode `644`.

Operator-run Rune proof (UNRESOLVED — required before claiming live GUI proof):

No OpenCode Desktop/Rune host or privileged owner/agent deployment run is
available in this container. `test_panel_read_only_overview_workers_notes` and
`test_panel_native_controls` were not run; the scenarios below remain
unverified and are recorded as unresolved for operator execution.

- Deployment/loading: owner Rune desktop loads the fixed `0644` copies from
  `~/.config/opencode/plugins/one-coordinator` without a build step or
  `opencode.json` plugin entry; the agent-owned coding-server config under
  `/var/home/agent/.config/opencode/plugins/one-coordinator` is seeded by
  `agent-home-seed.service` / `agent-laptop-setup.service` as agent-owned
  `0644` copies and the running agent OpenCode server loads the server half;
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

Gate: `mise run check` exit code 0, summary line `Finished in 17.7ms` (138 root, 136 engine, 579 tooling and 209 homelab tests passed; format, lint, types, guards and home layout checks passed).
