# dotfiles

The human-interactive environment for three machines, managed by mise: tools,
dotfiles, desktop apps and the bootstrap. The engine lives under
`units/dotfiles/engine/` in `homelab`; shared profile payloads live in
`units/dotfiles/{common,personal}/`, and host-specific profiles live with their
host units under `units/hosts/laptop/state/dotfiles/desktop-linux/` and
`units/hosts/work/state/dotfiles/{desktop-macos,work}/`. User secrets are
encrypted in the homelab central vault at
`units/materia/state/secrets/vault.yml`, not in
`units/dotfiles/engine/state/`.

Paths below are relative to `units/dotfiles/engine/state/` (the engine state
tree); prefix them with `units/dotfiles/engine/state/` from the repository root.

The human-interaction-only rule holds this domain together: a script or config
here is something a person runs or edits by hand, never something a machine
depends on. Machine configuration is the machine units of `homelab`; they never
depend on a checkout here. The boundary is stated in
[`docs/conventions.md`](https://github.com/smores56/homelab/blob/main/docs/conventions.md).

Two exceptions are owner-domain jobs, never root/Materia updaters: the
15-minute fetch timer runs the unattended bootstrap after fast-forwarding the
homelab checkout, and a failure leaves a marker in the prompt for the next retry.

| Machine | What it is | Environments |
| --- | --- | --- |
| `smortress` | Fedora CoreOS server | `personal` |
| `smorespro` | Fedora bootc desktop (Umbriel + Noctalia) | `desktop-linux,personal` |
| `smoreswork` | macOS work laptop | `desktop-macos,work` |

## Set up a machine

You need `curl`, `git`, `tar` and `gzip`. On the work Mac, apps are
admin-managed: mise installs user tools, and the shell keeps an existing
`/opt/homebrew/bin` fallback on PATH for tools already installed there;
nothing here installs Homebrew or casks.

On a personal Linux machine, one command does everything. It clones into
`~/Repos`, which is a real directory on every machine; no machine's `/srv`
tree is linked into `$HOME`.

```sh
curl -fsSL https://bootstrap.sammohr.dev | sh
mise bootstrap --only user   # sets the login shell; asks for your password
```

The checkout is `~/Repos/github.com/smores56/homelab`; shared dotfiles profiles
`common` and `personal` are user-scope units under `units/dotfiles/`, while
host-specific profiles live inside `units/hosts/laptop` and `units/hosts/work`.
The only link into the checkout is `~/.config/mise`, pointing at
`units/dotfiles/engine/state/global`, so the machine config is mise's global
config and every `mise` command works from any directory.

On the work Mac, clone `homelab` to
`~/Repos/github.com/smores56/homelab` and run
`units/dotfiles/engine/state/scripts/install-mise.sh`. The work Mac installs
none of the personal dotfiles outputs from the central vault and has no SOPS
identity, tailnet route or YubiKey enrolment.

The selected profiles are local machine state: the top-level `env` list in
`<config>/miserc.local.toml` inside the linked global directory (gitignored),
which mise reads before any config. `miserc.toml`'s `env_conf_d` gate loads
one-level `conf.d/<profile>/mise.<profile>.toml` fragments for each selected
profile plus the always-on `common` group; each fragment roots its group at the
profile's `home/**` payload and includes that profile's mise config while
tracking stays in engine config. A fresh machine seeds selection once from
`global/presets.toml` (`smorespro` → `desktop-linux,personal`, `smoreswork` →
`desktop-macos,work`, `smortress` → `personal`, `smoresnet` → `personal`);
`smoresnet` stays root-only with no dotfiles bootstrap target. An unknown host
gets `common` only and an existing selection is never overwritten.
`DOTFILES_ENVS` (or `MISE_ENV`/`-E`) is a one-run override;
`scripts/detect-envs.sh --save` treats `DOTFILES_ENVS` as an explicit reseed and
exits 3 when it writes. `--check` preflights profile names, missing units/configs/
payloads and conflicting target ownership. Put local `[env]` variables in
`config.local.toml`, not `miserc.local.toml`.

The user domain is Python first: `units/dotfiles/engine/src/homelab/dotfiles/`
holds CLIs for secret decryption, user dirs, sudo handles, desktop theme, the
OpenCode desktop seed, the zjstatus plugin and the bootstrap task, exposed as
`homelab-dotfiles-*` console entrypoints. `state/scripts/` keeps one thin POSIX
shim per converted tool and dispatches to those modules. Raw shell remains only
for glue that runs before mise/Python exists (`bootstrap.sh`, `install-mise.sh`,
`detect-envs.sh`), the cbonsai and YubiKey detector build scripts, the ad hoc
Umbriel focus-or-tab source helper, interactive launchers, JXA/Claude hooks and
the C++ helper source.

| If it fails with | Do this |
| --- | --- |
| `on macOS, clone to ~/Repos/...` | run `~/Repos/github.com/smores56/homelab/units/dotfiles/engine/state/scripts/install-mise.sh` instead |
| `unknown profile ...`, `<name> is a reserved platform environment name`, or `missing profile ...` | fix the selection/checkout or run `DOTFILES_ENVS=<set> sh units/dotfiles/engine/state/scripts/detect-envs.sh --save` from the checkout, then re-run |
| `conflicting dotfile target ownership` | choose compatible profiles (personal and work both own `machine.inc`), then reseed with an explicit `DOTFILES_ENVS` set |
| `has an [env] table` | move local environment variables to `config.local.toml`, leaving only the top-level `env = [...]` selection in `miserc.local.toml` |
| `not a plain clone` | remove the old checkout and re-run |
| `~/Repos is a symlink` | copy the tree it names with `rsync`, remove the link, then re-run |
| mise refusing to replace a file | resolve the conflict by hand, then re-run |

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

`d` is `mise bootstrap --prune-dotfiles --yes`: bootstrap applies dotfiles with
pre/post hooks, clears any failed-apply marker and prunes links to files the
checkout no longer has. It never fetches the checkout, so run `git pull` first.
The 15-minute owner timer fast-forwards clean checkouts and, when HEAD moved or
a failure marker remains, runs the full non-interactive bootstrap under a
wall-clock limit. A failed run leaves `~/.local/state/dotfiles-apply.failed`
and the prompt's `dotfiles apply failed` marker; the next tick retries.

Personal repositories are plain clones under `~/Repos/<host>/<owner>/<repo>`;
task worktrees live inside the repo at `.worktrees/<slug>`:

```sh
git -C <repo> worktree add .worktrees/<slug> -b smores/<slug> origin/main
```

`r` jumps to a repository's clone root, `w` to one of its worktrees. Work
repositories on the Mac are plain clones in `~/Blitzy`.

## What each environment adds

Everything builds on `common`; each environment only adds. Shared profiles
(`common`, `personal`) are state-only user-scope units; host-specific profiles
live inside the host unit that owns them (`laptop` for `desktop-linux`, `work`
for `desktop-macos` and `work`). No two machines' private groups overlap: work
and personal share only `common`.

| Environment | Machines | Adds |
| --- | --- | --- |
| `common` | all | fish, mitos, local-only zellij session `main`, yazi, lazygit, gh-stack, `sdlc`, shared env, global mise config, wallpaper mirror helper |
| `personal` | smortress, smorespro | personal git identity, tailnet `smortress` route, `r`/`gc`/`sm`/`sn` helpers |
| `desktop-linux` | smorespro | clipboard/trash helpers, `td` todo abbreviation, GUI Flatpaks (Bazaar, Steam, Discord, Krita, VLC, Transmission, Evince, Obsidian, GIMP, Fastmail, MuseScore Studio), official self-updating OpenCode desktop, rclone, daily wallpaper mirror timer, sudo agent/YubiKey units, Luciole, GTK3 dark base, native Zen and 1Password, Rosé Pine Moon theme and Noctalia templates |
| `desktop-macos` | smoreswork | AeroSpace, screenshot helper, Zellij.app, macOS defaults, zsh login shell, rclone and daily launchd wallpaper mirror |
| `work` | smoreswork | work env and git identity, work remotes over https, Claude Code (rules, settings, skills, `ccline`), Docker Desktop; no personal vault outputs |

fish is the interactive shell. Login shells stay the system's own (bash on
Fedora, zsh on macOS) and only load `~/.config/shell/env.sh`, which fish imports
too. OpenCode's `shell` is `~/.config/shell/opencode/bash`: it sources that file
for the agent's non-interactive commands and hands interactive terminals to
`$SHELL`.

Git commits as `Sam Mohr <sam@sammohr.dev>` on personal checkouts and
`<smohr@blitzy.com>` on work ones. Each machine has one GitHub token used by
git over https through `gh`: personal machines use `~/.config/gh/token`
exported as `GH_TOKEN`; the work Mac sets it manually with `gh auth login`.

## Secrets

Owner-only files are rendered by the `owner-secrets` Materia component on
smortress and the laptop, not by dotfiles bootstrap. The engine holds no
decryption helper and writes no credential file.

The renderer is prepared for five mode-`0600` files owned by the owner home's
numeric uid/gid under `/var/home/smores`, pending the owner/operator SOPS
migration in
`docs/secrets.md`; until it lands the manifest declares `Secrets = []` and the
service fails closed:

| Future vault leaf | Output file |
| --- | --- |
| `components.owner-secrets.github-token` | `~/.config/gh/token` |
| `components.owner-secrets.smortress-private-key` | `~/.ssh/id_smortress` |
| `components.owner-secrets.opencode-server-password` | `~/.config/opencode/server-password` |
| `components.owner-secrets.fastmail-caldav-password` | `~/.config/noctalia/fastmail-caldav-password` |
| `components.owner-secrets.sops-age-key` | `~/.config/sops/keys.age` |

The owner's `~/.local/bin/sops-age-key` wrapper remains the sole consumer of
`~/.config/sops/keys.age`; it uses the FIDO2 handle from
`~/.config/sops/fido2-identity.txt` or falls back to the passphrase-wrapped
admin identity.

The coding agent on smortress and smorespro is a rootful numeric container
(`1000:1000`, state `/var/lib/state/agent/coding`, Documents read-write via the
tmpfiles ACL for uid 1000 and the owner) with shared configuration mounted
read-only from its Materia component. The
assistant is `967:967` (state `/var/lib/state/agent/local`, never mounting
Documents). Both install pinned OpenCode/agent-browser through the egress proxy
and take the password as `OPENCODE_SERVER_PASSWORD`; repos and web tools go
through the local per-host MCP broker (`/coding/mcp`, `/assistant/mcp`), never
a token in the agent container.

On a personal machine `opencode` is a shim in `~/.local/bin`: it runs the
owner's mise-managed `opencode` shim (falling back to `~/.opencode/bin/opencode`)
against this machine's server at `127.0.0.1:49374` with the coding password, so
it works with the tailnet down. `OPENCODE_REMOTE=1` (or `--server`) opts into
the remote host; `opencode-local` is the named local alias;
`opencode-assistant` targets `https://assistant.stonecat-jazz.ts.net` with its
own password file. On the work Mac `opencode` is the local client and `a` runs
it. On personal machines `a` targets the coding server, `al` this machine's
local service, and `as` the assistant.

OpenCode desktop is the official self-updating Linux install under
`~/.local/opt/opencode-desktop`, seeded once by the `desktop-linux` profile's
post-packages hook (`scripts/install-opencode-desktop.sh`) and updated in place
by upstream's own updater. After the first install, its desktop entry
`~/.local/share/applications/ai.opencode.desktop.desktop` and hicolor
`opencode.png` icons belong to upstream, not dotfiles. The hook skips when a
valid `install.json` records `xdg_registered: true`; otherwise it removes known
AppImage-era helpers, AppImages, desktop entry and icons, fetches the latest
Linux x86_64 archive from the update feed, verifies its SHA-256, safely extracts
it and runs `bin/opencode --install-linux --prefix`. It leaves the owner's
`~/.local/bin/opencode` CLI wrapper untouched. No Flatpak or AppImage is
involved. The host CLI is the mise tool `github:sst/opencode`; the
owner wrapper prefers its shim. The host CLI and agent tools install into
per-agent state through the component's pinned settings.

Syncthing and Stremio are Materia system components (`syncthing-laptop` and
`stremio`), not dotfiles services. Zen and 1Password are native apps in the
laptop runtime layers; Zen uses `~/.zen` and `Mod+B` opens it. Luciole is the
file manager and FileChooser backend (`~/.config/xdg-desktop-portal/portals.conf`).
Fastmail is the default mailto/calendar/webcal handler (`Mod+E`/`Mod+C`), while
Noctalia's calendar reads its CalDAV password from
`~/.config/noctalia/fastmail-caldav-password`.

Decrypting with sops uses any enrolled YubiKey
(`~/.config/sops/fido2-identity.txt`), falling back to
`~/.config/sops/keys.age`. Neither file is committed. Keep tokens with you:
the handle file is sensitive metadata. Render `.sops.yaml` from the canonical
five recipients with
`uv run --locked --all-packages homelab-tooling sops-policy render --profile platform >.sops.yaml`;
`homelab-tooling check-sops-drift` checks for drift.

## Theme and wallpapers

`theme` lists base16 schemes that also have a Mitos editor theme, writes flat
scheme state loaded as mise vars, derives diff backgrounds and re-renders
Ghostty, Zellij, Mitos and Claude templates. Rosé Pine Moon is the default; a
failed render rolls back.

`wallpapers` mirrors `https://wallpapers.sammohr.dev/` into
`~/Pictures/Wallpapers` with rclone. The Linux laptop runs it daily from
`dev.mise.wallpapers-timer.timer` (`Persistent=true`); the work Mac runs it from
the `wallpapers` launchd agent. The sync is exact and refuses an unreachable,
empty or missing-aspect source before deleting anything; playback rotation is
Noctalia/macOS's.

## Maintenance

Tools are pinned and locked in engine `global/`; an unlocked tool will not
install. Included profile configs keep lockfiles there
(`mise.desktop-linux.lock`, `mise.desktop-macos.lock`, `mise.work.lock`) with
sidecars under `locks/`. The build-only toolchain for the cbonsai source and
YubiKey detector fallback lives in `state/mise.build.toml`/`state/mise.build.lock`.
Relock per platform:

```sh
MISE_ENV=desktop-linux,personal mise lock --global --platform linux-x64,linux-arm64
MISE_ENV=macos,desktop-macos,work mise lock --global --platform macos-arm64
```

Run the gate with `mise run check`; `MISE_SCOPE=user` selects only user-scope
unit tests. Run engine tests directly with
`uv run --locked --all-packages pytest units/dotfiles/engine/tests`.

Every checkout under a machine's repos root joins `git maintenance` via
`~/.config/git/template/hooks/post-checkout`. Because `git maintenance`
prefetch would move no remote-tracking branch, prefetch is off and
`~/.local/bin/git-fetch-all` runs every 15 minutes
(`dev.mise.git-fetch-timer.timer` on Linux, `dev.mise.git-fetch` launchd agent
on macOS): it fetches every remote, prunes deleted branches, fast-forwards a
clean checkout on its upstream, and on a moved homelab HEAD or prior failure
marker runs the bounded non-interactive bootstrap with askpass disabled. A
failure or timeout writes the marker and the next tick retries; a fetch failure
exits non-zero.

## One coordinator

The one-coordinator OpenCode plugin lives in the coding agent component
templates and is mounted read-only; the dotfiles do not build or copy it.
Live deployment proofs and operator checks are recorded with the feature task
in the SDLC state repository.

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
  `templates/coding/plugins/one-coordinator` tree in the shared Materia
  `agent-config` component. Shared config is mounted read-only from Materia and
  linked by the shared coding entrypoint; no seed script copies it into
  writable state.
  `apply-lane.sh` asserts fixed owner copies are mode `644`.

Operator-run Rune proof (UNRESOLVED — required before claiming live GUI proof):

No OpenCode Desktop/Rune host or privileged owner/agent deployment run is
available in this container. `test_panel_read_only_overview_workers_notes` and
`test_panel_native_controls` were not run; the scenarios below remain
unverified and are recorded as unresolved for operator execution.

- Deployment/loading: owner Rune desktop loads the fixed `0644` copies from
  `~/.config/opencode/plugins/one-coordinator` without a build step or
  `opencode.json` plugin entry; the coding-server config is mounted read-only
  from the shared `agent-config` component's
  `templates/coding/plugins/one-coordinator` tree and linked into
  `/var/lib/state/agent/coding/.config/opencode/plugins` by the entrypoint, and
  the running agent OpenCode server loads the server half;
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
