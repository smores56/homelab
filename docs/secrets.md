# Secrets: one table for every credential and who can read it

Every credential this repository or one of its hosts holds, one row each. Two
files are the authoritative sets for the host rows: `secrets/index.json` maps an
output to its bundle, key and consumer, and
`hosts/server/rootfs/usr/share/smortress/secrets.manifest` pins the owner, group,
mode and output shape it lands with.

`scripts/secrets-operator.sh edit <output>` runs as the operator, never as root — root
holds the machine key. `scripts/secrets-operator.sh stage <output>` re-installs the bundle
at `/var/lib/smortress/secrets`, restarts `smortress-sops-decrypt.service` and names the
consumers to restart. `scripts/secrets-operator.sh rotate <output>` only re-wraps a bundle
with a new SOPS data key: it changes no credential. "edit + stage" below means
those two steps, with a new value from the provider first.

## The host's ciphertext

Each `secrets/*.json` row is ciphertext for five recipients — the machine age
identity (the unattended reader, staged root-only at
`/var/lib/homelab/age/keys.txt` from the kit), the admin identity and the three
YubiKeys. All five decrypt every row below; a decrypted value lands
`root:root 0400` under `/run/smortress/secrets`.

| Secret | Where it lives | Who can read it | How it rotates |
| --- | --- | --- | --- |
| `canary.yaml` | `secrets/boot.json` key `canary`, `yaml` | root; `hosts/server/units/quadlet/pattern.container` probes it | edit + stage |
| `restic-password.yaml` | `secrets/boot.json` key `restic.password`, `value` | root; `hosts/server/scripts/restic-plane-common.sh` | edit + stage, and the kit's restic-password item changes with it |
| `r2-credentials.yaml` | `secrets/boot.json` key `r2`, `yaml` | root; `hosts/server/scripts/restic-plane-common.sh` | never hand-edited: `scripts/cloudflare-derive.sh` writes it from `restic-backup-rw-*`, then stage |
| `healthchecks.yaml` | `secrets/boot.json` key `healthchecks`, `yaml` | root; `hosts/server/scripts/restic-plane-common.sh` | edit + stage |
| `tailscale.yaml` | `secrets/boot.json` key `tailscale`, `yaml` under `authkey:` because the unit greps the field | root; `hosts/server/units/systemd/smortress-tailscale-up.service` | mint a single-use pre-authorized key in the Tailscale console, then edit + stage |
| `smores-password-hash.yaml` | `secrets/boot.json` key `smores.password_hash`, `value`: sha512crypt, since `chpasswd -e` takes the bare hash | root; `hosts/server/units/systemd/smortress-password.service` at every boot and `scripts/render-ignition.sh` at install | `hosts/server/runbook.md`, "3.3 Rotate the smores account password"; the password itself is a kit item and is not in git |
| `notifications.yaml` | `secrets/boot.json` key `notifications`: one `check: url` line per pinger (the restic url moves here in #1223) | root; `scripts/lib/notify.sh`, which `scripts/deploy-page.sh` and `scripts/deploy-apps.sh` source | edit + stage, and stage the edge's copy by hand (`hosts/edge/runbook.md`) |
| `immich-db-password.yaml` | `secrets/apps.json` key `immich.db_password` | root; `hosts/server/units/systemd/smortress-quadlet-secrets.service` turns it into a Podman secret via `hosts/server/scripts/quadlet-secrets.sh` | edit + stage, then set the same password on the database's own user |
| `opdshelf-admin-password.yaml` | `secrets/apps.json` key `opdshelf.admin_password` | root; `hosts/server/scripts/quadlet-secrets.sh` into a Podman secret | edit + stage, then the app's own admin password |
| `agent-local-api-key.yaml` | `secrets/agents.json` key `agent.local_api_key` | root; `hosts/server/scripts/quadlet-secrets.sh` into a Podman secret, and `hosts/server/scripts/agent-config-seed.sh` into `/var/lib/agent/local/.env`, `webui.env` and `/run/smortress/workspace.env` | edit + stage, then restart the writers and every container that reads them (`hosts/server/runbook.md`, "Rotate the agent's credentials") |
| `agent-general-api-key.yaml` | `secrets/agents.json` key `agent.general_api_key` | root; `hosts/server/scripts/quadlet-secrets.sh`, and `hosts/server/scripts/agent-config-seed.sh` into `/var/lib/agent/general/.env` and `webui.env` | same |
| `agent-hosted-key.yaml` | `secrets/agents.json` key `agent.hosted_key` | root; `hosts/server/scripts/quadlet-secrets.sh`, and `hosts/server/units/quadlet/agent-proxy.container` through `AGENT_PROXY_KEY_FILE`; never the gateway container | edit + stage, then restart `agent-proxy.service` |
| `agent-github-token.yaml` | `secrets/agents.json` key `agent.github_token`, `value`, root `0400`; `smortress-repo-archive.service` loads it as the systemd credential `github-token` | that unit alone: the capture hands it to `git` through `GIT_ASKPASS`, and neither a clone URL nor a `.git/config` in the archive ever holds it — no home directory, no shell, no container | revoke the PAT at GitHub, then edit + stage; both tokens are in `agents.json`, so one stage covers the pair |
| `sdlc-github-token.yaml` | `secrets/agents.json` key `agent.sdlc_github_token`, delivered as `/run/secrets/sdlc-token` and named by `SDLC_GH_TOKEN_FILE` | same as the row above | revoke and issue a replacement: a fine-grained PAT belongs to the account that owns the repository, so this one is `smores56`'s, cannot be handed to the machine user, and cannot be re-scoped |
| `agent-ui-personal-password.yaml` | `secrets/agents.json` key `ui.personal_password` | root; `hosts/server/scripts/agent-config-seed.sh` into `webui.env` and `/run/smortress/workspace.env` | edit + stage, then restart the writer and the two front ends (`hosts/server/runbook.md`, "Rotate the agent's credentials") |
| `agent-ui-general-password.yaml` | `secrets/agents.json` key `ui.general_password` | root; `hosts/server/scripts/agent-config-seed.sh` | edit + stage |
| `simplefin-access-url.yaml` | `secrets/agents.json` key `simplefin.access_url` | root; `hosts/server/scripts/quadlet-secrets.sh` | re-issue the access URL at SimpleFIN, then edit + stage |
| `tmail-bridge-password.yaml` | `secrets/agents.json` key `tmail.bridge_password` | root; `hosts/server/scripts/quadlet-secrets.sh` | edit + stage |
| `brave-sync-seed.yaml` | `secrets/agents.json` key `brave.sync_seed` | root; `hosts/server/scripts/quadlet-secrets.sh` | start a new sync chain in Brave, then edit + stage |

## The operator store

`secrets/*.json` is the same five-recipient rule, so the operator can edit a
value without touching a host. GitHub environments, the host and the edge are
sinks, never sources: this file is where a value is authored.

| Secret | Where it lives | Who can read it | How it rotates |
| --- | --- | --- | --- |
| `platform-zone-rw-api-token` | `secrets/cloudflare.json`, and the `cloudflare` Actions environment secret `CLOUDFLARE_API_TOKEN` | the operator; `scripts/tofu-cloudflare.sh`; workflows in the `cloudflare` environment, which allows `main` only | re-issue in the Cloudflare dashboard, `sops secrets/cloudflare.json`, `gh secret set --env cloudflare` |
| `platform-zone-ro-api-token` | `secrets/cloudflare.json`, and `cloudflare-plan` as `CLOUDFLARE_PLAN_API_TOKEN` | read-only; workflows in `cloudflare-plan`, which allows any branch | same, into `cloudflare-plan` |
| `homelab-tofu-state-rw-*` (access-key id + secret) | `secrets/cloudflare.json`, and `cloudflare` as `R2_STATE_ACCESS_KEY_ID` / `R2_STATE_SECRET_ACCESS_KEY`; bucket policy scoped to `homelab-tofu-state` alone, never the backup pair | the operator; the `cloudflare` environment | re-issue the R2 token, sops edit, `gh secret set` |
| `homelab-tofu-state-ro-*` | `secrets/cloudflare.json`, and `cloudflare-plan` | read-only state reader | same, into `cloudflare-plan` |
| `restic-backup-rw-*` | `secrets/cloudflare.json`; the source `boot.json["r2"]` is derived from | the operator; `scripts/cloudflare-derive.sh` | re-issue, sops edit, re-derive `r2` |
| `restic-backup-ro-*` | `secrets/cloudflare.json`; sealed into the edge's public blob at `hosts/edge/rootfs/usr/share/smoresnet/recovery.secret`, which is ciphertext until the family password decrypts it | the reader at `recovery.sammohr.dev`; the kit carries the same read-only token | re-issue, sops edit, regenerate the blob (`docs/recovery.md`), rebuild and deploy |

## Identities and keys

| Secret | Where it lives | Who can read it | How it rotates |
| --- | --- | --- | --- |
| Admin age identity | a passphrase-wrapped copy per machine, and a kit item; first recipient in `.sops.yaml` | the operator, for every `secrets/*` file | `scripts/secrets-operator.sh rekey --rotate` after the recipient list changes |
| Machine age identity | `/var/lib/homelab/age/keys.txt`, root-only, staged from the kit | root on the host; the unattended reader of `smortress-sops-decrypt.service` | same |
| Three YubiKey age recipients | the physical keys | their holder | `scripts/secrets-operator.sh rekey --rotate` with the new recipients |
| `smores` account password | the kit only, Bitwarden plus the paper copy; git holds the sha512crypt hash | the operator | `hosts/server/runbook.md`, "3.3 Rotate the smores account password" |
| `luks-root` passphrase | a key slot on the OS disk, and the kit | the operator; Clevis (Tang + TPM2, threshold 2) is the unattended path | `cryptsetup luksAddKey` the new one, then remove the old slot |

What a checkout without a key proves: `bats tests/secrets/policy.bats` reads the
tracked corpus and fails on drift. Every file must report encrypted, carry a
complete `sops:` block — an armored age payload per recipient, `mac`, `version`,
`lastmodified` — hold no plaintext leaf outside that block, and every
`secrets/index.json` output must name a key its bundle holds. The same run puts
`scripts/sops-policy.py check` against the real tree, so a recipient
`.sops.yaml` does not name, a dropped block, or a per-host rotation that drops
the machine identity fails locally with no key.

That is metadata only: none of it proves a holder can decrypt. The test that
decrypts needs `SOPS_AGE_KEY_FILE` set to an identity that is a recipient — the
admin identity, staged by the operator — and reports a skip when it is unset or
unreadable, never a pass. With one, it runs `hosts/server/scripts/sops-decrypt.sh` over the
bundles the committed manifest names.

## GitHub settings no token here can set

| Setting | Where it is set | Who applies it | Verify |
| --- | --- | --- | --- |
| `main` protection: PR with CODEOWNERS review and one approval, strict required checks, linear history, no force-push, no deletion, conversation resolution, `enforce_admins` false so the owner can bootstrap while the machine user and every other account stay bound | the GitHub API, `PUT /repos/smores56/homelab-platform/branches/main/protection` | the owner with an admin token: the machine user and the owner's fine-grained token carry no Administration, and the recorded call answers `403 Resource not accessible by personal access token` | `GET` the same path |
| Actions: GitHub-owned and verified actions only, SHA pinning required, default `GITHUB_TOKEN` read-only and unable to approve reviews, every fork PR waits for owner approval | `/repos/smores56/homelab-platform/actions/permissions`, `.../permissions/workflow`, `.../permissions/fork-pr-contributor-approval` | same, and the same recorded `403` | `GET` the three paths |
| Private vulnerability reporting on | `/repos/smores56/homelab-platform/private-vulnerability-reporting` | same | the response is `{"enabled":true}` |
| `ghcr.io/smores56/smorespro-image` is pullable | the package settings | the owner | the first push creates the package **private**: make it public, or `podman login ghcr.io -u smores56` with a token that has `read:packages` |

## Rules an operator cannot infer

- The manifest and the bundle set land together: an output the manifest does not name is never extracted, and a bundle `secrets/index.json` does not name fails the decrypt's set comparison, takes every consumer down and rolls the deployment back.
- `/etc/smortress/secrets.manifest` is a copy — do not hand-edit it. Adding a secret is one commit: an index entry, its key in a bundle, and the consumer that reads it.
- The ciphertext the image carries under `/etc/smortress/secrets` is a seed only: the decrypt's `ExecStartPre` never overwrites a bundle the host already has, so a new bundle arrives by itself and a rotation stays a host write.
- `boot.json["r2"]` is generated. A hand edit survives until the next `scripts/cloudflare-derive.sh` run.
- Nothing about the agent's GitHub write path is a GitHub App, and no `github-*` logical host may come back: the dispatcher's systemd credentials are the only path.
- An interactive session acts as `smores56`, the ruleset bypass actor. Only a general job gets the machine user, and the dispatcher, not the model, chooses the mount.
- The machine user's PAT is classic and non-expiring: what bounds a leak is the rulesets and the absent `workflow` scope, not a lifetime.
- The agent may restart its runtime; it may not re-pin it. Bumping `agent-runtime` or the server image is a pull request to this repository, and the required approving review makes that your merge.
- The image signature policy on the laptop is the machine-local `/etc/containers/policy.json`: emptying it disables verification until the backup is restored, and it is the escape hatch of last resort.
- `luks-root` keeps a passphrase key slot beside Clevis and FIDO2. That slot is the kit's way in; a lost token must cost a passphrase, not the volume.
- Internal addresses, hostnames, account tags and recipients are configuration, not secrets: they live in `tofu/terraform.tfvars`, `docs/` or the manifests. Do not seal a value a manifest already publishes in the clear.
