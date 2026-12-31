# The tailnet policy (design #767, T1).
#
# sshd on smortress answers the tailnet and nothing else, so the rules that
# decide who may open port 22 are the network half of that login and belong
# beside the zone, in code. `tailscale_acl` replaces the whole policy file: this
# is the tailnet, not a patch on it, and anything no rule accepts is dropped.
#
# Everything is gated on var.tailnet. An empty value means the owner has not
# named the tailnet yet, so the resource has no instances and nothing about the
# tailnet is planned from a checkout that only manages the zone.
#
# Credentials come from the environment and are never authored here, and they
# are not one credential everywhere (design #841). An apply holds the admin-only
# client with the `policy_file` scope, which can rewrite the whole tailnet
# (TAILSCALE_OAUTH_CLIENT_ID and TAILSCALE_OAUTH_CLIENT_SECRET, from the staged
# `tailscale.yaml` locally and the `cloudflare` environment in CI). The
# pre-merge plan holds a client that reads and cannot write, because on a
# `pull_request` the workflow that runs is the PR head's; `scopes` below is
# where the plan says what it asks that client for. A provider configures even
# when `tailnet` is empty, so every tofu job in CI still needs a pair.

locals {
  # The plan's whole authority (design #841). `policy_file:read` reads,
  # validates and previews the policy, which is every Tailscale call a plan
  # makes; `devices:core:read` and `devices:posture_attributes:read` are the
  # pair the API requires beside it; `services:read` refreshes the Service
  # resources. Asking for exactly these is what keeps a plan from minting a token
  # that could save a policy, delete a device or rewrite a Service, and a client
  # granted less fails the plan at configure time.
  tailscale_plan_scopes = [
    "policy_file:read",
    "devices:core:read",
    "devices:posture_attributes:read",
    "services:read",
  ]
}

provider "tailscale" {
  # Set only for the pre-merge plan, which passes TF_VAR_tailscale_readonly
  # (#841 T1) and probes its client until a policy write answers 403; drift
  # follows on its own task. An apply leaves it false and takes the write
  # client's own scopes, because it writes the policy, the tags and the
  # Services. `null` is "ask for no narrowing", not "ask for nothing".
  scopes = var.tailscale_readonly ? local.tailscale_plan_scopes : null
}

locals {
  tailnet_policy = {
    # An access rule only ever accepts; anything no rule accepts is dropped, so
    # the default is deny without a rule saying so.
    acls = [
      {
        # The owner's devices reach sshd on the three hosts; every application
        # is reached through its own Service grant below, so no host HTTP port
        # is opened directly.
        action = "accept"
        src    = ["group:owner"]
        dst    = ["tag:smortress:22", "tag:vps:22", "tag:pi:22"]
      },
      {
        # Syncthing syncs between the owner's devices and the host. It is not
        # HTTP, so Serve cannot front it; the port is in the tailscale zone.
        action = "accept"
        src    = ["group:owner"]
        dst    = ["tag:smortress:22000"]
      },
      {
        # Ephemeral GitHub Actions cache writers (tag:ci) may reach only
        # smortress sshd for nix.sshServe (nix-ssh).
        action = "accept"
        src    = ["tag:ci"]
        dst    = ["tag:smortress:22"]
      },
      {
        # Warpgate's edge root target. The smortress tag is shared with the
        # coding sandbox, so this also makes edge TCP 22 reachable from the
        # sandbox; the edge accepts only Warpgate's single client-ed25519 key
        # and the sandbox holds no target key.
        action = "accept"
        src    = ["tag:smortress"]
        dst    = ["tag:vps:22"]
      },
      {
        # Warpgate's laptop root target. The laptop stays in group:owner, so a
        # hosts alias names its tailnet address instead of a tag; this grants
        # only TCP 22 from the smortress tag, shared with the coding sandbox.
        # The laptop accepts only Warpgate's single client-ed25519 key and the
        # sandbox holds no target key.
        action = "accept"
        src    = ["tag:smortress"]
        dst    = ["smorespro:22"]
      },
    ]

    # A Service VIP is an address the tailnet owns rather than one a device
    # holds, so it cannot be named as an `acl` destination: that form is a host's
    # port, and the VIP is no host. A grant names the service instead, and the
    # owner reaches each kept application Service; the public edge holds the
    # only other grants on the four names it proxies (svc:cache, svc:calibre,
    # svc:immich and svc:wallpapers). Warpgate's admin and broker Service grants
    # are below.
    #
    # One grant per application instead of one fronting all of them is the
    # narrower surface, not the wider one: each granted VIP is a Service that
    # terminates at exactly one application on one port, so the admitted set can
    # be read off this list.
    grants = [
      {
        src = ["group:owner"]
        dst = ["svc:cache"]
        ip  = ["443"]
      },
      {
        src = ["group:owner"]
        dst = ["svc:calibre"]
        ip  = ["443"]
      },
      {
        src = ["group:owner"]
        dst = ["svc:immich"]
        ip  = ["443"]
      },
      {
        src = ["group:owner"]
        dst = ["svc:navidrome"]
        ip  = ["443"]
      },
      {
        src = ["group:owner"]
        dst = ["svc:assistant"]
        ip  = ["443"]
      },
      {
        # The phone app's OpenCode server (runbook §7.3), owner-only: a paired
        # session runs tools as the owner, so the tailnet group is the first
        # gate and the server password is the second.
        src = ["group:owner"]
        dst = ["svc:agent"]
        ip  = ["443"]
      },
      {
        # The Beszel dashboard, owner-only: the hub binds 127.0.0.1:8090 and
        # Serve terminates TLS for the Service name.
        src = ["group:owner"]
        dst = ["svc:dashboard"]
        ip  = ["443"]
      },
      {
        # Public wallpapers: the wallpaper static container binds loopback
        # 127.0.0.1:8485 and Serve terminates TLS for the Service name.
        src = ["group:owner"]
        dst = ["svc:wallpapers"]
        ip  = ["443"]
      },
      {
        # The owner root-access UI (runbook root-access section): the web
        # service binds loopback 127.0.0.1:8091 and Serve terminates TLS for
        # the Service name. Owner-only, with no Funnel or public route.
        src = ["group:owner"]
        dst = ["svc:root-access"]
        ip  = ["443"]
      },
      {
        # Warpgate's admin UI (runbook §5.31), owner-only.
        src = ["group:owner"]
        dst = ["svc:access"]
        ip  = ["443"]
      },
      {
        # The coding sandbox's static Warpgate SSH broker path. This grant
        # opens only the broker's 2222 port, never the admin 443 port.
        src = ["tag:smortress"]
        dst = ["svc:access"]
        ip  = ["2222"]
      },
      {
        # The public edge (design #725) gets a grant apiece, on the same 443 the
        # owner reads: the VPS resolves the names the applications own and
        # proxies to them, and each Service terminates at one application, so the
        # rule is narrower than any host port could be. This is the edge's only
        # path into the host -- a Service destination cannot be an `acl`
        # destination, so no host-port rule names it -- and never 443 on the
        # host's own name, which also carries the agent gateway APIs.
        src = ["tag:vps"]
        dst = ["svc:cache"]
        ip  = ["443"]
      },
      {
        src = ["tag:vps"]
        dst = ["svc:calibre"]
        ip  = ["443"]
      },
      {
        src = ["tag:vps"]
        dst = ["svc:immich"]
        ip  = ["443"]
      },
      {
        src = ["tag:vps"]
        dst = ["svc:wallpapers"]
        ip  = ["443"]
      },
    ]

    # The laptop stays in group:owner (tagging it would remove its owner
    # membership and the grants the owner uses from it), so the one Warpgate
    # grant to the laptop names it through this hosts alias; update the alias
    # when a laptop reinstall or tailnet address change moves it.
    hosts = {
      smorespro = "100.104.206.4"
    }

    # The advertisement is the host's own, so it approves itself: without an
    # auto-approver every re-advertise waits for the owner to approve it by hand
    # and the VIP stays dark until someone notices.
    autoApprovers = {
      services = {
        "svc:cache"       = ["tag:smortress"]
        "svc:calibre"     = ["tag:smortress"]
        "svc:immich"      = ["tag:smortress"]
        "svc:navidrome"   = ["tag:smortress"]
        "svc:assistant"   = ["tag:smortress"]
        "svc:agent"       = ["tag:smortress"]
        "svc:dashboard"   = ["tag:smortress"]
        "svc:wallpapers"  = ["tag:smortress"]
        "svc:root-access" = ["tag:smortress"]
        "svc:access"      = ["tag:smortress"]
      }
    }

    # One group, one member: the login Tailscale shows for the owner. It is not
    # the Access email: Tailscale accepts a member it does not know and admits
    # nobody, so this value has to be the tailnet's own `user@provider`.
    groups = {
      "group:owner" = [var.tailscale_login]
    }

    # tagOwners exists for the deny test below: a node carrying tag:untrusted is
    # not a member of the owner group, so it reaches nothing on smortress, and
    # the policy refuses to save if a rule ever makes it reachable.
    tagOwners = {
      "tag:untrusted" = ["group:owner"]
      # The public edge. An OAuth client can only mint a key carrying a tag its
      # owner may apply, so the VPS joins with its own key and the owner group
      # owns the tag; nothing else in the tailnet may carry it.
      "tag:vps" = ["group:owner"]
      # The Tang Pi. Its auth key is minted for tag:pi and nothing else carries
      # the tag; the ACL gives the owner 22 on it and no other port.
      "tag:pi" = ["group:owner"]
      # The host's own tag. The ACL cannot name a device by hostname (the
      # validator wants an address), and a hosts alias pins the tailnet IP, so
      # the destination is a tag: it survives a reinstall that hands the node a
      # new address. The coding sandbox shares this tag; it is a host/sandbox
      # identity, not a network boundary against future target grants: it
      # reaches the Warpgate broker/edge/laptop ports, where only Warpgate's
      # key authenticates.
      "tag:smortress" = ["group:owner"]
      # Ephemeral GitHub Actions nodes (Tailscale OIDC workload identity);
      # the ACL lets tag:ci reach only tag:smortress:22.
      "tag:ci" = ["group:owner"]
    }

    # The Tailscale API evaluates these every time the policy is saved, so a rule
    # that widens access fails the plan and never reaches the tailnet. Both sides
    # list every admitted destination: a test naming only a subset would save
    # cleanly beside a new rule that opened another port or Service.
    tests = [
      {
        src    = var.tailscale_login
        accept = ["tag:smortress:22", "tag:smortress:22000", "tag:vps:22", "tag:pi:22", "svc:cache:443", "svc:calibre:443", "svc:immich:443", "svc:navidrome:443", "svc:assistant:443", "svc:agent:443", "svc:dashboard:443", "svc:wallpapers:443", "svc:root-access:443", "svc:access:443"]
      },
      {
        src  = "tag:untrusted"
        deny = ["tag:smortress:22", "tag:smortress:22000", "tag:vps:22", "tag:pi:22", "smorespro:22", "svc:cache:443", "svc:calibre:443", "svc:immich:443", "svc:navidrome:443", "svc:assistant:443", "svc:agent:443", "svc:dashboard:443", "svc:wallpapers:443", "svc:root-access:443", "svc:access:443", "svc:access:2222"]
      },
      {
        # The edge reaches no host port at all. Its destinations are Service
        # names from the grants above, so this deny of every other host port
        # and edge login is the whole guard on the host: a rule that gave the
        # tag a port would fail here.
        src  = "tag:vps"
        deny = ["tag:smortress:22", "tag:smortress:22000", "tag:pi:22", "smorespro:22", "svc:navidrome:443", "svc:assistant:443", "svc:agent:443", "svc:dashboard:443", "svc:root-access:443", "svc:access:443", "svc:access:2222"]
      },
      {
        # The edge's admitted set, one Service per grant; a grant added above
        # without a line here fails the policy save.
        src    = "tag:vps"
        accept = ["svc:cache:443", "svc:calibre:443", "svc:immich:443", "svc:wallpapers:443"]
      },
      {
        # The host's own tag is shared by the coding sandbox and admits only the
        # Warpgate broker port and target logins; no other host port or Service
        # is admitted.
        src    = "tag:smortress"
        accept = ["svc:access:2222", "tag:vps:22", "smorespro:22"]
      },
      {
        src  = "tag:smortress"
        deny = ["tag:smortress:22", "tag:smortress:22000", "tag:pi:22", "svc:cache:443", "svc:calibre:443", "svc:immich:443", "svc:navidrome:443", "svc:assistant:443", "svc:agent:443", "svc:dashboard:443", "svc:wallpapers:443", "svc:root-access:443", "svc:access:443"]
      },
      {
        src    = "tag:ci"
        accept = ["tag:smortress:22"]
      },
      {
        src  = "tag:ci"
        deny = ["tag:smortress:22000", "tag:vps:22", "tag:pi:22", "smorespro:22", "svc:cache:443", "svc:calibre:443", "svc:immich:443", "svc:navidrome:443", "svc:assistant:443", "svc:agent:443", "svc:dashboard:443", "svc:wallpapers:443", "svc:root-access:443", "svc:access:443", "svc:access:2222"]
      },
    ]
  }
}

# The host itself, tagged declaratively: a tag is the only stable name the
# policy validator accepts (a bare hostname is "invalid address", and a hosts
# alias pins the tailnet IP a reinstall would change). The data source resolves
# the device by its short hostname.
data "tailscale_device" "smortress" {
  count    = var.tailnet == "" ? 0 : 1
  hostname = "smortress"
}

resource "tailscale_device_tags" "smortress" {
  count     = var.tailnet == "" ? 0 : 1
  device_id = data.tailscale_device.smortress[0].node_id
  tags      = ["tag:smortress"]
}

# gated: a checkout with no tailnet named plans nothing here
resource "tailscale_acl" "this" {
  count = var.tailnet == "" ? 0 : 1

  # The tag and the Services must exist before a rule names them, or the policy
  # names a tag no device carries and a service the tailnet does not have, and
  # the validator refuses it: the route would close in the same apply that opens
  # it.
  depends_on = [tailscale_device_tags.smortress, tailscale_service.cache, tailscale_service.calibre, tailscale_service.immich, tailscale_service.navidrome, tailscale_service.assistant, tailscale_service.agent, tailscale_service.dashboard, tailscale_service.wallpapers, tailscale_service.root_access, tailscale_service.access]

  # This resource is the whole policy, not a patch: the provider refuses to
  # replace a policy it did not write unless that is said out loud, and the
  # design's admitted set is the point of the apply. Rules dropped here are
  # dropped from the tailnet.
  overwrite_existing_content = true

  acl = jsonencode(local.tailnet_policy)
}

# Harmonia's Nix cache: the server's loopback 127.0.0.1:5000 and Serve
# terminates TLS for the Service name, so `https://cache.<tailnet>.ts.net/` is
# the cache URL. The public edge proxies cache.sammohr.dev to this Service, so
# both the owner and tag:vps hold a grant on it.
resource "tailscale_service" "cache" {
  count = var.tailnet == "" ? 0 : 1

  name  = "svc:cache"
  ports = ["tcp:443"]
}

# Calibre's catalogue: the guest binds 10.0.0.7:8083 and Serve terminates TLS
# for the Service name, so `https://calibre.<tailnet>.ts.net/` is the catalogue
# URL. The public edge proxies calibre.sammohr.dev to this Service, so both the
# owner and tag:vps hold a grant on it.
resource "tailscale_service" "calibre" {
  count = var.tailnet == "" ? 0 : 1

  name  = "svc:calibre"
  ports = ["tcp:443"]
}

# The rest of the core apps off the per-port scheme, the same shape and the same
# reason as the cache and catalogue Services. Owner-only, like the cache's.
resource "tailscale_service" "immich" {
  count = var.tailnet == "" ? 0 : 1

  name  = "svc:immich"
  ports = ["tcp:443"]
}

resource "tailscale_service" "navidrome" {
  count = var.tailnet == "" ? 0 : 1

  name  = "svc:navidrome"
  ports = ["tcp:443"]
}

# The personal assistant's OpenCode server on 127.0.0.1:49376. The
# `sammohr.dev` alias Caddy used to answer for it is gone with that terminator;
# this Service is the name it owns.
resource "tailscale_service" "assistant" {
  count = var.tailnet == "" ? 0 : 1

  name  = "svc:assistant"
  ports = ["tcp:443"]
}

# The phone app's OpenCode server (runbook §7.3): the host user service binds
# 127.0.0.1:49374 and Serve terminates TLS for the Service name, so
# `https://agent.<tailnet>.ts.net/` is the URL the app stores. Owner-only and
# never probed: a paired session runs tools as the owner, and the server
# password is the second gate behind the tailnet grant.
resource "tailscale_service" "agent" {
  count = var.tailnet == "" ? 0 : 1

  name  = "svc:agent"
  ports = ["tcp:443"]
}

# The Beszel dashboard: the hub binds 127.0.0.1:8090 and Serve terminates TLS
# for the Service name, so `https://dashboard.<tailnet>.ts.net/` is the
# dashboard's URL. Owner-only and never probed: it carries host metrics and
# container details.
resource "tailscale_service" "dashboard" {
  count = var.tailnet == "" ? 0 : 1

  name  = "svc:dashboard"
  ports = ["tcp:443"]
}

# The wallpaper library: the wallpapers component's static Caddy container binds
# loopback 127.0.0.1:8485 and Serve terminates TLS for the Service name. The
# public edge proxies wallpapers.sammohr.dev to this Service, so both the owner
# and tag:vps hold a grant on it.
resource "tailscale_service" "wallpapers" {
  count = var.tailnet == "" ? 0 : 1

  name  = "svc:wallpapers"
  ports = ["tcp:443"]
}

# The owner root-access UI: the smortress web service binds loopback
# 127.0.0.1:8091 and Serve terminates TLS for the Service name, so
# `https://root-access.<tailnet>.ts.net/` is the owner UI URL. Owner-only,
# no Funnel and no public Caddy route or host port.
resource "tailscale_service" "root_access" {
  count = var.tailnet == "" ? 0 : 1

  name  = "svc:root-access"
  ports = ["tcp:443"]
}

# Warpgate's access Service. Loopback 127.0.0.1:18020 serves the owner-only
# admin UI on 443, and loopback 127.0.0.1:18021 serves the coding sandbox's
# static SSH broker path on 2222. Serve terminates TLS for the Service name;
# the owner grant is the only 443 authority and the tag:smortress grant is the
# only 2222 authority. Neither is Funnel nor a host/public port; the broker's
# password+TOTP admin policy is the second gate behind the tailnet grant.
resource "tailscale_service" "access" {
  count = var.tailnet == "" ? 0 : 1

  name  = "svc:access"
  ports = ["tcp:443", "tcp:2222"]
}
