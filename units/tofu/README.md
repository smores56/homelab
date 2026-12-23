# tofu

Cloudflare zone and tailnet policy, as code. This unit owns the Cloudflare
account's edge config: the edge's DNS records, the zone's CAA policy, the apex
mail path (`state/mail.tf`) and the tailnet policy. `unit.toml` declares
`kind = "state"`, `scope = "machine"`; the native OpenTofu configuration keeps
its OpenTofu layout inside `state/` (`*.tf`, `.terraform.lock.hcl`,
`terraform.tfvars`). Python helpers and the behavior suite live beside it.

The Access applications and the host and cluster tunnels are retired (SDLC
#833). `units/hosts/edge/runbook.md` explains the shape; this file only says how a
change travels. SSH is deliberately absent: it is tailnet-only (design #767),
so no record, no tunnel ingress, no Access application and no service token
names it.

`state/tailscale.tf` is the other half of the edge from design #767 on: the
tailnet policy that admits the owner's devices to `smortress:22`, to Serve's
HTTPS ports and to Syncthing, and to nothing else. `tailscale_acl` replaces the
whole policy file, so treat a change to it as the tailnet's entire access
model — and read the `tests` block as the assertion it is, because the Tailscale
API refuses to save a policy whose tests fail. The resource is gated on
`tailnet` in `state/terraform.tfvars`, and its provider authenticates with
`TAILSCALE_OAUTH_CLIENT_ID` / `TAILSCALE_OAUTH_CLIENT_SECRET`: the apply's OAuth
client, with the `policy_file` scope. Both providers take their credentials from
the environment; nothing here holds one.

1. Branch, change `units/tofu/state/` (or the unit's docs/tests), open a PR.
   `tofu plan` is a job of the `check` required check: it plans against the live
   state with read-only credentials and comments the plan on the PR. Read the
   plan, not only the diff — a renamed `for_each` key is a replacement.
2. Merge. `tofu-apply.yml` plans again and applies the saved plan, additive or
   destructive. To inspect a plan without applying it, dispatch the workflow
   with `plan_only`; a merge always applies.
3. Outside changes (dashboard edits) are visible in the next plan run; the weekly drift workflow is retired.

State lives in the `homelab-tofu-state` R2 bucket (`state/backend.tf`), never in
git. The operator authors the Cloudflare and state R2 credentials under
`tofu.cloudflare` in the central vault
`units/materia/state/secrets/vault.yml` (`api_tokens.platform_zone_rw`,
`api_tokens.platform_zone_ro`, and
`r2_access_keys.tofu_state_{rw,ro}.{access_key_id,secret_access_key}`) and
stages copies into the Actions environments; `homelab-tooling tofu-cloudflare`
reads the write pair from the vault when the environment variables are unset.
The write credentials exist only in the `cloudflare` environment; the read-only
pair and the read-only Cloudflare token exist only in `cloudflare-plan`. The
apply's Tailscale client is `TAILSCALE_OAUTH_CLIENT_ID` /
`TAILSCALE_OAUTH_CLIENT_SECRET` in `cloudflare`. The pre-merge plan holds a
client of its own, `TAILSCALE_PLAN_OAUTH_CLIENT_*` in `cloudflare-plan`, granted
`policy_file:read`, `devices:core:read`, `devices:posture_attributes:read` and
`services:read` (design #841): `scopes` in `state/tailscale.tf` is what the plan
asks for, and `tofu-plan-pr.yml` probes the client until a policy write answers
403. A provider configures even when `tailnet` is empty, so every tofu job stops
until its pair exists. `cloudflare-plan` holds only the plan pair; the weekly
drift check plans with it too.

## Ownership, layout and tests

- `state/` is the only OpenTofu source tree: provider pins and the committed
  lock (`.terraform.lock.hcl`), backend, variables and `terraform.tfvars`.
- `src/homelab/tofu/` holds the small Python helper the pytest suite uses to
  locate `state/` and read HCL resource blocks.
- `tests/` holds the behavior-first pytest suite: CAA and apex-mail DNS policy,
  provider pins and lock entries, read-only plan scopes, credential absence,
  tailnet ACL invariants, plan/apply workflow guards, the provider allowlist
  checker (`homelab-tooling check-tofu-providers`) behavior, and canonical
  formatting through `tofu fmt -check -recursive units/tofu/state`.

Run the suite from the repository root:

```sh
uv run --locked --all-packages pytest units/tofu/tests
```

Or run only this unit's mise task (`mise run //units/tofu:test`). The task
inherits the root canonical local and upstream `^glob` test sources and
declares the non-upstream workflow and tooling files its tests read.

`tofu validate` needs provider plugins, so the pytest suite runs only the
offline `tofu fmt -check -recursive units/tofu/state` check. To validate a
checkout without touching its state or backend, copy `state/` to a scratch
directory and run `tofu init -backend=false -lockfile=readonly` followed by
`tofu validate` there with provider access or a local plugin cache.
