# Secrets: one table for every credential and who can read it

Every credential this repository or one of its hosts holds, one row each. All
tracked ciphertext lives in one SOPS YAML file at
`units/materia/state/secrets/vault.yml`. Two keyless declarations sit beside it:
`units/secrets/state/index.json` maps a boot output to its bundle, key, owner,
mode and consumer, and the component manifests under
`units/materia/state/components/*/` declare the runtime secrets their owner
consumes (each component states its key set in `Secrets = [...]`). The boot
manifest
`units/hosts/server/state/rootfs/usr/share/homelab/secrets.manifest` is rendered
from `units/secrets/state/index.json` (`homelab-tooling secrets-check --shadow`
is the comparison) and the table below is rendered by
`homelab-tooling secrets-index table`: edit the index, never the table.

The vault's top-level roots are its unit-owner namespaces, in the fixed order
`components`, `dotfiles`, `hosts`, `recovery`, `tofu`, followed by the SOPS
metadata root `sops`:

| Root | Owner | Holds |
| --- | --- | --- |
| `components` | the Materia component named by the next key | declared runtime secrets under `components.<component>.<secret>`; every declared leaf exists in the tracked vault |
| `dotfiles` | legacy shared owner values | existing `dotfiles.engine.*` leaves retained untouched until the operator migration below; no current component manifest declares them |
| `hosts` | the host, today `hosts.server` | the two server boot outputs (`smores.password_hash`, `notifications`) and the runtime backup source leaves (`restic.password`, `r2`) |
| `tofu` | the tofu unit | Cloudflare API tokens and R2 state keys used by OpenTofu and its workflows |
| `recovery` | the recovery unit | the read-only backup R2 key sealed into the edge recovery blob and kit |
| `sops` | SOPS | the file's metadata block, not a secret leaf |

Structured namespace keys are `snake_case`. Component secret names stay
`kebab-case` because they become literal `materia-<secret>` Podman secret names,
and each is prefixed with its owning component; a component manifest may consume
only secrets it declares, and `homelab-tooling materia-vault check` is keyless
and refuses a cross-component reference. Notification keys under
`hosts.server.notifications` keep the exact check identifier from
`units/platform/state/notify/checks.tsv`.

The single generated creation rule in `.sops.yaml` is keyed to
`units/materia/state/secrets/vault.yml` with the canonical five age recipients;
SOPS matches absolute file paths, so the rule is suffix-matched and
`homelab-tooling sops-policy check` rejects any other tracked ciphertext. It is
rendered from `homelab-tooling sops-policy`; there are no separate per-plane
policy profiles or user-domain policy configs.

`homelab-tooling secrets-operator edit <output>` runs as the operator, never as
root — root holds the machine key. `homelab-tooling secrets-operator stage
<output>` projects the indexed `hosts.server` leaves into the age-encrypted
boot bundle at `/var/lib/homelab/boot-secrets`, restarts `sops-decrypt.service`
and names the consumers to restart. `homelab-tooling boot-secrets render` is
the explicit generator behind that step: it accepts `--vault FILE` (the
central SOPS vault) or `--input FILE` (operator JSON), `--recipient` (defaults
to the canonical machine recipient), refuses to overwrite an existing output
without `--force`, and never prints or writes a decrypted value.
`homelab-tooling secrets-operator rotate <output>` re-wraps the central vault
with a new SOPS data key and stages a fresh boot bundle: it changes no
credential. "edit + stage" below means those two steps, with a new value from
the provider first. `list` prints the indexed outputs and `verify` runs the
keyless policy, index and manifest checks.

## The host's encrypted boot bundle

The boot outputs are the indexed `hosts.server` leaves of the central vault,
and there are exactly two: `notifications.yaml` and
`smores-password-hash.yaml`. The vault remains the one tracked ciphertext for
all unit-owner namespaces and five recipients — the machine age identity, the
admin identity and the three YubiKeys. `homelab-tooling boot-secrets render`
decrypts only those two indexed `hosts.server` leaves as the operator, renders
their manifest shapes in memory and encrypts the resulting boot-only bundle to
the machine recipient (or an explicit `--recipient`). The ciphertext is written
mode `0600` to a root-only host destination; the server image and module trees
bake neither `vault.yml`, `/etc/homelab/secrets/vault.yml` nor
`secrets.index.json`.

**Provisioning and staging.** Before rendering Ignition, run
`homelab-tooling boot-secrets render` from the operator checkout with the
admin `SOPS_AGE_KEY_FILE`. It writes the ciphertext to
`units/hosts/server/state/ignition/operator/boot-secrets` by default;
`render-ignition` embeds that ciphertext at `/var/lib/homelab/boot-secrets`
(root:root `0600`) in the install Ignition. On the running host
`homelab-tooling secrets-operator stage <output>` writes the same kind of
bundle atomically to `/var/lib/homelab/boot-secrets`; a rotation replaces only
that file, so no `bootc` rebuild is required. `sops-decrypt` reads the
host-staged bundle and the image's
`/usr/share/homelab/secrets.manifest`, decrypts with the machine identity at
`/var/lib/homelab/age/keys.txt` (staged root-only from the kit), and writes the
exact manifest set `root:root 0400` under `/run/homelab/secrets`. A missing
identity, bundle or manifest, an age failure, or a bundle/manifest set
mismatch fails closed without printing plaintext.

**Delivery boundary.** The runtime central vault holds `tofu`, `recovery`, the
declared component values, existing legacy `dotfiles` leaves and the two
backup source leaves for Materia consumers and operator tooling. It is never
copied into the server image; only the two-output boot-only bundle is projected
for the host, and its ciphertext carries no key. The machine identity remains
the unattended reader of the host-staged bundle. The R2 credential and Restic
password are not boot outputs: the smortress-only `backups` component's root
oneshot (`backup-secrets-render.service`) extracts the existing
`hosts.server.restic.password` and `hosts.server.r2` leaves from the central
vault at runtime with `/usr/bin/sops` and the machine age identity, and writes
the root-only `/run/homelab/secrets/restic-password.yaml` and
`/run/homelab/secrets/r2-credentials.yaml` files.

**Cutover note.** Reconcile any old host-staged rotation into
`units/materia/state/secrets/vault.yml`, run `boot-secrets render` (or
`secrets-operator stage`) with the operator identity, then stage the machine
age identity at `/var/lib/homelab/age/keys.txt` and restart
`sops-decrypt.service`. The old `/var/lib/homelab/secrets` store and
`/etc/homelab/secrets` seed are no longer read; the `backups` component extracts
the existing `hosts.server.restic.password` and `hosts.server.r2` leaves at
runtime and renders `/run/homelab/secrets/restic-password.yaml` and
`/run/homelab/secrets/r2-credentials.yaml`. Remove stale copies after decrypt
proves only `notifications.yaml` and `smores-password-hash.yaml` and
`backup-secrets-render.service` proves both runtime files.

The table is rendered from `units/secrets/state/index.json` by
`homelab-tooling secrets-index table`: edit the index, never the table, and
`uv run pytest units/secrets/tests` fails while the two disagree. The
`profiles.toml` consumers named below are generated from the single backup
spec at `units/tooling/src/homelab/tooling/backups.py`; edit that spec and run
`uv run --locked --all-packages homelab-tooling backups render`, never the
generated native profiles or backup services by hand.

<!-- BEGIN GENERATED: secrets table (homelab-tooling secrets-index table) -->
| Secret | Where it lives | Installed as | Read by |
| --- | --- | --- | --- |
| `notifications.yaml` | `units/materia/state/secrets/vault.yml` key `hosts.server.notifications`, document; projected into `boot-secrets` | `root:root` `0400` | `units/boot-helper/src/homelab/boot_helper/notify.py` |
| `smores-password-hash.yaml` | `units/materia/state/secrets/vault.yml` key `hosts.server.smores.password_hash`, value; projected into `boot-secrets` | `root:root` `0400` | `units/tooling/src/homelab/tooling/render_ignition.py` |
<!-- END GENERATED: secrets table -->

### Rotating what `edit + stage` does not cover

Every boot row the list below does not name rotates with `edit + stage`.

- `smores-password-hash.yaml`: sha512crypt, since `chpasswd -e` takes the bare
  hash; read at install by `homelab-tooling render-ignition` and at every boot by
  `units/hosts/server/state/systemd/user-password.service`. Rotate per
  `units/hosts/server/runbook.md`, "3.3 Rotate the smores account password": the
  password itself is a kit item and is not in git.
- `notifications.yaml`: one `check: url` line per pinger. Edit + stage, then
  stage the edge's copy by hand (`units/hosts/edge/runbook.md`).
  `units/platform/state/notify/checks.tsv` still declares `smortress-data` and
  `data-health` probes it, but no URL key exists in `hosts.server.notifications`
  today; the undeclared `smortress-restic` key was pruned. Provisioning a real
  `smortress-data` URL and adding its key is an operator follow-up.

## The runtime vault

Runtime application and agent credentials live in the same central vault
`units/materia/state/secrets/vault.yml`, under `components.<component>.<secret>`.
`homelab-tooling materia-vault check` is keyless: it proves every component
manifest declares only leaves present in the tracked vault, every declared
secret has a consumer inside its own component, no other runtime path names
the `materia-<secret>` token, and no retired boot or pre-Materia secret
reference remains. The check permits only the three named legacy `components.agent`
leaves awaiting operator cleanup (below). The same check is part of the host
static gate.

| Component | Declared Secrets | Consumers |
| --- | --- | --- |
| `immich` | `immich-db-password` | `immich-server`, `immich-postgres` |
| `opdshelf` | `opdshelf-admin-password` | `opdshelf` |
| `beszel` | `beszel-agent-key`, `beszel-agent-token` | `beszel-agent` |
| `agent` | `agent-assistant-password`, `agent-coding-github-token`, `agent-coding-password`, `agent-immich-api-key`, `agent-tinyfish-api-key` | `agent-coding`, `agent-local`, `agentgateway` |
| `collectors` | none (`Secrets = []`) | `mbsync.service`, `vdirsyncer.service` and `collectors-finance.sh` are prepared for the three migration-gated Podman secrets below |
| `agent-laptop` | `agent-laptop-coding-password` | `agent-coding` |
| `owner-secrets` | none (`Secrets = []`) | `owner-secrets-render.sh` is prepared for the five migration-gated Podman secrets below |
| `backups` | none (`Secrets = []`) | `backup-secrets-render.sh` extracts the existing `hosts.server.restic.password` and `hosts.server.r2` leaves at runtime |
| `host-jobs` | `host-jobs-github-token` | `github-capture` |
| `build-cache` | `build-cache-db-password`, `build-cache-db-url` | `build-cache-db`, `build-cache`, `build-cache-sweep` |
| `warpgate` | `warpgate-encryption-key`, `warpgate-admin-password`, `warpgate-admin-token` | `warpgate-bootstrap.service`, `warpgate` |

#### Pending owner/operator SOPS migration gates

The tracked vault is restored byte-for-byte from `main` and cannot be
re-encrypted in this branch without the admin age identity. No manifest may
declare a leaf absent from it, so these component-scoped additions are prepared
in their resources and intentionally gated until the owner/operator performs
one SOPS migration:

| Future vault leaf | Source / value | Prepared consumer |
| --- | --- | --- |
| `components.collectors.collectors-fastmail-mail-password` | new Mail-only Fastmail app password | `mbsync.service` at `/run/secrets/fastmail-mail-password` |
| `components.collectors.collectors-fastmail-calendar-password` | new Calendars-scoped Fastmail app password | `vdirsyncer.service` at `/run/secrets/fastmail-calendar-password` |
| `components.collectors.collectors-simplefin-access-url` | SimpleFIN access URL | `collectors-finance.sh` via `finance.service` |
| `components.owner-secrets.github-token` | existing `dotfiles.engine.github.personal_pat` value | `~/.config/gh/token` |
| `components.owner-secrets.smortress-private-key` | existing `dotfiles.engine.ssh.smortress_private_key` value | `~/.ssh/id_smortress` |
| `components.owner-secrets.opencode-server-password` | existing `dotfiles.engine.opencode.remote_password` value | `~/.config/opencode/server-password` |
| `components.owner-secrets.fastmail-caldav-password` | existing `dotfiles.engine.fastmail.calendar_app_password` value, kept equal to `components.collectors.collectors-fastmail-calendar-password` | `~/.config/noctalia/fastmail-caldav-password` |
| `components.owner-secrets.sops-age-key` | owner-supplied wrapped age key (`~/.config/sops/keys.age` / recovery kit; no vault leaf exists today) | `~/.config/sops/keys.age` |
| `components.agent-laptop.agent-laptop-github-token` | laptop coding GitHub PAT (distinct from `host-jobs-github-token`) | `agent-laptop-agentgateway` at `/run/secrets/agent-laptop-github-token` |
| `components.agent-laptop.agent-laptop-tinyfish-api-key` | TinyFish API key | `agent-laptop-agentgateway` at `/run/secrets/agent-laptop-tinyfish-api-key` |

The three retired existing leaves `components.agent.agent-fastmail-api-token`
(the former JMAP token), `components.agent.agent-fastmail-app-password` and
`components.agent.agent-simplefin-access-url` remain encrypted in the tracked
vault untouched, have no consumer and are allowed as the only named orphans by
`homelab-tooling materia-vault check` (`PENDING_VAULT_CLEANUP`) until the same
operator migration.

To complete the migration with the admin age identity in an operator checkout:

1. Run `sops --config .sops.yaml units/materia/state/secrets/vault.yml` and add
   the ten leaves above with real values (and remove the three retired
   `agent` leaves); never paste a value into a shell history, log or chat.
2. Add `collectors-fastmail-mail-password`,
   `collectors-fastmail-calendar-password` and
   `collectors-simplefin-access-url` to
   `units/materia/state/components/collectors/MANIFEST.toml` `Secrets`, and the
   five names (`github-token`, `smortress-private-key`,
   `opencode-server-password`, `fastmail-caldav-password`, `sops-age-key`) to
   `units/materia/state/components/owner-secrets/MANIFEST.toml` `Secrets`, and
   the two laptop broker leaves (`agent-laptop-github-token`,
   `agent-laptop-tinyfish-api-key`) to
   `units/materia/state/components/agent-laptop/MANIFEST.toml` `Secrets`.
3. Remove the migration gate entries from
   `OWNER_MIGRATION_SECRETS` in `units/materia/src/homelab/materia/source.py`
   and `PENDING_VAULT_CLEANUP` in
   `units/tooling/src/homelab/tooling/materia_vault.py`, update the matching
   tests/docs, then run `mise run check`.
4. Remove the `Disabled = true` migration gate from
   `owner-secrets-render.service`, let `materia-update.service` apply on
   smortress and the laptop, then start `owner-secrets-render.service` and
   confirm the five owner files are present. The collector services are
   timer-driven oneshots: after the manifest and vault migration applies,
   start `mbsync.service`, `vdirsyncer.service` and `finance.service` (or let
   their timers run) and confirm the three Podman secrets are mounted or read.

Rotate a runtime secret by editing the vault as the operator and committing the
new ciphertext; the host applies it on the next `materia-update.service` run and
restarts only the services whose resources changed:

```sh
sops --config .sops.yaml units/materia/state/secrets/vault.yml
git add units/materia/state/secrets/vault.yml
git commit -m 'chore(secrets): rotate the runtime credential'
```

Per-secret notes:

- `agentgateway-egress.service` is secret-free and mounts no credential; the single `agentgateway` broker holds the Immich key, coding GitHub token and TinyFish key, and serves `/assistant/mcp` and `/coding/mcp` on `10.89.75.2:18011`.
- `immich` `immich-db-password`: after the rollout, set the same password on the
  application's PostgreSQL user (`ALTER USER immich WITH PASSWORD ...`), then
  restart `immich-postgres` and `immich-server` (runbook §3.4).
- `agent` `agent-assistant-password`: `units/hosts/server/runbook.md`, "3.5
  Rotate the assistant and gateway credentials". The assistant container
  receives the value directly as the `OPENCODE_SERVER_PASSWORD` environment
  Podman secret on `agent-local`; there is no separate seed service or
  `service.json`. The assistant state is `/var/lib/state/agent/local` (numeric
  uid/gid `967:967`) and its shared `opencode.json`, `AGENTS.md`, mise profile,
  shell wrapper and todo config remain read-only mounts from the Materia
  component. Restart `agent-local.service` after the vault applies. The
  owner's `~/.config/opencode/server-password` output is prepared by
  `owner-secrets` from the migration-gated
  `components.owner-secrets.opencode-server-password` Podman secret; keep the
  same password value across the assistant and coding secrets after migration.
- `agent` `agent-coding-password` and `agent-laptop` `agent-laptop-coding-password`:
  the coding-server remote password injected directly into the rootful numeric
  `1000:1000` containers as the `OPENCODE_SERVER_PASSWORD` environment Podman
  secret; no value enters argv, config or logs. The server and laptop component
  use their own scoped leaves; rotate
  `agent-coding-password`/`agent-laptop-coding-password` together with the
  migration-gated `owner-secrets.opencode-server-password` (once migrated)
  without printing them, then restart `agent-coding.service` on smortress or
  smorespro.
- `agent` `agent-coding-github-token`: a GitHub PAT distinct from
  `host-jobs-github-token`, held only by the server `agentgateway` broker as a
  0400 mounted Podman secret and injected as `Authorization: Bearer` upstream.
  The coding-agent container, home and config never hold it; the coding config
  reaches the broker at `http://10.89.75.2:18011/coding/mcp`. For the initial
  rollout the owner approved temporarily reusing the existing owner GitHub
  token value; replace it with a dedicated fine-grained PAT with the narrow
  repository/file/branch/pull-request/issue scopes when practical. To rotate
  or replace it, revoke the old PAT at GitHub, mint its replacement, run
  `sops --config .sops.yaml units/materia/state/secrets/vault.yml` to update
  `components.agent.agent-coding-github-token` without printing it, run
  `mise run check`, let the host apply the vault, then restart
  `agentgateway.service`. `agentgateway-egress.service` is secret-free and does
  not restart.
- `agent` `agent-immich-api-key`: held only by the server `agentgateway` MCP
  broker as a 0400 mounted Podman secret and injected as `x-api-key`; after the
  vault edit is applied, restart `agentgateway.service`.
  `agentgateway-egress.service` is secret-free and does not restart.
- `collectors` `collectors-fastmail-mail-password`: **owner-migration gated**
  — not yet present in the tracked vault or declared by the `collectors`
  manifest. The prepared `mbsync.service` mounts it 0400 at
  `/run/secrets/fastmail-mail-password` and reads it with `PassCmd` for
  `imap.fastmail.com:993` as `sam.mohr@fastmail.com`; the value never enters
  argv or a config file. After the operator adds
  `components.collectors.collectors-fastmail-mail-password` and declares it,
  reissue it in Fastmail, edit the vault without printing it, let the host
  apply it, and restart `mbsync.service`.
- `collectors` `collectors-fastmail-calendar-password`: **owner-migration
  gated** — not yet present in the tracked vault or declared by the `collectors`
  manifest. The prepared `vdirsyncer.service` mounts it 0400 at
  `/run/secrets/fastmail-calendar-password` and reads it through
  `password.fetch` for the CalDAV discovery root
  `https://caldav.fastmail.com/dav/`; the owner's vdirsyncer/Noctalia copy
  shares the value through the owner-secrets leaf below. After migration,
  rotate both leaves with the same new value without printing them, let the
  host apply, then restart `vdirsyncer.service` and
  `owner-secrets-render.service` on the owner hosts. There is no Fastmail JMAP
  token, JMAP adapter or mail folder tool surface.
- `collectors` `collectors-simplefin-access-url`: **owner-migration gated** —
  not yet present in the tracked vault or declared by the `collectors` manifest.
  `collectors-finance.sh` reads it through
  `podman secret inspect --showsecret` into a temporary file for
  `finance.service`; reissue the access URL at SimpleFIN, edit the vault
  without printing it, let the host apply it, and let the next finance timer
  run read it. The service validates the journal with `hledger check` after
  each pass.
- `owner-secrets` `github-token`, `smortress-private-key`,
  `opencode-server-password`, `fastmail-caldav-password`, `sops-age-key`:
  **owner-migration gated** — none of the `components.owner-secrets.*` leaves
  exists in the tracked vault yet, the manifest declares `Secrets = []`, and
  its oneshot service stays `State = "lazy"`, `Disabled = true`. Once
  migrated, root renders exactly five owner-only files under
  `/var/home/smores` mode `0600` owned by `1000:1000` from component-scoped
  Podman secrets; only smortress and the laptop include the component, the
  working Mac stays manual in 1Password. Missing/empty Podman secrets fail
  closed and no value appears in argv or logs.
- `backups`: the manifest declares `Secrets = []`; root's
  `backup-secrets-render.service` extracts the existing
  `hosts.server.restic.password` and `hosts.server.r2` leaves from the central
  vault with `/usr/bin/sops` and `/var/lib/homelab/age/keys.txt`, and renders
  `/run/homelab/secrets/restic-password.yaml` and
  `/run/homelab/secrets/r2-credentials.yaml` mode `0600` for the backup
  services; it is required by every generated backup service. The R2 secret
  value is the dotenv content (`AWS_ACCESS_KEY_ID=...`,
  `AWS_SECRET_ACCESS_KEY=...`, `AWS_DEFAULT_REGION=auto`) rendered from the
  existing `hosts.server.r2` leaf. Rotate the Restic password at
  `hosts.server.restic.password` or reissue the R2 token at `hosts.server.r2`,
  edit the vault, let the host apply it, then restart
  `backup-secrets-render.service` and the affected backup units.
- `agent` `agent-tinyfish-api-key`: held only by the server `agentgateway`
  broker as a 0400 mounted Podman secret and injected as `Authorization: Bearer`
  for TinyFish `search`; both `/assistant/mcp` and `/coding/mcp` expose only the
  reviewed `search` tool. Restart `agentgateway.service` after apply.
  `agentgateway-egress.service` is secret-free and does not restart. Neither
  the assistant nor coding container receives a direct key. The laptop broker's
  equivalent credential is the owner-migration-gated
  `components.agent-laptop.agent-laptop-github-token` and
  `components.agent-laptop.agent-laptop-tinyfish-api-key` pair below. Owner
  desktop settings using `opencode service set env TINYFISH_API_KEY` are
  outside homelab; there is no shared coding-agent search proxy.
- `host-jobs` `host-jobs-github-token`: revoke the PAT at GitHub, then update the
  vault. The token must belong to `smores56` itself: the capture reads
  `/user/repos` for private repositories and the tool falls back to the public
  half of `/users/<owner>/repos` when the login differs, which the wrapper
  refuses. Only the `host-jobs` capture script reads it: the wrapper extracts
  the value from the `materia-host-jobs-github-token` Podman secret with
  `podman secret inspect --showsecret`, passes it to the capture container as a
  mounted secret target `/run/secrets/github-token`, and hands it to `git`
  through `GIT_ASKPASS`. Neither a clone URL, the container's argv nor an archive
  `.git/config` ever holds it.
- `beszel-agent-key` and `beszel-agent-token`: generated by the Beszel hub; the
  values never enter Git except as ciphertext (`units/hosts/server/runbook.md`, "5.24
  Add the Beszel agent's secrets").
- `opdshelf-admin-password`: after the rollout, set the same password on the
  application's own admin user.
- `warpgate` `warpgate-encryption-key`: a base64-encoded 32-byte key
  (`openssl rand -base64 32`) that encrypts Warpgate's stored target
  credentials in the SQLite database. It is passed only as the
  `materia-warpgate-encryption-key` Podman environment secret during bootstrap,
  steady operation, GitOps apply and recovery/upgrade containers, never in argv
  or a config file. Keep it in SOPS custody with the state backup: restoring a
  database without the matching key leaves stored target credentials
  unreadable, and restoring with a different key is equally destructive. The
  cold restore, rebuild-from-empty-state and pinned-release migration dry-run
  are in `units/hosts/server/runbook.md` §5.33 and §5.37. Rotating the vault
  value alone is destructive — either restore a matching key or rebuild/re-enter
  target credentials — and a fresh bootstrap with a new key regenerates host
  and client keys and requires recommitting the live `client-ed25519` public
  line and redeploying targets before grants.
- `warpgate` `warpgate-admin-password`: the initial password for the built-in
  `admin` user, consumed only by `warpgate-bootstrap.service` from the
  `materia-warpgate-admin-password` Podman environment secret. Rotate it through
  the admin UI from the bootstrap value, enroll TOTP, set the admin HTTP
  credential policy to require both `Password` and `Totp`, prove a
  password-only admin login is refused, and update this vault leaf to the same
  new password ciphertext; changing the vault alone does not change the
  database user's password. If the password or TOTP is lost, Warpgate's
  interactive `recover-access admin` container temporarily resets the HTTP
  policy to password-only; immediately re-enroll TOTP, restore the
  Password+Totp policy and repeat the password-only refusal proof (`runbook`
  §5.31).
- `warpgate` `warpgate-admin-token`: the static admin API token for
  `--enable-admin-token`, held only as the `materia-warpgate-admin-token`
  Podman environment secret and later read by the root-only grant wrapper. It
  carries every admin API permission independent of any user session or TOTP,
  stays in smortress root's accepted blast radius (root can read the token,
  encryption key, DB, recordings and stored target client keys), and is never
  placed in git, argv, logs or the agent context. Rotate it by updating the
  vault, restaging the Podman secret through Materia apply and restarting
  `warpgate.service`; the old token stops working once the process restarts.
  Revoke active role assignments and review audit/recordings if token
  compromise is suspected.
- `build-cache` `build-cache-db-password` and `build-cache-db-url`: the URL
  must embed the same password and target role `mbx`, database `mbx_cache`, host
  `build-cache-db:5432`. The database container mounts the password as
  `POSTGRES_PASSWORD_FILE`; the server and sweep receive the URL only through
  the `materia-build-cache-db-url` Podman secret environment variable. To
  rotate, run `ALTER USER mbx WITH PASSWORD ...`, write the matching password
  and URL to the vault, then restart `build-cache-db` and `build-cache`; the
  next sweep reads the new secret.

## Operator and unit-owned secrets

The host, the edge, the recovery reader and GitHub environments are sinks, never sources: a value is authored under its unit-owner path in the central vault and then staged or published to its sinks.

| Secret path | Where it lives and who reads it | How it rotates |
| --- | --- | --- |
| `tofu.cloudflare.api_tokens.platform_zone_rw` | the central vault; `CLOUDFLARE_API_TOKEN` in the `cloudflare` Actions environment (`main` only) and `homelab-tooling tofu-cloudflare` | re-issue in the Cloudflare dashboard, `sops --config .sops.yaml units/materia/state/secrets/vault.yml`, `gh secret set --env cloudflare` |
| `tofu.cloudflare.api_tokens.platform_zone_ro` | the central vault; `CLOUDFLARE_PLAN_API_TOKEN` in `cloudflare-plan`, which allows any branch | re-issue, edit the vault, `gh secret set --env cloudflare-plan` |
| `tofu.cloudflare.r2_access_keys.tofu_state_rw.{access_key_id,secret_access_key}` | the central vault; `R2_STATE_ACCESS_KEY_ID` / `R2_STATE_SECRET_ACCESS_KEY` in `cloudflare`; bucket policy scoped to `homelab-tofu-state` alone, never the backup pair | re-issue the R2 token, edit the vault, `gh secret set --env cloudflare` |
| `tofu.cloudflare.r2_access_keys.tofu_state_ro.{access_key_id,secret_access_key}` | the central vault; `R2_STATE_READONLY_ACCESS_KEY_ID` / `R2_STATE_READONLY_SECRET_ACCESS_KEY` in `cloudflare-plan` | re-issue, edit the vault, `gh secret set --env cloudflare-plan` |
| `recovery.cloudflare.r2_access_keys.restic_backup_ro.{access_key_id,secret_access_key}` | the central vault; sealed into the edge's public blob at `units/materia/state/components/gateway/recovery.secret.json`, ciphertext until the family password decrypts it; the kit carries the same read-only token | re-issue, edit the vault, regenerate the blob (`units/recovery/README.md`), rebuild and deploy |

`homelab-tooling tofu-cloudflare` reads `tofu.cloudflare.api_tokens.platform_zone_rw`
and `tofu.cloudflare.r2_access_keys.tofu_state_rw` from the central vault when
the corresponding environment variables are unset; `tofu_state_ro` stays a
read-only workflow credential. Recovery blob sealing reads
`recovery.cloudflare.r2_access_keys.restic_backup_ro` from the same file; the
server backup R2 credential is the existing `hosts.server.r2` leaf rendered by
the runtime `backups` component; there are no separate `components.backups`
vault leaves and none are required.

## Owner files rendered by Materia

The `owner-secrets` Materia component is assigned to smortress and the laptop
only and is absent from the edge and work machines. It is **owner-migration
gated** until the five leaves below exist in the tracked vault: its manifest
declares `Secrets = []`, its renderer expects the five Podman secret names, and
the service fails closed when any is missing. The wrapper
`~/.local/bin/sops-age-key` remains the sole consumer of the fifth file.

| Future vault key (pending migration) | Output | Notes |
| --- | --- | --- |
| `components.owner-secrets.github-token` | `~/.config/gh/token` | owner shells only; migrate the existing `dotfiles.engine.github.personal_pat` value |
| `components.owner-secrets.smortress-private-key` | `~/.ssh/id_smortress` | owner SSH key; migrate `dotfiles.engine.ssh.smortress_private_key` |
| `components.owner-secrets.opencode-server-password` | `~/.config/opencode/server-password` | shared by owner `opencode`/`opencode-assistant` wrappers; migrate `dotfiles.engine.opencode.remote_password` |
| `components.owner-secrets.fastmail-caldav-password` | `~/.config/noctalia/fastmail-caldav-password` | shared with vdirsyncer/Noctalia; migrate `dotfiles.engine.fastmail.calendar_app_password` and match `components.collectors.collectors-fastmail-calendar-password` |
| `components.owner-secrets.sops-age-key` | `~/.config/sops/keys.age` | wrapped age key; no tracked vault source exists yet, owner must supply the value |

The manifest declares `Secrets = []` and its oneshot stays `State = "lazy"`,
`Disabled = true` until that migration lands; the renderer itself fails closed
for the missing Podman secrets. After migration, the renderer installs exactly
five `0600` files owned by `1000:1000` under `/var/home/smores`,
presence-checks and atomically replaces values, fails closed on a
missing/empty secret, and removes the retired owner copies
(`~/.config/opencode/.env`, `remote-password`, `assistant-password`,
`~/.config/zellij/web-token`). The work Mac stays manual in 1Password. Rotate a
value by editing the central vault as the operator, letting Materia apply it
and restarting `owner-secrets-render.service` on the owner hosts.

## Identities and keys

| Secret | Where it lives | Who can read it | How it rotates |
| --- | --- | --- | --- |
| Admin age identity | a passphrase-wrapped copy per machine, and a kit item; first recipient in `.sops.yaml` | the operator, for the central vault | `homelab-tooling secrets-operator rekey --rotate` after the recipient list changes; rekeys and re-encrypts the whole vault |
| Machine age identity | `/var/lib/homelab/age/keys.txt`, root-only, staged from the kit on each host | root on the host; the unattended reader of the host-staged boot bundle (`sops-decrypt.service`), `materia-update.service`, `gateway-update.service` and the smortress `backup-secrets-render.service` | same |
| Three YubiKey age recipients | the physical keys | their holder | `homelab-tooling secrets-operator rekey --rotate` with the new recipients |
| `smores` account password | the kit only, Bitwarden plus the paper copy; git holds the sha512crypt hash | the operator | `units/hosts/server/runbook.md`, "3.3 Rotate the smores account password" |
| `luks-root` passphrase | a key slot on the OS disk, and the kit | the operator; Clevis (Tang + TPM2, threshold 2) is the unattended path | `cryptsetup luksAddKey` the new one, then remove the old slot |

What a checkout without a key proves: `uv run pytest units/secrets/tests`
reads the tracked ciphertext corpus and fails on drift. Every tracked ciphertext
must report encrypted, carry a complete `sops:` block — an armored age payload
per recipient, `mac`, `version`, `lastmodified` — hold no plaintext leaf outside
that block, and resolve every `units/secrets/state/index.json` output in the
central vault's key structure. The same run puts `homelab-tooling sops-policy
check --repo .` against the real tree, so a recipient `.sops.yaml` does not
name, a dropped block, or a per-host rotation that drops the machine identity
fails locally with no key. `homelab-tooling check-sops-drift` compares the
committed `.sops.yaml` with the canonical render and checks the ciphertext
recipients keylessly. The host static gate also runs `uv run --locked
--all-packages homelab-tooling materia-vault check`, which proves the runtime
vault keys and consumers stay inside their component.

That is metadata only: none of it proves a holder can decrypt. The test that
decrypts needs `SOPS_AGE_KEY_FILE` set to an identity that is a recipient — the
admin identity, staged by the operator — and `age`, `age-keygen` and `sops`
installed; it reports a skip when any is unset or unreadable, never a pass.
With them,
`units/secrets/tests/test_policy.py::test_boot_decrypt_extracts_every_manifest_output`
derives that identity's age recipient, runs `homelab-tooling boot-secrets
render` from the central vault into a temporary age-encrypted bundle, rewrites
the manifest with the caller's uid/gid, runs `python -m homelab.tooling.cli
sops-decrypt` against the bundle, and asserts the extracted
`notifications.yaml` and `smores-password-hash.yaml` are non-empty and match
the two-output manifest. It never prints a decrypted value.

## GitHub settings no token here can set

| Setting | Where it is set | Who applies it | Verify |
| --- | --- | --- | --- |
| `main` protection: PR with owner review and one approval, strict required checks, linear history, no force-push, no deletion, conversation resolution, `enforce_admins` false so the owner can bootstrap while the machine user and every other account stay bound | the GitHub API, `PUT /repos/smores56/homelab/branches/main/protection` | the owner with an admin token: the machine user and the owner's fine-grained token carry no Administration, and the recorded call answers `403 Resource not accessible by personal access token` | `GET` the same path |
| Actions: GitHub-owned and verified actions only, SHA pinning required, default `GITHUB_TOKEN` read-only and unable to approve reviews, every fork PR waits for owner approval | `/repos/smores56/homelab/actions/permissions`, `.../permissions/workflow`, `.../permissions/fork-pr-contributor-approval` | same, and the same recorded `403` | `GET` the three paths |
| Private vulnerability reporting on | `/repos/smores56/homelab/private-vulnerability-reporting` | same | the response is `{"enabled":true}` |
| `ghcr.io/smores56/homelab/laptop` is pullable | the package settings | the owner | the first push creates the package **private**: make it public, or `sudo podman login ghcr.io -u smores56` with a token that has `read:packages` (bootc pulls as root) |

## Rules an operator cannot infer

- The manifest and the index land together: the manifest is rendered from
  `units/secrets/state/index.json` and every output row names bundle
  `boot-secrets` while its key resolves under `hosts.server` in the central
  vault. The rendered bundle is generated, never tracked; the decrypt compares
  its output set with the image manifest and fails closed when they disagree.
- `units/hosts/server/state/rootfs/usr/share/homelab/secrets.manifest` is the
  image author and `/run/homelab/secrets` is the tmpfs decrypt target; nothing
  is hand-copied under `/etc/homelab/secrets`. Adding a boot secret is one
  commit for its index entry, its key under `hosts.server` in the central
  vault and its consumer, plus `boot-secrets render` / `secrets-operator
  stage` to rotate it on hosts. Adding a runtime secret is one commit: the key
  under its component in the vault, the `Secrets = [...]` declaration, and the
  consuming resource inside that component.
- The host bundle at `/var/lib/homelab/boot-secrets` is the only boot
  ciphertext on the host. `boot-secrets render` refuses to overwrite an
  existing file without `--force`, refuses symlinks, and
  `secrets-operator stage` replaces it atomically after rendering; rotating a
  value never needs an image rebuild. No host image or module bakes a seed of
  the central vault.
- The backup R2 credential and Restic password are the existing
  `hosts.server.r2` and `hosts.server.restic.password` leaves; the root
  `backup-secrets-render.service` extracts both from the central vault into
  `/run/homelab/secrets/r2-credentials.yaml` and
  `/run/homelab/secrets/restic-password.yaml`, and the boot bundle carries
  neither. There is no derived operator copy. The three collectors leaves, five
  owner-secrets leaves and two laptop broker leaves are pending the operator SOPS migration above; no
  manifest declares them until then.
- Nothing about the agent's GitHub write path is a GitHub App, and no
  `github-*` logical host may come back: the mounted token target and the
  wrapper script are the only path.
- `host-jobs-github-token` is the operator's own PAT, mediated by the
  `host-jobs` component's Materia secret; the machine-user PAT was retired with
  the general agent.
- The agent may restart its runtime; it may not re-pin it. Bumping the upstream
  Wolfi/OpenCode pins or the host image is a pull request to this repository,
  and the required approving review makes that your merge.
- The container policy is one static `/etc/containers/policy.json` allowing registry pulls; there is no signing or verity layer.
- `luks-root` keeps a passphrase key slot beside Clevis and FIDO2. That slot is the kit's way in; a lost token must cost a passphrase, not the volume.
- Internal addresses, hostnames, account tags and recipients are configuration, not secrets: they live in `units/tofu/state/terraform.tfvars`, `docs/` or the manifests. Do not seal a value a manifest already publishes in the clear.
