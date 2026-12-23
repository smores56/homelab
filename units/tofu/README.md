# tofu

Cloudflare zone and tailnet policy as code. This unit owns the edge config:
DNS records, zone CAA policy, apex mail path (`state/mail.tf`) and tailnet
policy. `unit.toml` declares `kind = "state"`, `scope = "machine"`; the native
OpenTofu layout lives in `state/` (`*.tf`, `.terraform.lock.hcl`,
`terraform.tfvars`). Python helpers and the behavior suite live beside it.

The Access applications and host/cluster tunnels are retired. SSH is
tailnet-only: no DNS record, tunnel ingress, Access application or service
token names it.

`state/tailscale.tf` defines the tailnet policy admitting the owner's devices
to `smortress:22`, Serve HTTPS ports, Syncthing and nothing else.
`tailscale_acl` replaces the whole policy file, so a change is the entire
access model; the `tests` block is an assertion the Tailscale API enforces.
The resource is gated on `tailnet` in `state/terraform.tfvars` and
authenticates with `TAILSCALE_OAUTH_CLIENT_ID` /
`TAILSCALE_OAUTH_CLIENT_SECRET` (apply's OAuth client with `policy_file`
scope). Both providers take credentials from the environment; nothing here
holds one.

1. Branch, change `units/tofu/state/` (or unit docs/tests), open a PR. The
   `check` required check includes `tofu plan`, which plans against live state
   with read-only credentials and comments the plan on the PR. Read the plan,
   not only the diff — a renamed `for_each` key is a replacement.
2. Merge. `tofu-apply.yml` plans again and applies the saved plan. To inspect
   a plan without applying, dispatch with `plan_only`; a merge always applies.
3. Outside changes (dashboard edits) appear in the next plan; there is no
   weekly drift workflow.

State lives in the `homelab-tofu-state` R2 bucket (`state/backend.tf`), never
in git. The operator authors Cloudflare and state R2 credentials under
`tofu.cloudflare` in the central vault
`units/materia/state/secrets/vault.yml` (`api_tokens.platform_zone_rw`,
`api_tokens.platform_zone_ro`,
`r2_access_keys.tofu_state_{rw,ro}.{access_key_id,secret_access_key}`) and
stages copies into Actions environments. `homelab-tooling tofu-cloudflare`
reads the write pair when environment variables are unset. Write credentials
exist only in the `cloudflare` environment; the read-only pair and read-only
Cloudflare token exist only in `cloudflare-plan`. The apply Tailscale client
uses `TAILSCALE_OAUTH_CLIENT_ID` / `TAILSCALE_OAUTH_CLIENT_SECRET` in
`cloudflare`; the pre-merge plan uses
`TAILSCALE_PLAN_OAUTH_CLIENT_*` in `cloudflare-plan` with `policy_file:read`,
`devices:core:read`, `devices:posture_attributes:read` and `services:read`
(`scopes` in `state/tailscale.tf`). A provider configures even when `tailnet`
is empty, so every tofu job stops until its pair exists.

## Ownership, layout and tests

- `state/` is the only OpenTofu source tree: provider pins and committed lock,
  backend, variables and `terraform.tfvars`.
- `src/homelab/tofu/` holds the small Python helper used by the suite to locate
  `state/` and read HCL resource blocks.
- `tests/` covers CAA and apex-mail DNS policy, provider pins and lock entries,
  read-only plan scopes, credential absence, tailnet ACL invariants, plan/apply
  workflow guards and provider allowlist checks.

```sh
uv run --locked --all-packages pytest units/tofu/tests
```

`tofu validate` needs provider plugins, so the suite runs offline
`tofu fmt -check -recursive units/tofu/state`. To validate a checkout without
touching state/backend, copy `state/` to scratch and run
`tofu init -backend=false -lockfile=readonly` then `tofu validate` with provider
access or a local plugin cache.
