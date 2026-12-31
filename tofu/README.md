# tofu

Cloudflare zone and tailnet policy as code. This unit owns the edge config:
DNS records, zone CAA policy, apex mail path (`tofu/state/mail.tf`) and tailnet
policy. The native OpenTofu layout lives in `tofu/state/` (`*.tf`,
`.terraform.lock.hcl`, `terraform.tfvars`). The Python helper lives in
`packages/control/src/homelab/control/inventory/tofu_state.py` and the behavior
suite in `packages/control/tests/tofu/`.

The Access applications and host/cluster tunnels are retired. SSH is
tailnet-only: no DNS record, tunnel ingress, Access application or service
token names it.

`tofu/state/tailscale.tf` defines the tailnet policy admitting the owner's devices
to `smortress:22`, Serve HTTPS ports, Syncthing, the edge Service grants, and
ephemeral `tag:ci` GitHub Actions cache writers to `smortress:22` only.
`tailscale_acl` replaces the whole policy file, so a change is the entire
access model; the `tests` block is an assertion the Tailscale API enforces.
The resource is gated on `tailnet` in `tofu/state/terraform.tfvars` and
authenticates with `TAILSCALE_OAUTH_CLIENT_ID` /
`TAILSCALE_OAUTH_CLIENT_SECRET` (apply's OAuth client with `policy_file`
scope). Both providers take credentials from the environment; nothing here
holds one.

1. Branch, change `tofu/state/` (or source docs/tests), open a PR. The
   `check` required check includes `tofu plan`, which plans against live state
   with read-only credentials and comments the plan on the PR. Read the plan,
   not only the diff — a renamed `for_each` key is a replacement.
2. Merge. `tofu-apply.yml` plans again and applies the saved plan. To inspect
   a plan without applying, dispatch with `plan_only`; a merge always applies.
3. Outside changes (dashboard edits) appear in the next plan; there is no
   weekly drift workflow.

State lives in the `homelab-tofu-state` R2 bucket (`tofu/state/backend.tf`), never
in git. The operator authors Cloudflare and state R2 credentials under
`tofu.cloudflare` in the central vault
`secrets/vault.yml` (`api_tokens.platform_zone_rw`,
`api_tokens.platform_zone_ro`,
`r2_access_keys.tofu_state_{rw,ro}.{access_key_id,secret_access_key}`) and
stages copies into Actions environments. `homelab-control tofu-cloudflare`
reads the write pair when environment variables are unset. Write credentials
exist only in the `cloudflare` environment; the read-only pair and read-only
Cloudflare token exist only in `cloudflare-plan`. The apply Tailscale client
uses `TAILSCALE_OAUTH_CLIENT_ID` / `TAILSCALE_OAUTH_CLIENT_SECRET` in
`cloudflare`; the pre-merge plan uses
`TAILSCALE_PLAN_OAUTH_CLIENT_*` in `cloudflare-plan` with `policy_file:read`,
`devices:core:read`, `devices:posture_attributes:read` and `services:read`
(`scopes` in `tofu/state/tailscale.tf`). A provider configures even when `tailnet`
is empty, so every tofu job stops until its pair exists.

## Ownership, layout and tests

- `tofu/state/` is the only OpenTofu source tree: provider pins and committed lock,
  backend, variables and `terraform.tfvars`.
- `packages/control/src/homelab/control/inventory/tofu_state.py` holds the small Python helper used by the suite to locate
  `tofu/state/` and read HCL resource blocks.
- `tests/` covers CAA and apex-mail DNS policy, provider pins and lock entries,
  read-only plan scopes, credential absence, tailnet ACL invariants, plan/apply
  workflow guards and provider allowlist checks.

```sh
uv run --locked --all-packages pytest packages/control/tests/tofu
```

`tofu validate` needs provider plugins, so the suite runs offline
`tofu fmt -check -recursive tofu/state`. To validate a checkout without
touching state/backend, copy `tofu/state/` to scratch and run
`tofu init -backend=false -lockfile=readonly` then `tofu validate` with provider
access or a local plugin cache.
