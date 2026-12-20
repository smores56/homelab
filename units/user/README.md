# dotfiles

My setup for three machines, managed entirely by mise: tools, dotfiles,
desktop apps, and the bootstrap. It lives under `units/user/` in `homelab`;
the dotfiles, mise configuration and user secrets are in `units/user/state/`,
imported with history from the historical `dotfiles` repository. Paths below
are relative to `units/user/state/` (the user state tree); prefix them with
`units/user/state/` when running from the repository root.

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
Line Tools and run `units/user/state/scripts/install-homebrew.sh` once.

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

The checkout is `~/Repos/github.com/smores56/homelab`, and this environment is
its `units/user/state/` tree. The only link into it is `~/.config/mise`, which
points at `units/user/state/global`, so the machine config is mise's global
config and every `mise` command works from any directory.

On the work Mac, clone `homelab` to `~/Repos/github.com/smores56/homelab` and
run `units/user/state/scripts/install-mise.sh`.
`units/user/state/scripts/install-homebrew.sh`
is the one step that asks for an admin password (it writes `/opt/homebrew`);
everything else runs as the user. The work Mac installs none of the personal
credentials in `secrets/dotfiles.json` and has no SOPS identity, tailnet route
or YubiKey enrolment.

The environments are picked from the machine (see the table above); set
`DOTFILES_ENVS` to override them. `scripts/detect-envs.sh --save` records the set
twice, in the checkout's `global/` (the gitignored files the link exposes):
`miserc.local.toml` holds the environments, because mise loads `mise.<env>.toml`
only while `MISE_ENV` names it and a shell or shim never sees `-E`, and
`config.local.toml` holds the dotfile groups, `common` and one per
environment that has a directory here. mise applies every declared group when
none is selected, so a bootstrap or `d` whose active environments do not match
that list deploys nothing and says to run `sh units/user/state/scripts/detect-envs.sh --save`.
`install-mise.sh` does it for you; to change the set later, run
`DOTFILES_ENVS=<set> sh units/user/state/scripts/detect-envs.sh --save`, which replaces the
selection saved earlier.

The historical checkout at `~/Repos/github.com/smores56/dotfiles` is a
compatibility redirect: the bootstrap links it to `homelab/units/user/state`
when the path is free. A real checkout there is left alone, because it may hold
work; remove it when it is clean, and every command that names the old path
resolves through the link afterwards.

The user domain is Python first: `units/user/src/homelab/user/` holds the CLIs
for secret decryption, user dirs, skills, sudo handles, desktop theme, Zellij
plugins, OpenCode projects, dotfile state and the bootstrap task, exposed as
`homelab-user-*` console entrypoints. `state/scripts/` keeps one thin POSIX
shim per converted tool and dispatches to those modules. Raw shell remains only
for glue that runs before mise/Python exists (`bootstrap.sh`, `install-mise.sh`,
`detect-envs.sh`, `install-homebrew.sh`), the build scripts/patches and C++
helper, interactive launchers, JXA/Claude hooks and the privileged
agent-account/boundary host tools; their headers document why.

| If it fails with | Do this |
| --- | --- |
| `on macOS, clone to ~/Repos/...` | run `~/Repos/github.com/smores56/homelab/units/user/state/scripts/install-mise.sh` instead |
| `unknown environment identity` (or `desktop`), or `<name> is a reserved platform environment name` | run `sh units/user/state/scripts/detect-envs.sh --save` from the checkout, then re-run |
| `has no dotfile_groups` or `selects [...] but the environments need [...]` | run `sh units/user/state/scripts/detect-envs.sh --save` from the checkout, then re-run |
| `conflicting dotfile declarations` | run `sh units/user/state/scripts/detect-envs.sh --save` from the checkout, then re-run |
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
first. The hourly fetch still keeps the checkout current and applies what it
fast-forwards; `dotfiles apply failed` in the right prompt means it refused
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

Everything builds on `common`; each environment only adds. Each one is a
directory of the same name, and no two machines' private groups overlap: work
and personal share only `common`.

| Environment | Machines | Adds |
| --- | --- | --- |
| `common` | all | fish, mitos, zellij, yazi, lazygit, gh, `sdlc`, the shared env, global mise config, and the terminal font installer |
| `personal` | smortress, smorespro | personal git identity, the tailnet `smortress` route, and the `r`/`gc`/`sm`/`sn` helpers |
| `desktop-linux` | smorespro | clipboard and trash helpers, the `td` todo abbreviation, the GUI Flatpaks (Bazaar, Steam, Discord, Krita, VLC, Transmission, Evince, Obsidian, GIMP, Fastmail, MuseScore Studio), the runtime extension's Luciole, GTK3 dark base and native Zen, the native 1Password app (`design:credential-boundary` owns Zen and 1Password), the OpenCode AppImage, wallpapers, and the Rosé Pine Moon theme with Noctalia's app templates |
| `desktop-macos` | smoreswork | AeroSpace, the screenshot helper, Zellij.app, macOS defaults, the zsh login shell and the non-work casks |
| `work` | smoreswork | work env and git identity, work remotes over https, Claude Code (rules, settings, skills, `ccline`), Docker Desktop; no personal secrets |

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
is set by hand with `gh auth login` and never comes from the cipher.

## Secrets

Secrets shared across machines live encrypted in `secrets/dotfiles.json`. Edit
them with `sops secrets/dotfiles.json` and commit; the next bootstrap decrypts
them into mode-600 files that only their one consumer reads.

| Key | What it is | Lands in |
| --- | --- | --- |
| `TINYFISH_API_KEY` | from 1Password | `~/.config/opencode/.env` |
| `GITHUB_PERSONAL_PAT` | fine-grained: Contents read/write on my repos, Issues read/write on `smores56/ai-sdlc-state` | `~/.config/gh/token` on personal machines |
| `SMORTRESS_SSH_KEY` | one ECDSA P-384 private key for `ssh smortress` (the interim type until the fleet's sshd parses the ML-DSA hybrid); revoking a laptop is a tailnet change, rotating the key one sops edit | `~/.ssh/id_smortress`, mode 600 |
| `ZELLIJ_WEB_TOKEN` | the smortress web terminal's login token (`zellij web --create-token`); it never expires, so this file is the one credential a machine keeps | `~/.config/zellij/web-token`, mode 600, read by `zellij-remote` |
| `OPENCODE_SERVICE_PASSWORD` | the coding OpenCode server's password (this machine's agent server and the phone's `agent.*` route) | `~/.config/opencode/remote-password`, mode 600, read by the `opencode` shim and OpenCode's seed helper |
| `OPENCODE_ASSISTANT_PASSWORD` | the assistant OpenCode server's password, the same value as homelab's `agent-ui-assistant-password.yaml` | `~/.config/opencode/assistant-password`, mode 600, read by the `opencode-assistant` shim and OpenCode's seed helper |
| `FASTMAIL_CALENDAR_APP_PASSWORD` | a Fastmail app password with **Calendars** access | `~/.config/noctalia/fastmail-caldav-password` on `desktop-linux`, mode 600, read by the Noctalia calendar's file credential |

`ZELLIJ_WEB_TOKEN` is optional: a cipher without it leaves no token file and
`zellij-remote` says so, rather than failing a bootstrap for a machine that
never attaches to the terminal. The two OpenCode passwords and the Fastmail
CalDAV password are optional in the same way: a cipher without one leaves no
file, and the matching consumer names the path it expected.

On a personal machine, `TINYFISH_API_KEY` and `SMORTRESS_SSH_KEY` are required:
a cipher without one of them fails the run and leaves the files alone. A work
machine installs none of them, and `decrypt-secrets.sh` removes any copy an
older run left behind.

OpenCode gets the TinyFish key twice over: `~/.config/opencode/.env` (mode 600)
is read by `/shell/env.sh` for shells and one-off runs, and the shared
background service, which never inherits a shell, is given the same key with
`opencode service set env` (see `opencode service get env`). TinyFish is a
built-in web search provider, so `common/.config/opencode/opencode.json` only
names TinyFish as the search provider; it sets no model, so `/models` picks one
per session. Its `shell` names `~/.config/shell/opencode/bash`, so the agent's
non-interactive bash reads the shared environment and `GH_TOKEN` without a
service env entry; a terminal tab still ends up in `$SHELL`. Setting or
unsetting the service env stops the service, and its next start reads the new
values. The TUI settings live in `common/.config/opencode/cli.json` (theme,
permissions, tabs); the machine-private `service.json` and the decrypted `.env`
sit beside it, unmanaged.
The global rules are `common/.config/opencode/AGENTS.md`, copied 0444 as
`~/.config/opencode/AGENTS.md` and restored at boot; `scripts/link-sdlc-skills.sh`
merges the
`ai-sdlc` skills and the selected profile's `.agents/skills` into
`~/.agents/skills`, and the work profile gets the same set under
`~/.claude/skills`.

On a personal machine `opencode` is a shim in `~/.local/bin`: it runs the owner's
installed binary against this machine's agent server at `127.0.0.1:49374` with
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
`sudo units/user/state/scripts/check-agent-boundary.sh`: the private `agent` account and its own
group, the owner's 700 home with the agent allowed only into `~/Documents`, the
agent's home read-only to the owner, `/srv` back on `smores`, the separate
`assistant` principal on smortress and its `/srv` ACLs, the coding container's
netns and mounts, the local-first default, and the TinyFish
query filter. The script is root-run because the negative checks use `runuser`,
`getfacl`, `podman inspect` and the proxy journal. The setup and proof live in
the owner's checkout; review them before running with `sudo`.

The laptop GUI is OpenCode. `opencode-desktop` runs the stable OpenCode AppImage
from `~/.local/opt/opencode-desktop` over all three servers: this machine's
agent service at 49374, the coding server at `agent.*`, and the assistant. It
exports `OPENCODE_NO_LOCAL_SERVER=1` so the app never starts a coding server as
the owner, and `opencode-desktop-seed` writes the three HTTP entries and their
passwords into OpenCode's SQLite store before launch (`OPENCODE_DESKTOP_DATA_DIR`
overrides the store directory; the stable channel uses `rune-opencode.stable`).
A fresh store selects this machine's local agent server for Home; a remote or
assistant selection the user makes later is kept, and a store the running app
holds is left for the next launch. The retired Rune, Desktop and Dev clients'
launcher, seed helper, desktop entry and icons are pruned, and the pre-dotfiles
hook refuses an apply that would retire the Dev entry until the stable AppImage
is in its new location.

Each server carries one project: its own home (the coding server's is the
`agent` account's home). `sh units/user/state/scripts/prune-opencode-projects.sh` names it `agent` on the
coding server, `assistant` on the assistant, and `laptop` on the laptop's local
server, then deletes every other project row (OpenCode has no project-delete
API; the helper writes the server database). The bootstrap hook runs it; OpenCode's
seed leaves the servers' project rows alone. The
assistant's database lives under `/var/lib/state/agent/local` (mode 0750,
`core:core`), so its cleanup prints one `sudo -u core` command on smortress
instead of running it; running as `core` keeps the database and its WAL files
with their owner.

OpenCode is the AppImage under `~/.local/opt/opencode-desktop`, started by
`opencode-desktop` from the `desktop-linux` group. The app owns its updates, so
mise never installs or pins it. The laptop image carries FUSE 2 for the AppImage
mount.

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

The Linux desktop's file manager is Luciole, shipped by the runtime extension.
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

`SOPS_CONFIG` points at `~/.config/sops/sops.yaml` on personal machines, the one canonical reader set
(admin, the shared machine key, and the three YubiKeys). A repository needs no
`.sops.yaml` of its own; a copy there is only a fallback for a shell that does
not source the dotfiles env. `homelab-tooling check-sops-drift` checks the
canonical policy and the tracked ciphertext against it.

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
# Put the new recipient in ~/.config/sops/sops.yaml in place of the reset key's
# &yk anchor; every repo picks it up through SOPS_CONFIG.
sops updatekeys secrets/dotfiles.json
```

With every key unplugged, this asks for the passphrase exactly once; with one
key attached, it asks for one touch and no PIN:

```sh
sops -d secrets/dotfiles.json >/dev/null && echo admin-ok
sops -d secrets/dotfiles.json >/dev/null && echo yubikey-ok   # touch the one key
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
  `personal/.ssh/smortress.conf` overriding the global 1Password
  `IdentityAgent` with `~/.ssh/agent.sock`: `ssh -A` forwards the
  `IdentityAgent` socket, not `SSH_AUTH_SOCK`, and 1Password's agent holds no
  `sk-ssh-ed25519` credential.

## Maintenance

Tools are pinned and locked in `global/`; an unlocked tool won't install. Bump
one at a time, then relock. `auto_env` loads `mise.linux.toml` on Linux by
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
plus the lint and static checks in every scenario. The user workflow scopes it
with `MISE_SCOPE=user` so only user-scope unit tests run; machine CI sets
`MISE_SCOPE=machine`. Run user unit tests directly with
`mise run //units/user:test` or
`uv run --locked --all-packages pytest units/user/tests`.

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
