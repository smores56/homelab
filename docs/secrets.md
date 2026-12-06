# Secrets: one table for every credential and who can read it

Every credential this repository or one of its hosts holds, one row each. One
file is the authoritative set for the host rows: `secrets/index.json` maps an
output to its bundle, key, owner, mode and consumer, and
`hosts/server/rootfs/usr/share/homelab/secrets.manifest` is rendered from it
(`scripts/secrets-check.py --shadow` is the comparison).

`scripts/secrets-operator.sh edit <output>` runs as the operator, never as root — root
holds the machine key. `scripts/secrets-operator.sh stage <output>` re-installs the bundle
at `/var/lib/homelab/secrets`, restarts `sops-decrypt.service` and names the
consumers to restart. `scripts/secrets-operator.sh rotate <output>` only re-wraps a bundle
with a new SOPS data key: it changes no credential. "edit + stage" below means
those two steps, with a new value from the provider first.

## The host's ciphertext

Each `secrets/*.json` row is ciphertext for five recipients — the machine age
identity (the unattended reader, staged root-only at
`/var/lib/homelab/age/keys.txt` from the kit), the admin identity and the three
YubiKeys. All five decrypt every row below; a decrypted value lands
`root:root 0400` under `/run/homelab/secrets`.

The table is rendered from `secrets/index.json` by `scripts/secrets-index.py
table`: edit the index, never the table, and `tests/secrets/policy.bats` fails
while the two disagree.

<!-- BEGIN GENERATED: secrets table (scripts/secrets-index.py table) -->
| Secret | Where it lives | Installed as | Read by |
| --- | --- | --- | --- |
| `canary.yaml` | `secrets/boot.json` key `canary`, document | `root:root` `0400` | `hosts/server/units/quadlet/pattern.container` |
| `restic-password.yaml` | `secrets/boot.json` key `restic.password`, value | `root:root` `0400` | `hosts/server/scripts/restic-plane-common.sh` |
| `r2-credentials.yaml` | `secrets/boot.json` key `r2`, document | `root:root` `0400` | `hosts/server/scripts/restic-plane-common.sh` |
| `tailscale.yaml` | `secrets/boot.json` key `tailscale`, document | `root:root` `0400` | `lib/systemd/units/tailscale-up.service.in` |
| `smores-password-hash.yaml` | `secrets/boot.json` key `smores.password_hash`, value | `root:root` `0400` | `scripts/render-ignition.sh` |
| `notifications.yaml` | `secrets/boot.json` key `notifications`, document | `root:root` `0400` | `scripts/lib/notify.sh` |
| `immich-db-password.yaml` | `secrets/apps.json` key `immich.db_password`, value | `root:root` `0400` | `hosts/server/scripts/quadlet-secrets.sh` |
| `opdshelf-admin-password.yaml` | `secrets/apps.json` key `opdshelf.admin_password`, value | `root:root` `0400` | `hosts/server/scripts/quadlet-secrets.sh` |
| `agent-immich-api-key.yaml` | `secrets/apps.json` key `agent.immich_api_key`, value | `root:root` `0400` | `hosts/server/scripts/quadlet-secrets.sh` |
| `agent-thundermail-app-password.yaml` | `secrets/apps.json` key `agent.thundermail_app_password`, value | `root:root` `0400` | `hosts/server/scripts/quadlet-secrets.sh` |
| `agent-hosted-key.yaml` | `secrets/agents.json` key `agent.hosted_key`, value | `root:root` `0400` | `hosts/server/scripts/quadlet-secrets.sh` |
| `agent-github-token.yaml` | `secrets/agents.json` key `agent.github_token`, value | `root:root` `0400` | `hosts/server/units/systemd/repo-archive.service` |
| `agent-machine-github-token.yaml` | `secrets/agents.json` key `agent.machine_github_token`, value | `root:root` `0400` | `hosts/server/scripts/quadlet-secrets.sh` |
| `sdlc-github-token.yaml` | `secrets/agents.json` key `agent.sdlc_github_token`, value | `root:root` `0400` | `hosts/server/scripts/quadlet-secrets.sh` |
| `agent-ui-personal-password.yaml` | `secrets/agents.json` key `ui.personal_password`, value | `root:root` `0400` | `hosts/server/scripts/agent-config-seed.sh` |
| `agent-ui-general-password.yaml` | `secrets/agents.json` key `ui.general_password`, value | `root:root` `0400` | `hosts/server/scripts/agent-config-seed.sh` |
| `simplefin-access-url.yaml` | `secrets/agents.json` key `simplefin.access_url`, value | `root:root` `0400` | `hosts/server/scripts/quadlet-secrets.sh` |
| `tinyfish-api-key.yaml` | `secrets/agents.json` key `tinyfish.api_key`, value | `root:root` `0400` | `hosts/server/scripts/quadlet-secrets.sh` |
<!-- END GENERATED: secrets table -->

### Rotating what `edit + stage` does not cover

Every row the list below does not name rotates with `edit + stage`.

- `restic-password.yaml`: the kit's restic-password item changes with it.
- `r2-credentials.yaml`: never hand-edited. `scripts/cloudflare-derive.sh` writes
  it from `restic-backup-rw-*`, then stage.
- `tailscale.yaml`: mint a single-use pre-authorized key in the Tailscale
  console, then edit + stage. The document keeps the key under `authkey:`
  because `lib/systemd/units/tailscale-up.service.in` greps that
  field.
- `smores-password-hash.yaml`: sha512crypt, since `chpasswd -e` takes the bare
  hash; read at install by `scripts/render-ignition.sh` and at every boot by
  `hosts/server/units/systemd/user-password.service`. Rotate per
  `hosts/server/runbook.md`, "3.3 Rotate the smores account password": the
  password itself is a kit item and is not in git.
- `notifications.yaml`: one `check: url` line per pinger. Edit + stage, then
  stage the edge's copy by hand (`hosts/edge/runbook.md`).
- `immich-db-password.yaml`, `opdshelf-admin-password.yaml`: after the stage, set
  the same password on the application's own user.
- `agent-local-api-key.yaml`, `agent-general-api-key.yaml`,
  `agent-hosted-key.yaml`, `agent-ui-personal-password.yaml`,
  `agent-ui-general-password.yaml`: `hosts/server/runbook.md`, "3.5 Rotate the
  agent's credentials" — the writers restart before the containers that read
  them. `agent-hosted-key.yaml` reaches `agent-proxy.service` alone through
  `AGENT_PROXY_KEY_FILE`, never a gateway.
- `agent-machine-github-token.yaml`: the `smores56-agent` machine user's
  classic `repo` PAT. Revoke it as the machine user, issue a replacement with
  `repo` only, then edit + stage; the general agent's `gh` wrapper and git
  credential helper read the staged file. The same value is the `agent-probe`
  Actions environment secret `AGENT_MACHINE_GITHUB_TOKEN`, which the scheduled
  read-only tenant probe reads (`hosts/server/runbook.md`, "The machine user
  and its scoped token"); rotate it there too with
  `gh secret set AGENT_MACHINE_GITHUB_TOKEN --env agent-probe`. It is not the
  owner's token and it cannot touch `.github/workflows/**`.
- `agent-github-token.yaml`: revoke the PAT at GitHub, then edit + stage. The
  token must belong to `smores56` itself: the capture reads `/user/repos` for
  private repositories and the tool falls back to the public half of
  `/users/<owner>/repos` when the login differs, which the wrapper refuses. It is
  `repo-archive.service`'s alone: the unit copies it out of the
  read-only credential directory into a runtime directory it owns, gives that
  copy the uid the capture's container runs as at creation, and the container
  mounts that one file read-only; the capture hands it to `git` through
  `GIT_ASKPASS`. Neither a clone URL, the container's argv nor an archive
  `.git/config` ever holds it.
- `sdlc-github-token.yaml`: revoke and issue a replacement as `smores56`, then
  edit + stage. A fine-grained PAT belongs to the account that owns the
  repository, so this one is `smores56`'s and cannot be handed to the machine
  user. Scope it to `smores56/sdlc` alone with Metadata read, Issues read/write,
  and Contents read/write (the file registry needs the last one); the general
  agent's `sdlc` wrapper selects it and passes it to the CLI's child `gh`. It is
  not a general-purpose owner token.
- `simplefin-access-url.yaml`: re-issue the access URL at SimpleFIN.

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
| `agent-machine-github-token` (the same PAT) | `secrets/agents.json` key `agent.machine_github_token`, and the `agent-probe` Actions environment secret `AGENT_MACHINE_GITHUB_TOKEN` | the operator; the server's agent secret; the scheduled read-only tenant probe, and only a schedule or a manual dispatch | re-issue as the machine user, sops edit + stage, `gh secret set --env agent-probe` |
| `restic-backup-ro-*` | `secrets/cloudflare.json`; sealed into the edge's public blob at `hosts/edge/rootfs/usr/share/homelab/recovery.secret`, which is ciphertext until the family password decrypts it | the reader at `recovery.sammohr.dev`; the kit carries the same read-only token | re-issue, sops edit, regenerate the blob (`docs/recovery.md`), rebuild and deploy |

## Identities and keys

| Secret | Where it lives | Who can read it | How it rotates |
| --- | --- | --- | --- |
| Admin age identity | a passphrase-wrapped copy per machine, and a kit item; first recipient in `.sops.yaml` | the operator, for every `secrets/*` file | `scripts/secrets-operator.sh rekey --rotate` after the recipient list changes |
| Machine age identity | `/var/lib/homelab/age/keys.txt`, root-only, staged from the kit | root on the host; the unattended reader of `sops-decrypt.service` | same |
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
| `ghcr.io/smores56/homelab-platform/laptop` is pullable | the package settings | the owner | the first push creates the package **private**: make it public, or `sudo podman login ghcr.io -u smores56` with a token that has `read:packages` (bootc pulls as root) |

## Rules an operator cannot infer

- The manifest and the bundle set land together: an output the manifest does not name is never extracted, and a bundle `secrets/index.json` does not name fails the decrypt's set comparison, takes every consumer down and rolls the deployment back.
- `/etc/homelab/secrets.manifest` is a copy — do not hand-edit it. Adding a secret is one commit: an index entry, its key in a bundle, and the consumer that reads it.
- The ciphertext the image carries under `/etc/homelab/secrets` is a seed only: the decrypt's `ExecStartPre` never overwrites a bundle the host already has, so a new bundle arrives by itself and a rotation stays a host write.
- `boot.json["r2"]` is generated. A hand edit survives until the next `scripts/cloudflare-derive.sh` run.
- Nothing about the agent's GitHub write path is a GitHub App, and no `github-*` logical host may come back: the mounted token files and the wrapper scripts are the only path.
- The general agent's `gh` is the machine user and its `sdlc` is `smores56`. The wrappers choose the token, not the model, and both token files are readable by the agent: the machine user's rulesets and the sdlc token's one-repository scope are what bound a leak.
- The sdlc token is fine-grained to `smores56/sdlc` with Issues and Contents read/write, because the registry is moving to file-based state. It is not a general-purpose `smores56` token; do not widen it.
- The machine user's PAT is classic and non-expiring: what bounds a leak is the rulesets and the absent `workflow` scope, not a lifetime.
- The agent may restart its runtime; it may not re-pin it. Bumping `agent-runtime` or the server image is a pull request to this repository, and the required approving review makes that your merge.
- The image signature policy on the laptop is the machine-local `/etc/containers/policy.json`: emptying it disables verification until the backup is restored, and it is the escape hatch of last resort.
- `luks-root` keeps a passphrase key slot beside Clevis and FIDO2. That slot is the kit's way in; a lost token must cost a passphrase, not the volume.
- Internal addresses, hostnames, account tags and recipients are configuration, not secrets: they live in `tofu/terraform.tfvars`, `docs/` or the manifests. Do not seal a value a manifest already publishes in the clear.
