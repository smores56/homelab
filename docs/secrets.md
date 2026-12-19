# Secrets: one table for every credential and who can read it

Every credential this repository or one of its hosts holds, one row each. The
boot plane and the application runtime secrets have separate authoritative declarations:
`secrets/index.json` maps a boot output to its bundle, key, owner, mode and
consumer, and the component manifests under `apps/materia/components/*/`
declare the runtime secrets their owner consumes from the Materia SOPS vault
(each component states its key set in `Secrets = [...]`). The boot manifest
`hosts/server/rootfs/usr/share/homelab/secrets.manifest` is rendered from
`secrets/index.json` (`infra/scripts/secrets-check.py --shadow` is the
comparison).

The runtime vault is apps/materia/secrets/vault.yml (the path is deliberately
not created in a keyless checkout): one SOPS YAML document, component-scoped
under `components.<component>.<secret>`, encrypted to the same five age
recipients as the boot ciphertext. Its values reach Podman only through Materia's
secret installer, which names each Podman secret `materia-<secret>`; a component
manifest may consume only secrets it declares, and `infra/scripts/materia-vault.py
check` refuses a cross-component reference.

`infra/scripts/secrets-operator.sh edit <output>` runs as the operator, never as
root — root holds the machine key. `infra/scripts/secrets-operator.sh stage
<output>` re-installs the boot bundle at `/var/lib/homelab/secrets`, restarts
`sops-decrypt.service` and names the consumers to restart.
`infra/scripts/secrets-operator.sh rotate <output>` only re-wraps a boot bundle
with a new SOPS data key: it changes no credential. "edit + stage" below means
those two steps, with a new value from the provider first.

## The host's boot ciphertext

Each `secrets/*.json` boot row is ciphertext for five recipients — the machine
age identity (the unattended reader, staged root-only at
`/var/lib/homelab/age/keys.txt` from the kit), the admin identity and the three
YubiKeys. All five decrypt every row below; a decrypted value lands
`root:root 0400` under `/run/homelab/secrets`.

The table is rendered from `secrets/index.json` by `infra/scripts/secrets-index.py
table`: edit the index, never the table, and `infra/scripts/tests/policy.bats`
fails while the two disagree.

<!-- BEGIN GENERATED: secrets table (infra/scripts/secrets-index.py table) -->
| Secret | Where it lives | Installed as | Read by |
| --- | --- | --- | --- |
| `canary.yaml` | `secrets/boot.json` key `canary`, document | `root:root` `0400` | `hosts/server/units/quadlet/pattern.container` |
| `restic-password.yaml` | `secrets/boot.json` key `restic.password`, value | `root:root` `0400` | `apps/materia/components/agent/profiles.toml` |
| `r2-credentials.yaml` | `secrets/boot.json` key `r2`, env | `root:root` `0400` | `apps/materia/components/agent/profiles.toml` |
| `tailscale.yaml` | `secrets/boot.json` key `tailscale`, document | `root:root` `0400` | `infra/lib/systemd/units/tailscale-up.service.in` |
| `smores-password-hash.yaml` | `secrets/boot.json` key `smores.password_hash`, value | `root:root` `0400` | `infra/scripts/render-ignition.sh` |
| `notifications.yaml` | `secrets/boot.json` key `notifications`, document | `root:root` `0400` | `infra/scripts/lib/notify.sh` |
<!-- END GENERATED: secrets table -->

### Rotating what `edit + stage` does not cover

Every boot row the list below does not name rotates with `edit + stage`.

- `restic-password.yaml`: the kit's restic-password item changes with it.
- `r2-credentials.yaml`: never hand-edited. `infra/scripts/cloudflare-derive.sh` writes
  it from `restic-backup-rw-*`, then stage.
- `tailscale.yaml`: mint a single-use pre-authorized key in the Tailscale
  console, then edit + stage. The document keeps the key under `authkey:`
  because `infra/lib/systemd/units/tailscale-up.service.in` greps that
  field.
- `smores-password-hash.yaml`: sha512crypt, since `chpasswd -e` takes the bare
  hash; read at install by `infra/scripts/render-ignition.sh` and at every boot by
  `hosts/server/units/systemd/user-password.service`. Rotate per
  `hosts/server/runbook.md`, "3.3 Rotate the smores account password": the
  password itself is a kit item and is not in git.
- `notifications.yaml`: one `check: url` line per pinger. Edit + stage, then
  stage the edge's copy by hand (`hosts/edge/runbook.md`).

## The runtime vault

Runtime application and agent credentials live in the component-scoped vault,
not in `secrets/boot.json` and not in the image. The retired secrets/apps.json
and secrets/agents.json bundles are gone; their values are migrated once by
the operator, with an explicit identity, before the first deploy:

```sh
export SOPS_AGE_KEY_FILE=/path/to/admin-keys.txt
python3 infra/scripts/materia-vault.py migrate --rev <commit-with-retired-bundles>
python3 infra/scripts/materia-vault.py check
```

`migrate` decrypts the retired bundles, writes the vault encrypted with the
canonical policy, and verifies the round-trip in a private temporary directory
without printing a value. `check` is keyless: it proves the vault's component
keys match the `Secrets = [...]` declaration of each component, every declared
secret has a consumer inside its own component, no other runtime path names the
`materia-<secret>` token, and no retired boot or pre-Materia secret reference
remains. The same check is part of the host static gate.

| Component | Secrets | Consumers |
| --- | --- | --- |
| `immich` | `immich-db-password` | `immich-server`, `immich-postgres` |
| `opdshelf` | `opdshelf-admin-password` | `opdshelf` |
| `beszel` | `beszel-agent-key`, `beszel-agent-token` | `beszel-agent` |
| `agent` | `agent-immich-api-key`, `agent-thundermail-app-password`, `agent-ui-assistant-password`, `simplefin-access-url`, `tinyfish-api-key` | `agent-media`, `source-watch`, `agent-config-seed`, `agent-collect-*`, `tinyfish-proxy` |
| `host-jobs` | `agent-github-token` | `github-capture` |

Rotate a runtime secret by editing the vault as the operator and committing the
new ciphertext; the host applies it on the next `materia-update.service` run and
restarts only the services whose resources changed:

```sh
sops --config .sops.yaml apps/materia/secrets/vault.yml
git add apps/materia/secrets/vault.yml
git commit -m 'chore(secrets): rotate the runtime credential'
```

Per-secret notes:

- `immich` `immich-db-password`: after the rollout, set the same password on the
  application's PostgreSQL user (`ALTER USER immich WITH PASSWORD ...`), then
  restart `immich-postgres` and `immich-server` (runbook §3.4).
- `agent` `agent-ui-assistant-password`: `hosts/server/runbook.md`, "3.5 Rotate
  the assistant's credentials". The seed service writes `service.json` on every
  start and `agent-local` reads it when it starts; restart the writer before the
  container.
- `agent` `simplefin-access-url`: re-issue the access URL at SimpleFIN.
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
  values never enter Git except as ciphertext (`hosts/server/runbook.md`, "5.24
  Add the Beszel agent's secrets").
- `opdshelf-admin-password`: after the rollout, set the same password on the
  application's own admin user.

## The operator store

`secrets/cloudflare.json` is the operator-side ciphertext for the Cloudflare
credentials, so the operator can edit a value without touching a host. GitHub
environments, the host and the edge are sinks, never sources: this file is where
a value is authored.

| Secret | Where it lives | Who can read it | How it rotates |
| --- | --- | --- | --- |
| `platform-zone-rw-api-token` | `secrets/cloudflare.json`, and the `cloudflare` Actions environment secret `CLOUDFLARE_API_TOKEN` | the operator; `infra/scripts/tofu-cloudflare.sh`; workflows in the `cloudflare` environment, which allows `main` only | re-issue in the Cloudflare dashboard, `sops secrets/cloudflare.json`, `gh secret set --env cloudflare` |
| `platform-zone-ro-api-token` | `secrets/cloudflare.json`, and `cloudflare-plan` as `CLOUDFLARE_PLAN_API_TOKEN` | read-only; workflows in `cloudflare-plan`, which allows any branch | same, into `cloudflare-plan` |
| `homelab-tofu-state-rw-*` (access-key id + secret) | `secrets/cloudflare.json`, and `cloudflare` as `R2_STATE_ACCESS_KEY_ID` / `R2_STATE_SECRET_ACCESS_KEY`; bucket policy scoped to `homelab-tofu-state` alone, never the backup pair | the operator; the `cloudflare` environment | re-issue the R2 token, sops edit, `gh secret set` |
| `homelab-tofu-state-ro-*` | `secrets/cloudflare.json`, and `cloudflare-plan` | read-only state reader | same, into `cloudflare-plan` |
| `restic-backup-rw-*` | `secrets/cloudflare.json`; the source `boot.json["r2"]` is derived from | the operator; `infra/scripts/cloudflare-derive.sh` | re-issue, sops edit, re-derive `r2` |
| `restic-backup-ro-*` | `secrets/cloudflare.json`; sealed into the edge's public blob at `hosts/edge/rootfs/usr/share/homelab/recovery.secret`, which is ciphertext until the family password decrypts it | the reader at `recovery.sammohr.dev`; the kit carries the same read-only token | re-issue, sops edit, regenerate the blob (`docs/recovery.md`), rebuild and deploy |

## Identities and keys

| Secret | Where it lives | Who can read it | How it rotates |
| --- | --- | --- | --- |
| Admin age identity | a passphrase-wrapped copy per machine, and a kit item; first recipient in `.sops.yaml` | the operator, for every `secrets/*` file and the Materia vault | `infra/scripts/secrets-operator.sh rekey --rotate` after the recipient list changes; re-encrypt the vault too |
| Machine age identity | `/var/lib/homelab/age/keys.txt`, root-only, staged from the kit | root on the host; the unattended reader of `sops-decrypt.service` and `materia-update.service` | same |
| Three YubiKey age recipients | the physical keys | their holder | `infra/scripts/secrets-operator.sh rekey --rotate` with the new recipients |
| `smores` account password | the kit only, Bitwarden plus the paper copy; git holds the sha512crypt hash | the operator | `hosts/server/runbook.md`, "3.3 Rotate the smores account password" |
| `luks-root` passphrase | a key slot on the OS disk, and the kit | the operator; Clevis (Tang + TPM2, threshold 2) is the unattended path | `cryptsetup luksAddKey` the new one, then remove the old slot |

What a checkout without a key proves: `bats infra/scripts/tests/policy.bats` reads the
tracked ciphertext corpus and fails on drift. Every file must report encrypted,
carry a complete `sops:` block — an armored age payload per recipient, `mac`,
`version`, `lastmodified` — hold no plaintext leaf outside that block, and every
`secrets/index.json` output must name a key its bundle holds. The same run puts
`infra/scripts/sops-policy.py check` against the real tree, so a recipient
`.sops.yaml` does not name, a dropped block, or a per-host rotation that drops
the machine identity fails locally with no key. The host static gate also runs
`python3 infra/scripts/materia-vault.py check`, which proves the runtime vault
keys and consumers stay inside their component.

That is metadata only: none of it proves a holder can decrypt. The test that
decrypts needs `SOPS_AGE_KEY_FILE` set to an identity that is a recipient — the
admin identity, staged by the operator — and reports a skip when it is unset or
unreadable, never a pass. With one, it runs `hosts/server/scripts/sops-decrypt.sh` over the
bundles the committed manifest names.

## The public builder's CA state

The public builder's two stateless step-ca instances are operator-only PKI
state, not SOPS ciphertext and not part of the runtime vault. Everything lives
root-only under `/var/lib/step-ca/pr` and `/var/lib/step-ca/main` (directories
`root:root 0700`, created by `hosts/server/rootfs/etc/tmpfiles.d/homelab.conf`)
and is never committed, sealed in SOPS, placed in `apps/materia/secrets/vault.yml`
or shipped by a container image. **Vault is not used**: the two CA passwords,
encrypted intermediate keys, serving certificates, edge bridge certificates,
CRL and optional static client certificates are host-only operator files, and
the offline kit copy of `/var/lib/step-ca` is their only backup.

| File under `/var/lib/step-ca/<tier>` | Valid for | Who can read it | How it rotates |
| --- | --- | --- | --- |
| `secrets/password` | until changed | root | random 32-byte value generated once with `openssl rand`; changing it requires re-encrypting the intermediate key or re-initializing that tier |
| `certs/root_ca.crt` | 10 years | public; copied to `/etc/caddy/builder/<tier>-root.crt` (`root:caddy 0640`) and to CI as the client trust root | replace only by re-initializing the tier; both CAs are independent, never share one root |
| `secrets/root_ca_key` | 10 years | root; the key stays encrypted at rest, recoverable only from the operator copy | re-initialize the tier; without it the root cannot sign a replacement intermediate |
| `certs/intermediate_ca.crt`, `secrets/intermediate_ca_key` | 10 years | root; the key stays encrypted at rest | re-initialize the tier or issue a new intermediate and roll the trust roots and NativeLink mounts together |
| `tls/serving.crt`, `tls/serving.key` | 8760h (1 year) | root; NativeLink reads the read-only mount | re-issue with `step certificate create --not-after 8760h --force` before expiry and restart NativeLink |
| `tls/bridge.crt`, `tls/bridge.key` | 8760h (1 year) | root; copied to `/etc/caddy/builder/<tier>-bridge.crt/.key` (`root:caddy 0640`) | re-issue before expiry, copy to the edge, restart Caddy |
| `tls/crl.pem` | 3650 days | public; NativeLink reads it read-only | re-sign with the intermediate and restart NativeLink; the `--no-db` CA has no CRL endpoint and CRL changes require a **NativeLink restart** |
| `static/client.crt`, `static/client.key` | 2160h (90 days) | root; the pair is staged into the CI secret store | re-issue every 90 days (`--not-after 2160h --force`), replace the CI secret, retire the old pair |

OIDC certificates are the preferred path: step-ca issues `clientAuth`
certificates with a one-hour lifetime (`minTLSCertDuration`,
`defaultTLSCertDuration` and `maxTLSCertDuration` are `1h`, `disableRenewal:
true`) only when the GitHub OIDC token matches the tier's audience, repository,
event and ref template. The 90-day static-certificate fallback signs client
certificates with the same tier intermediate and rotates them every 90 days; it
is documented in `hosts/server/runbook.md`, "5.30 Deploy the public builder and
step-ca", and is the only case where a client pair leaves the host for the CI
secret store. Live token exchange, mTLS and build proofs are in
`task:operator-runtime-validation`.

## GitHub settings no token here can set

| Setting | Where it is set | Who applies it | Verify |
| --- | --- | --- | --- |
| `main` protection: PR with CODEOWNERS review and one approval, strict required checks, linear history, no force-push, no deletion, conversation resolution, `enforce_admins` false so the owner can bootstrap while the machine user and every other account stay bound | the GitHub API, `PUT /repos/smores56/homelab/branches/main/protection` | the owner with an admin token: the machine user and the owner's fine-grained token carry no Administration, and the recorded call answers `403 Resource not accessible by personal access token` | `GET` the same path |
| Actions: GitHub-owned and verified actions only, SHA pinning required, default `GITHUB_TOKEN` read-only and unable to approve reviews, every fork PR waits for owner approval | `/repos/smores56/homelab/actions/permissions`, `.../permissions/workflow`, `.../permissions/fork-pr-contributor-approval` | same, and the same recorded `403` | `GET` the three paths |
| Private vulnerability reporting on | `/repos/smores56/homelab/private-vulnerability-reporting` | same | the response is `{"enabled":true}` |
| `ghcr.io/smores56/homelab/laptop` is pullable | the package settings | the owner | the first push creates the package **private**: make it public, or `sudo podman login ghcr.io -u smores56` with a token that has `read:packages` (bootc pulls as root) |

## Rules an operator cannot infer

- The manifest and the bundle set land together: a boot output the manifest does not name is never extracted, and a bundle `secrets/index.json` does not name fails the decrypt's set comparison, takes every consumer down and rolls the deployment back.
- `/etc/homelab/secrets.manifest` is a copy — do not hand-edit it. Adding a boot secret is one commit: an index entry, its key in a bundle, and the consumer that reads it. Adding a runtime secret is one commit: the key under its component in the vault, the `Secrets = [...]` declaration, and the consuming resource inside that component.
- The ciphertext the image carries under `/etc/homelab/secrets` is a seed only: the decrypt's `ExecStartPre` never overwrites a bundle the host already has, so a new bundle arrives by itself and a rotation stays a host write.
- `boot.json["r2"]` is generated. A hand edit survives until the next `infra/scripts/cloudflare-derive.sh` run.
- Nothing about the agent's GitHub write path is a GitHub App, and no `github-*` logical host may come back: the mounted token target and the wrapper script are the only path.
- `agent-github-token` is the operator's own PAT, mediated by the `host-jobs` component's Materia secret; the machine-user PAT was retired with the general agent.
- The agent may restart its runtime; it may not re-pin it. Bumping `agent-runtime` or the server image is a pull request to this repository, and the required approving review makes that your merge.
- The image signature policy on the laptop is the machine-local `/etc/containers/policy.json`: emptying it disables verification until the backup is restored, and it is the escape hatch of last resort.
- `luks-root` keeps a passphrase key slot beside Clevis and FIDO2. That slot is the kit's way in; a lost token must cost a passphrase, not the volume.
- Internal addresses, hostnames, account tags and recipients are configuration, not secrets: they live in `infra/tofu/terraform.tfvars`, `docs/` or the manifests. Do not seal a value a manifest already publishes in the clear.
