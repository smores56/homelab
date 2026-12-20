# Secrets: one table for every credential and who can read it

Every credential this repository or one of its hosts holds, one row each. The
boot plane and application runtime secrets have separate authoritative
declarations: `units/secrets/state/index.json` maps a boot output to its bundle, key, owner,
mode and consumer, and the component manifests under `units/materia/state/components/*/`
declare the runtime secrets their owner consumes from the Materia SOPS vault
(each component states its key set in `Secrets = [...]`). The boot manifest
`units/hosts/server/state/rootfs/usr/share/homelab/secrets.manifest` is rendered from
`units/secrets/state/index.json` (`homelab-tooling secrets-check --shadow` is the
comparison).

The runtime vault is `units/materia/state/secrets/vault.yml`: one tracked SOPS YAML
document, component-scoped under `components.<component>.<secret>`, encrypted to
the same five age recipients as the boot ciphertext. Its values reach Podman
only through Materia's secret installer, which names each Podman secret
`materia-<secret>`; a component manifest may consume only secrets it declares,
and `homelab-tooling materia-vault check` refuses a cross-component reference.

`homelab-tooling secrets-operator edit <output>` runs as the operator, never as
root — root holds the machine key. `homelab-tooling secrets-operator stage
<output>` re-installs the boot bundle at `/var/lib/homelab/secrets`, restarts
`sops-decrypt.service` and names the consumers to restart.
`homelab-tooling secrets-operator rotate <output>` only re-wraps a boot bundle
with a new SOPS data key: it changes no credential. "edit + stage" below means
those two steps, with a new value from the provider first.

## The host's boot ciphertext

Each `units/secrets/state/*.json` boot row is ciphertext for five recipients — the machine
age identity (the unattended reader, staged root-only at
`/var/lib/homelab/age/keys.txt` from the kit), the admin identity and the three
YubiKeys. All five decrypt every row below; a decrypted value lands
`root:root 0400` under `/run/homelab/secrets`.

The table is rendered from `units/secrets/state/index.json` by
`homelab-tooling secrets-index table`: edit the index, never the table, and
`uv run pytest units/secrets/tests` fails while the two disagree.

<!-- BEGIN GENERATED: secrets table (homelab-tooling secrets-index table) -->
| Secret | Where it lives | Installed as | Read by |
| --- | --- | --- | --- |
| `restic-password.yaml` | `units/secrets/state/boot.json` key `restic.password`, value | `root:root` `0400` | `units/materia/state/components/agent/profiles.toml` |
| `r2-credentials.yaml` | `units/secrets/state/boot.json` key `r2`, env | `root:root` `0400` | `units/materia/state/components/agent/profiles.toml` |
| `tailscale.yaml` | `units/secrets/state/boot.json` key `tailscale`, document | `root:root` `0400` | `units/platform/state/systemd/units/tailscale-up.service.in` |
| `smores-password-hash.yaml` | `units/secrets/state/boot.json` key `smores.password_hash`, value | `root:root` `0400` | `units/tooling/src/homelab/tooling/render_ignition.py` |
| `notifications.yaml` | `units/secrets/state/boot.json` key `notifications`, document | `root:root` `0400` | `units/tooling/src/homelab/tooling/notify.py` |
<!-- END GENERATED: secrets table -->

### Rotating what `edit + stage` does not cover

Every boot row the list below does not name rotates with `edit + stage`.

- `restic-password.yaml`: the kit's restic-password item changes with it.
- `r2-credentials.yaml`: never hand-edited. `homelab-tooling cloudflare-derive` writes
  it from `restic-backup-rw-*`, then stage.
- `tailscale.yaml`: mint a single-use pre-authorized key in the Tailscale
  console, then edit + stage. The document keeps the key under `authkey:`
  because `units/platform/state/systemd/units/tailscale-up.service.in` greps that
  field.
- `smores-password-hash.yaml`: sha512crypt, since `chpasswd -e` takes the bare
  hash; read at install by `homelab-tooling render-ignition` and at every boot by
  `units/hosts/server/state/systemd/user-password.service`. Rotate per
  `units/hosts/server/runbook.md`, "3.3 Rotate the smores account password": the
  password itself is a kit item and is not in git.
- `notifications.yaml`: one `check: url` line per pinger. Edit + stage, then
  stage the edge's copy by hand (`units/hosts/edge/runbook.md`).

## The runtime vault

Runtime application and agent credentials live in the component-scoped vault
`units/materia/state/secrets/vault.yml`, under `components.<component>.<secret>`,
not in `units/secrets/state/boot.json` and not in the image.
`homelab-tooling materia-vault check` is keyless: it proves the vault's component
keys match the `Secrets = [...]` declaration of each component, every declared
secret has a consumer inside its own component, no other runtime path names the
`materia-<secret>` token, and no retired boot or pre-Materia secret reference
remains. The same check is part of the host static gate.

| Component | Secrets | Consumers |
| --- | --- | --- |
| `immich` | `immich-db-password` | `immich-server`, `immich-postgres` |
| `opdshelf` | `opdshelf-admin-password` | `opdshelf` |
| `beszel` | `beszel-agent-key`, `beszel-agent-token` | `beszel-agent` |
| `agent` | `agent-immich-api-key`, `agent-thundermail-app-password`, `agent-ui-assistant-password`, `simplefin-access-url`, `tinyfish-api-key` | `agent-config`, `agent-collect-calendar`, `agent-collect-finance`, `agent-local`, `agent-mail-stream`, `agentgateway` |
| `host-jobs` | `agent-github-token` | `github-capture` |
| `build-cache` | `build-cache-db-password`, `build-cache-database-url` | `build-cache-db`, `build-cache`, `build-cache-sweep` |

Rotate a runtime secret by editing the vault as the operator and committing the
new ciphertext; the host applies it on the next `materia-update.service` run and
restarts only the services whose resources changed:

```sh
sops --config .sops.yaml units/materia/state/secrets/vault.yml
git add units/materia/state/secrets/vault.yml
git commit -m 'chore(secrets): rotate the runtime credential'
```

Per-secret notes:

- `immich` `immich-db-password`: after the rollout, set the same password on the
  application's PostgreSQL user (`ALTER USER immich WITH PASSWORD ...`), then
  restart `immich-postgres` and `immich-server` (runbook §3.4).
- `agent` `agent-ui-assistant-password`: `units/hosts/server/runbook.md`, "3.5 Rotate
  the assistant and gateway credentials". The seed service writes `service.json`
  on every start and `agent-local` reads it when it starts; restart
  `agent-config.service` before `agent-local.service`. The file is `0600`,
  owned by assistant uid/gid `967`.
- `agent` `agent-immich-api-key`: held only by the `agentgateway` MCP broker as
  a 0400 mounted Podman secret and injected as `x-api-key`; after the vault edit
  is applied, restart `agentgateway.service`. `agentgateway-egress.service` is
  secret-free and does not restart, and `agent-jmap.service` mounts no secret.
- `agent` `agent-thundermail-app-password`: held by `agentgateway` (broker
  `x-thundermail-password` header injection) and the `agent-collect-calendar` /
  `agent-mail-stream` collectors. After apply, restart `agentgateway.service`
  and `agent-mail-stream.service`; the lazy `agent-collect-calendar.service`
  mounts the updated secret on its next timer run (or an explicit start). The
  `agent-jmap` adapter is secret-free at rest and receives the header per
  request, so it does not restart; `agentgateway-egress.service` is secret-free
  and does not restart.
- `agent` `simplefin-access-url`: re-issue the access URL at SimpleFIN and let
  the next `agent-collect-finance.service` timer run read it.
- `agent` `tinyfish-api-key`: the personal assistant receives the key directly as
  the `TINYFISH_API_KEY` environment secret in `agent-local` for built-in
  TinyFish websearch; restart `agent-local.service` after apply. `service.json`
  holds no key and `agentgateway-egress.service` is secret-free, so it does not
  restart. Coding agents receive the key from their own user environment; the
  coding agent's separate `opencode service set env TINYFISH_API_KEY` setting is
  updated outside homelab, and there is no shared search proxy.
- `host-jobs` `agent-github-token`: revoke the PAT at GitHub, then update the
  vault. The token must belong to `smores56` itself: the capture reads
  `/user/repos` for private repositories and the tool falls back to the public
  half of `/users/<owner>/repos` when the login differs, which the wrapper
  refuses. Only the `host-jobs` capture script reads it: the wrapper extracts
  the value from the `materia-agent-github-token` Podman secret with
  `podman secret inspect --showsecret`, passes it to the capture container as a
  mounted secret target `/run/secrets/github-token`, and hands it to `git`
  through `GIT_ASKPASS`. Neither a clone URL, the container's argv nor an archive
  `.git/config` ever holds it.
- `beszel-agent-key` and `beszel-agent-token`: generated by the Beszel hub; the
  values never enter Git except as ciphertext (`units/hosts/server/runbook.md`, "5.24
  Add the Beszel agent's secrets").
- `opdshelf-admin-password`: after the rollout, set the same password on the
  application's own admin user.
- `build-cache` `build-cache-db-password` and `build-cache-database-url`: the URL
  must embed the same password and target role `mbx`, database `mbx_cache`, host
  `build-cache-db:5432`. The database container mounts the password as
  `POSTGRES_PASSWORD_FILE`; the server and sweep receive the URL only through
  the `materia-build-cache-database-url` Podman secret environment variable. To
  rotate, run `ALTER USER mbx WITH PASSWORD ...`, write the matching password
  and URL to the vault, then restart `build-cache-db` and `build-cache`; the
  next sweep reads the new secret.

## The operator store

`units/secrets/state/cloudflare.json` is the operator-side ciphertext for the Cloudflare
credentials, so the operator can edit a value without touching a host. GitHub
environments, the host and the edge are sinks, never sources: this file is where
a value is authored.

| Secret | Where it lives | Who can read it | How it rotates |
| --- | --- | --- | --- |
| `platform-zone-rw-api-token` | `units/secrets/state/cloudflare.json`, and the `cloudflare` Actions environment secret `CLOUDFLARE_API_TOKEN` | the operator; `homelab-tooling tofu-cloudflare`; workflows in the `cloudflare` environment, which allows `main` only | re-issue in the Cloudflare dashboard, `sops units/secrets/state/cloudflare.json`, `gh secret set --env cloudflare` |
| `platform-zone-ro-api-token` | `units/secrets/state/cloudflare.json`, and `cloudflare-plan` as `CLOUDFLARE_PLAN_API_TOKEN` | read-only; workflows in `cloudflare-plan`, which allows any branch | same, into `cloudflare-plan` |
| `homelab-tofu-state-rw-*` (access-key id + secret) | `units/secrets/state/cloudflare.json`, and `cloudflare` as `R2_STATE_ACCESS_KEY_ID` / `R2_STATE_SECRET_ACCESS_KEY`; bucket policy scoped to `homelab-tofu-state` alone, never the backup pair | the operator; the `cloudflare` environment | re-issue the R2 token, sops edit, `gh secret set` |
| `homelab-tofu-state-ro-*` | `units/secrets/state/cloudflare.json`, and `cloudflare-plan` | read-only state reader | same, into `cloudflare-plan` |
| `restic-backup-rw-*` | `units/secrets/state/cloudflare.json`; the source `boot.json["r2"]` is derived from | the operator; `homelab-tooling cloudflare-derive` | re-issue, sops edit, re-derive `r2` |
| `restic-backup-ro-*` | `units/secrets/state/cloudflare.json`; sealed into the edge's public blob at `units/hosts/edge/state/rootfs/usr/share/homelab/recovery.secret`, which is ciphertext until the family password decrypts it | the reader at `recovery.sammohr.dev`; the kit carries the same read-only token | re-issue, sops edit, regenerate the blob (`units/recovery/README.md`), rebuild and deploy |

## Identities and keys

| Secret | Where it lives | Who can read it | How it rotates |
| --- | --- | --- | --- |
| Admin age identity | a passphrase-wrapped copy per machine, and a kit item; first recipient in `.sops.yaml` | the operator, for every `units/secrets/state/*` file and the Materia vault | `homelab-tooling secrets-operator rekey --rotate` after the recipient list changes; re-encrypt the vault too |
| Machine age identity | `/var/lib/homelab/age/keys.txt`, root-only, staged from the kit | root on the host; the unattended reader of `sops-decrypt.service` and `materia-update.service` | same |
| Three YubiKey age recipients | the physical keys | their holder | `homelab-tooling secrets-operator rekey --rotate` with the new recipients |
| `smores` account password | the kit only, Bitwarden plus the paper copy; git holds the sha512crypt hash | the operator | `units/hosts/server/runbook.md`, "3.3 Rotate the smores account password" |
| `luks-root` passphrase | a key slot on the OS disk, and the kit | the operator; Clevis (Tang + TPM2, threshold 2) is the unattended path | `cryptsetup luksAddKey` the new one, then remove the old slot |

What a checkout without a key proves: `uv run pytest units/secrets/tests`
reads the tracked ciphertext corpus and fails on drift. Every file must report
encrypted,
carry a complete `sops:` block — an armored age payload per recipient, `mac`,
`version`, `lastmodified` — hold no plaintext leaf outside that block, and every
`units/secrets/state/index.json` output must name a key its bundle holds. The same run puts
`homelab-tooling sops-policy check` against the real tree, so a recipient
`.sops.yaml` does not name, a dropped block, or a per-host rotation that drops
the machine identity fails locally with no key. The host static gate also runs
`uv run --locked --all-packages homelab-tooling materia-vault check`, which proves the runtime vault
keys and consumers stay inside their component.

That is metadata only: none of it proves a holder can decrypt. The test that
decrypts needs `SOPS_AGE_KEY_FILE` set to an identity that is a recipient — the
admin identity, staged by the operator — and reports a skip when it is unset or
unreadable, never a pass. With one, it runs `uv run --locked --all-packages homelab-tooling
sops-decrypt` over the bundles the committed manifest names.

## GitHub settings no token here can set

| Setting | Where it is set | Who applies it | Verify |
| --- | --- | --- | --- |
| `main` protection: PR with owner review and one approval, strict required checks, linear history, no force-push, no deletion, conversation resolution, `enforce_admins` false so the owner can bootstrap while the machine user and every other account stay bound | the GitHub API, `PUT /repos/smores56/homelab/branches/main/protection` | the owner with an admin token: the machine user and the owner's fine-grained token carry no Administration, and the recorded call answers `403 Resource not accessible by personal access token` | `GET` the same path |
| Actions: GitHub-owned and verified actions only, SHA pinning required, default `GITHUB_TOKEN` read-only and unable to approve reviews, every fork PR waits for owner approval | `/repos/smores56/homelab/actions/permissions`, `.../permissions/workflow`, `.../permissions/fork-pr-contributor-approval` | same, and the same recorded `403` | `GET` the three paths |
| Private vulnerability reporting on | `/repos/smores56/homelab/private-vulnerability-reporting` | same | the response is `{"enabled":true}` |
| `ghcr.io/smores56/homelab/laptop` is pullable | the package settings | the owner | the first push creates the package **private**: make it public, or `sudo podman login ghcr.io -u smores56` with a token that has `read:packages` (bootc pulls as root) |

## Rules an operator cannot infer

- The manifest and the bundle set land together: a boot output the manifest does not name is never extracted, and a bundle `units/secrets/state/index.json` does not name fails the decrypt's set comparison, takes every consumer down and rolls the deployment back.
- `/etc/homelab/secrets.manifest` is a copy — do not hand-edit it. Adding a boot secret is one commit: an index entry, its key in a bundle, and the consumer that reads it. Adding a runtime secret is one commit: the key under its component in the vault, the `Secrets = [...]` declaration, and the consuming resource inside that component.
- The ciphertext the image carries under `/etc/homelab/secrets` is a seed only: the decrypt's `ExecStartPre` never overwrites a bundle the host already has, so a new bundle arrives by itself and a rotation stays a host write.
- `boot.json["r2"]` is generated. A hand edit survives until the next `homelab-tooling cloudflare-derive` run.
- Nothing about the agent's GitHub write path is a GitHub App, and no `github-*` logical host may come back: the mounted token target and the wrapper script are the only path.
- `agent-github-token` is the operator's own PAT, mediated by the `host-jobs` component's Materia secret; the machine-user PAT was retired with the general agent.
- The agent may restart its runtime; it may not re-pin it. Bumping `agent-runtime` or the server image is a pull request to this repository, and the required approving review makes that your merge.
- The image signature policy on the laptop is the machine-local `/etc/containers/policy.json`: emptying it disables verification until the backup is restored, and it is the escape hatch of last resort.
- `luks-root` keeps a passphrase key slot beside Clevis and FIDO2. That slot is the kit's way in; a lost token must cost a passphrase, not the volume.
- Internal addresses, hostnames, account tags and recipients are configuration, not secrets: they live in `units/tofu/state/terraform.tfvars`, `docs/` or the manifests. Do not seal a value a manifest already publishes in the clear.
