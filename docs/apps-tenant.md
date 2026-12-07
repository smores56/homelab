# The apps tenant (T7 of #701)

`homelab-apps` is the one repository an agent may merge without a human. Its
definitions are not units: `scripts/apps-schema.py` validates them and renders
rootless Quadlets plus a plan, and the pieces below turn that plan into a
running, bounded tenant. This document describes what exists on smortress and
what the converge does when it lands a tenant revision.

## Accounts and datasets

- One unprivileged, login-less user `apps` whose id `systemd-sysusers`
  allocates, home `/var/home/apps`, with linger in tmpfiles so its user manager
  starts at boot. Nothing names the id: the egress ruleset, the tmpfiles
  entries, the rendered Quadlets and `/var/lib/state/apps` all name the account. A fixed
  id was the older model and it failed silently — sysusers allocates the next
  free uid when the demand cannot be met, and every numeric reference (a dataset
  owner, a `user@<uid>` drop-in) then points at somebody else or at nothing.
  `apps-user.service` gives the account a subuid/subgid range
  (`start:count`) and refuses one that overlaps another account. Root never
  writes inside the tenant's home: the tenant owns that tree, and a root
  `install`/`chown` there would follow a symlink the tenant planted.
- `state/apps` (`/var/lib/state/apps`) is one recovery group and belongs to the tenant
  account by name (`apps:apps`), mode 0700; `init-zpool` resolves the name when
  it chowns, which is why the pool unit is ordered after `systemd-sysusers`.
  It is application state, not a datasource, so it is a `state/` dataset and
  every raw dataset stays readable content (`docs/datasets.md`). Every core
  dataset is 0750 and owned by uid 1000, so the tenant cannot read application
  data, SOPS identities, or the agent workspace.
- Each app writes exactly one directory, `/var/lib/state/apps/<name>`, mounted at `/data`
  with `:Z` so Podman relabels it into that container's MCS pair.
- The tenant's rootless Podman storage is `/var/lib/cache/apps/containers`, the
  quota'd cache directory from the storage table (SDLC #1380 T2). The converge
  writes `$HOME/.config/containers/storage.conf` as the tenant, so the store is
  rebuildable and never enters a Restic snapshot.

## The plan

`render --root <checkout> --out <dir>` writes one `<name>.container` per app,
`apps.network` when any app has `egress = "none"`, and `plan.json`.
The converge installs `plan.json` as `/var/lib/homelab/apps/plan.json`; every
consumer re-reads it rather than trusting an environment variable:

| Field | Used by |
| --- | --- |
| `basePath`, `loopbackPort` | Serve route generator, root-owned ingress proxy |
| `projectId`, `quota` | quota applier |
| `image`, `dataPath`, `network`, `mcs`, `secretNames`, `unitName` | the converge's own install step |

The plan is root-owned and every consumer runs the renderer's own
`apps-schema verify-plan` against it: a foreign path, a port outside
20000-29999, a quota outside 1 byte-50G, a duplicate or non-numeric project id,
a bad image reference, a non-object entry or invalid JSON changes nothing.

## Repository and check

`homelab-apps` holds definitions only: `apps/<name>/app.toml` and, when an app
needs secrets, `secrets/apps.json` — a SOPS file over the platform recipients
(operator key, machine identity, three YubiKeys), committed still encrypted.
The design originally named a tenant-only age recipient whose identity decrypts
nothing else; it is not used, because the converge runs as root and already
holds the machine identity, so a second key would add a secret to protect
without narrowing that path. A definition may reference only keys under its own
`apps.<name>` section. Keys there are snake_case: a definition's
`secrets = ["api-key"]` maps to `api_key` by replacing `-` with `_`.

The required check named `apps-schema` runs this repository's validator from
`homelab-platform` at a SHA pinned in the tenant workflow — never a vendored
copy — and renders rather than only validating, because the host renders before
it applies. Both repositories are public, so the checkout needs no credential
and the tenant workflow carries no secret a pull request could read. The
validator reads the secrets file still encrypted: SOPS encrypts values only, so
key names are visible and no identity is needed.

`CODEOWNERS` names the operator for `.github/**`, `CODEOWNERS` itself and
`.sops.yaml`: an app-only PR needs no human approval, while a PR that changes
the check or the recipient list cannot merge without one. **Signed commits are
not required**, by operator decision: the agent runs unattended, so a signature
would prove possession of a key that has to live on the machine, not that a
human approved anything.

A `main` ruleset requires a pull request and the `apps-schema` check; the only
bypass actor is the repository admin role. The shell path was measured on
2026-11-22: `smores56-agent` (classic `repo` PAT, Write collaborator) pushed
`smores/agent-pr-proof`, opened PR #4, enabled squash auto-merge, and GitHub
merged it at 18:38:17Z with `apps-schema` green and no human approval because
the diff touched only one app definition in the tenant repository. A direct push of the same commit to
`main` was refused with `push declined due to repository rule violations`.
`scripts/agent-tenant-pr-probe.sh` repeats this: its read-only mode checks the
token identity, the Write role, the ruleset and the direct-push refusal, and
`--merge` opens and auto-merges the app-only PR. The read-only half runs weekly
from the `agent-probe` environment (`.github/workflows/agent-tenant-probe.yml`);
`--merge` stays a manual drill.

The App is gone as a credential too: the `github-apps` enrollment, its
`contents: write` scope and the minting code were retired on 2026-11-22
(`docs/secrets.md`). Every GitHub write in the tenant
path is the machine user's PAT through the shell, measured above.

## Bounds

- **Quota.** Nothing on the host can grow past the table: `state/apps`
  carries a 200G dataset quota, and `apply-apps-quota` gives each app a ZFS project id
  with the inherit flag and a project quota no larger than 50G. `--check`
  reports drift for a deploy check.
- **Egress.** `egress = "internet"` renders pasta, and a tenant-wide nftables
  rule (`apps-egress.service`) drops the `apps` account's traffic to
  IPv4 LAN, link-local, loopback, CGNAT/Tailscale and the metadata address.
  The rule names the account, not its number: nft resolves the name at load
  time, so the policy follows whatever uid systemd-sysusers allocated instead
  of matching nobody after the id moved. Any local address is matched with
  `fib daddr type local`, so a host address outside the private ranges is
  covered too. IPv6 is dropped for the tenant entirely. DNS (port 53) is the
  one exception, to any destination: pasta
  forwards the tenant's DNS as the tenant uid and the resolver may be the host
  stub, MagicDNS or a LAN router, so no static set can name it. An app can
  therefore still reach a resolver on the tailnet or LAN, but nothing else.
  `egress = "none"` joins the internal Podman network, which has no
  route out; Serve still reaches the loopback publish. Either class sits behind
  the same fail-closed table: a placeholder with the allow-list's name drops the
  whole account from earlier in boot, so a ruleset that fails to load leaves the
  tenant dropped rather than open (see Boot order).
- **Ingress.** Only Serve: core apps own the root paths on 443 and 8443,
  so `tailscale-serve` puts each app on `/apps/<name>` at 443 and
  removes a path the plan no longer names. Serve proxies to the app's
  `loopbackPort` on the host, and that listener belongs to
  `apps-ingress@<name>`, a root unit: `hosts/server/scripts/serve-apps-ingress.sh` binds
  `127.0.0.1:<loopbackPort>` and forwards over a unix socket into the
  container's network namespace, where it connects to `127.0.0.1:<port>`.

  A rendered unit publishes **nothing**. A rootless publish is performed by a
  forwarder running as the tenant uid, and the tenant egress table drops tenant
  traffic, so every published port timed out while that table was loaded —
  measured on the host for the tenant's own network and for plain pasta. The
  helper is root at both ends, listens only on loopback, and re-verifies the
  plan before it creates either end. A container restart destroys the namespace
  it joined, the unit exits, and systemd restarts it against the new pid.

  The instance **set** is reconciled from the plan at boot by
  `apps-ingress-reconcile.service` (`hosts/server/scripts/reconcile-apps-ingress.sh`):
  it starts one instance per app the plan names and stops the instances of a
  name the plan dropped. The template is static, so the converge is the only
  other thing that starts an instance, and without this reconcile a reboot
  restores the tenant's containers and leaves every `/apps/<name>` route
  answering nothing — measured on 2026-11-25, where the route stayed dead across
  six boots until a human started the unit (issue #150).

## Boot order

    sysusers -> apps-deny -> apps-egress
             -> apps-user
             -> zfs-ready@state-apps -> apps-quota
             -> systemd-logind -> user@<uid> (lingering) -> tenant units
             -> apps-ingress-reconcile (one ingress per planned app)

The reconcile is ordered after `systemd-logind` rather than after the tenant
manager, which a system unit cannot name: the helper it starts waits up to a
minute for its container to appear, so the manager's own start is the wait,
not a race.

The egress boundary is fail-closed, and what makes it so is a table, not only an
ordering. `apps-deny.service` loads a placeholder ruleset first: the
same table the allow-list uses, `inet apps_egress`, holding one chain
on the `output` hook at `priority filter` with one rule, `meta skuid apps drop`.
`apps-egress.service` then replaces it with the allow-list. A boot
where that replacement loads ends with the allow-list in force; a boot where it
does not — the unit fails, the vendor file is unreadable, the ruleset does not
parse — ends with the placeholder still armed, so the tenant is dropped rather
than left with no table at all and therefore unfiltered.

The replacement is atomic in the sense that matters: `nft -f` applies a file as a
single transaction, and the allow-list opens with
`destroy table inet apps_egress` before it redefines that table, so the
kernel moves from the blanket drop to the allow-list with no window in which
neither is in force, and a file that fails to parse leaves the drop exactly as it
was. The `destroy` is not optional for a second reason: a table block without it
adds rules to the existing chain instead of replacing it, which would leave the
placeholder's drop above the allow rules and deny the tenant everything.

Both units are ordered `After=systemd-sysusers.service` because both rulesets
name the account, which nft resolves when it loads the file, and the placeholder
unit is `Before=apps-egress.service` so the allow-list can never land
first and be overwritten by the placeholder. They carry `DefaultDependencies=no`,
so nothing else would order them there; the pool unit carries the same sysusers
ordering for the same reason, since it chowns `/var/lib/state/apps` to the account name.

The gate is that ordering, not a drop-in on the tenant's user manager. Each
prerequisite is `Before=systemd-logind.service`, so a lingering user manager —
and every tenant unit it starts — cannot come up before provisioning, the
placeholder (later replaced by the allow-list) and the quotas are in place. It
cannot be expressed as `Requires=` on the tenant's units: those are user units,
and a user manager cannot resolve a system unit, so
`Requires=apps-user.service` in one fails the unit with "Unit … not
found" instead of ordering it. The old
`user@<uid>.service.d` drop-in had the propagation (restarting a prerequisite
stopped the tenant) but its numeric name meant it would silently stop applying
the moment the uid moved, which is the failure this design rejects; a name-based
equivalent is a system unit that gates the tenant's manager by account name.

A host that grows one back is outside this plane's reach: the converge reads no
drop-in, and the image checks only prove what a build ships. The file that did
this survived a week on the host while six app revisions reverted (#152), which is
why the ordering above is named units rather than a drop-in.

Limits are properties of each rendered app unit, not of `user-<uid>.slice`:
every Quadlet carries `MemoryHigh`, `MemoryMax`, `CPUQuota` and `TasksMax` in
its `[Service]` section, which the generator puts in the service it starts. The
tenant's total is therefore the sum of the apps it runs, and the tenant's own
Podman (image layers, container storage) is bounded by nothing yet.

## What the deploy adds

The tenant's image policy is root-owned at
`/usr/share/homelab/apps-policy.json` and named by every rendered unit with
`PodmanArgs=--signature-policy=…`. It is `insecureAcceptAnything`: the flag names
*which* policy applies, and this one enforces nothing, so no tenant image is
signature-checked. What bounds a tenant image is the schema's tag rule (`image`
must be `repo:tag`, refused otherwise), the commit that moved it — every tag
floats on `AutoUpdate=registry` — and the reviewed definition, not a signature.
The risk is deliberate: `homelab-apps` is one unsupervised repository, and a
cosign key there would sign whatever that repository's automation produced.

The plan's per-app memory, CPU and task limits are unit settings, so they bound
each container's cgroup directly. The tenant user's `/var` home (image layers, container storage) is not
on a dataset and has no quota yet — the accepted gap until a dataset or quota is
designed for it.

## What converges a revision

`scripts/deploy-apps.sh` is the only writer of the tenant. It is installed as
`/usr/libexec/deploy-apps`, with `sync` to converge the host to the tenant's
`main` and `status` to report what the host holds.

**The tick is five minutes.** `apps.timer` fires `OnBootSec=5min` and
`OnUnitActiveSec=5min` and starts `apps.service`, which runs
`/usr/libexec/deploy-apps sync`. One run, in this order:

1. **Lock, then sweep.** The run takes `/run/deploy/deploy.lock`, the
   one lock a manual run and the timer share, so a hand-started converge queues
   behind a tick rather than racing one. It then removes every work directory
   under `/var/lib/homelab/deploy/work` older than an hour: those hold the
   decrypted tenant secrets, and one that outlived its run belongs to no live
   process.
2. **Resolve the tenant's `main`.** The tip comes from the GitHub API
   (`api.github.com/repos/smores56/homelab-apps/commits/main` by default) through
   `curl` and `jq` — the image has no git, and a clone would be a mutable working
   copy the host has no use for. The answer is validated as 40 hex, so a
   rate-limit body or a captive portal fails the run instead of resolving to an
   empty commit.
3. **Compare with the marker.** `/var/lib/homelab/apps/commit` holds the commit
   this host last converged to. Equal means the tree is already installed: the run
   moves images, probes and pings the check. A no-op that probes clean writes
   nothing (it also refreshes `previous` to this tip); one that fails writes the
   failure counter and can revert, below.
4. **Fetch and render.** The commit's tarball comes from `codeload.github.com`
   into a `0700` work directory, and a tree with no `apps/` is refused — an
   operator who means to empty the tenant leaves the directory. `secrets/apps.json`
   is decrypted once with the machine identity through `sops`, to a `0600` file in
   the same work directory, and `apps-schema.py` renders the tree against it.
   `render` runs with `--allow-empty`, which the deploy alone uses: a tenant filled
   and then emptied is a tenant meant to be empty.
5. **Secrets, then units.** Each planned Podman secret is created or replaced
   first (`--replace` is what makes a rotation land), because it must exist before
   the app that mounts it starts. Every rendered `.container` and `.network` is
   then written into `/var/home/apps/.config/containers/systemd` and the plan is
   installed as `/var/lib/homelab/apps/plan.json`. The tenant's manager is
   reloaded, and every planned app is `enable --now` and then `restart`ed.
   Convergence is total: a tree change restarts every planned app once, because a
   differential restart needs a record of what was restarted, and a record that
   can lag a crash is the thing this program exists without.
6. **Remove what left the plan.** A unit the plan no longer defines is stopped and
   deleted, `apps-ingress-reconcile` is restarted so the `/apps/<name>`
   instances match the plan, and a Podman secret that left it is removed. Only a
   file whose first line is `# Rendered from apps/` is deleted: anything else in
   that directory is the operator's.
7. **Move images, mark, probe.** `podman auto-update` pulls every floated tag —
   `image` is `repo:tag`, each rendered unit carries `AutoUpdate=registry`, and
   only the app whose tag digest moved is restarted, with the previous image
   rolled back when the new one fails to start. A tenant image that starts and
   then misbehaves is a revert of the tenant commit, never a host change: the
   tenant's definition is the reviewed artifact. The host's own application
   images follow the same float, and their restore point is the nightly
   pre-update snapshot of `state/*` (`hosts/server/runbook.md`, "Roll back an app
   update"). The commit marker is
   written **last**, so a run that dies anywhere earlier leaves the previous
   commit recorded and the next tick converges again. Finally the run connects to
   every planned app's loopback port on `127.0.0.1`.

**The marker records convergence, never health.** A container that starts and then
dies leaves the marker where it is and the probe is what reports it. One failed
probe is a page; two consecutive ones revert once:

- before the marker moves, the commit it replaces is written to
  `/var/lib/homelab/apps/previous`;
- each failed probe increments `/var/lib/homelab/apps/failed-ticks`;
- at two, the run re-runs the same sync at `previous`, records
  `/var/lib/homelab/apps/reverted-to`, and pages with both commits. The page
  names the two residuals: the reverted tree is not current main, and an image
  tag floats independently (`AutoUpdate=registry`), so the container image may
  still be the newer one;
- the failed commit is recorded in `/var/lib/homelab/apps/failed`, and a tick
  whose tip is still that commit pages instead of re-applying it, so the host
  cannot flap between two commits;
- a successful probe clears the counter. A forward tick that serves clears the
  revert records; a tick at the reverted commit leaves them in place.

The four files are ordinary files under `/var/lib/homelab/apps`. Clear them by
hand only after the tenant's `main` has moved past the failed commit; otherwise
the next tick would re-apply the tree the revert moved away from. A run that
dies mid-install leaves the previous commit recorded, so the next tick rewrites
the same tree rather than trusting it.

**A failed run pages.** The probe names every app it could not reach, the run exits
non-zero, and `apps.service` carries
`OnFailure=deploy-page@%n.service`: `deploy-page` reads the dead-man URL from
`/run/homelab/secrets/notifications.yaml` and posts the failed unit with the
tail of its status. A registry that is unreachable costs the tick, not the
converge — the image moves on the next one.

**Quota is a boot input, not a converge step.** `apps-quota.service`
applies the dataset quota and one project quota per planned app before the
tenant's manager exists, and an unreadable plan fails that unit; the converge
installs the plan and leaves the quotas to the unit that owns them.

**The schema is what refuses a commit.** Nothing signature-checks a tenant image
(the policy above accepts anything, on purpose) and no commit signature is
required in that repository (operator decision). What bounds a commit is the
validator run before a unit is touched: a definition it rejects stops the run with
the installed plan untouched, is journaled with the reason, and pages. A rejected
definition is fixed forward with a new commit; nothing retries it.

**The tenant manager is reached as the tenant**, never through machined:

    runuser -u apps -- env -u DBUS_SESSION_BUS_ADDRESS \
      XDG_RUNTIME_DIR=/run/user/<uid> systemctl --user <verb> <unit>

`runuser` passes the caller's `DBUS_SESSION_BUS_ADDRESS` through, so it is unset
rather than inherited (an operator's session bus is not the tenant's), and the
tenant manager's private socket is what `XDG_RUNTIME_DIR` names.
`--machine=apps@.host` is a second route through machined with its own failure
mode. Nor may a caller capture that call's stdout: a pipe makes sd-bus run the
verb through `systemd-run --pipe`, which a system service is refused (`Failed to
set unit properties: Bad message`), so the output goes to the journal and never to
a command substitution.

**Serving means the loopback port.** An app that is `active` but never bound its
port is a failure, and the probe is what tells the two apart. That is also why no
unit that reads the plan is on greenboot's list
(`/usr/share/homelab/deploy-units.txt`), and why the converge rather than the
boot check is what refuses a revision: an app down an hour after the boot is an
apps revision, and a platform rollback for one would make the rollback mean the
wrong thing.

**Operators.** A merge to the tenant's `main` is the only routine path; the tick
does the rest. What an operator runs by hand:

```sh
sudo systemctl start apps     # a oneshot, queued behind the timer
deploy-apps status                      # the commit, the apps, the probe
journalctl -u apps
```

`status` takes no lock and writes nothing, so it answers while a sync is
mid-converge. An apps deploy reboots nothing; greenboot and its pre-userspace
counter are in `hosts/server/runbook.md`.
