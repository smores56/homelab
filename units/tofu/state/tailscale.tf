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
        # The owner's laptops reach sshd. This is the rule the feature exists
        # for, and it is the only one that opens port 22 anywhere in the tailnet.
        action = "accept"
        src    = ["group:owner"]
        dst    = ["tag:smortress:22"]
      },
      {
        # Serve publishes the applications as HTTPS on the host itself, one
        # root path per port (units/hosts/server/state/scripts/tailscale-serve.sh): 443 Immich, 8443
        # OPDShelf and 8448 Navidrome. 8444 and 8445 are the personal and general
        # agent UIs, separate authority domains behind separate passwords, so the
        # edge and CI stay off them (the deny tests below). The Syncthing GUI is
        # not here: since #897 T2 it is reachable only as `svc:sync`, so no host
        # port on 10000 exists to grant.
        action = "accept"
        src    = ["group:owner"]
        dst    = ["tag:smortress:443", "tag:smortress:8443", "tag:smortress:8444", "tag:smortress:8445", "tag:smortress:8448"]
      },
      {
        # The owner reaches the edge's sshd and nothing else on it. The edge is
        # a public box, so its login is tailnet-only: the panel firewall refuses
        # 22 from the internet and this is the only rule that opens it.
        action = "accept"
        src    = ["group:owner"]
        dst    = ["tag:vps:22"]
      },
      {
        # Warpgate's edge root target (runbook §5.35). The smortress tag is
        # shared with the coding sandbox, so this also makes edge TCP 22
        # reachable from the sandbox; the edge accepts only Warpgate's single
        # client-ed25519 key and the sandbox holds no target key. No other edge
        # port is granted, and the public firewall still carries no ssh service.
        action = "accept"
        src    = ["tag:smortress"]
        dst    = ["tag:vps:22"]
      },
      {
        # Warpgate's laptop root target (runbook §5.36). The laptop stays in
        # group:owner, so a hosts alias names its tailnet address instead of a
        # tag; this grants only TCP 22 from the smortress tag, which is shared
        # with the coding sandbox. The laptop accepts only Warpgate's single
        # client-ed25519 key and the sandbox holds no target key. No other
        # laptop port is granted.
        action = "accept"
        src    = ["tag:smortress"]
        dst    = ["smorespro:22"]
      },
      {
        # Tang's management path (units/hosts/tang/runbook.md §9): the owner reaches
        # the Pi's sshd and nothing else. Tang itself stays on the LAN, because
        # smortress's initrd cannot reach the tailnet and the tailscale zone
        # carries no 7654.
        action = "accept"
        src    = ["group:owner"]
        dst    = ["tag:pi:22"]
      },
      {
        # Syncthing syncs between the laptops and the host. It is not HTTP, so
        # Serve cannot front it; the port is in the tailscale firewalld zone.
        action = "accept"
        src    = ["group:owner"]
        dst    = ["tag:smortress:22000"]
      },
    ]

    # A Service VIP is an address the tailnet owns rather than one a device
    # holds, so it cannot be named as an `acl` destination: that form is a host's
    # port, and the VIP is no host. A grant names the service instead, and the
    # owner reaches the eight application Services (design #834, plus the
    # reader's own path back below). The CI names probe (#848) holds a second
    # grant on each of the six it reads, which is worth nothing unless the
    # prober is not the owner; the public edge (#725, #953) holds the only grant
    # on the three it proxies (svc:immich, svc:opds and svc:cache).
    #
    # One grant per application instead of one fronting all of them is the
    # narrower surface, not the wider one: each granted VIP is a Service that
    # terminates at exactly one application on one port, so the admitted set can
    # be read off this list. The Service that fronted the `sammohr.dev` aliases
    # carried everything behind one Caddy, and any route that proxy grew was
    # reachable from CI with no policy change at all; another application now
    # needs another grant and a line in the tests below.
    grants = [
      {
        # OPDShelf's Service, the first application off the per-port scheme. The
        # port is the same 443 and the destination is a different service, so this
        # grant widens nothing the UI's grants already admitted: a Service VIP is
        # its own address, and the owner is the only client.
        src = ["group:owner"]
        dst = ["svc:opds"]
        ip  = ["443"]
      },
      {
        # The rest of the core apps off the per-port scheme, one owner grant each
        # for the same reason as the catalogue's.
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
        # The Syncthing GUI's, owner-only for the same reason.
        src = ["group:owner"]
        dst = ["svc:sync"]
        ip  = ["443"]
      },
      {
        # The zellij web terminal's, owner-only for the same reason: the tailnet
        # is the first gate and the login token the second (#954).
        src = ["group:owner"]
        dst = ["svc:terminal"]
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
        # The agent MCP broker's Service (design:agent-mcp-tools): smorespro's
        # coding agent has no upstream credential and reaches the broker only
        # through this owner-only Service. Smortress uses the direct guarded
        # internal listener.
        src = ["group:owner"]
        dst = ["svc:agent-tools"]
        ip  = ["443"]
      },
      {
        # The Beszel dashboard, owner-only like the rest: the hub binds
        # 127.0.0.1:8090 and Serve terminates TLS for the Service name.
        src = ["group:owner"]
        dst = ["svc:dashboard"]
        ip  = ["443"]
      },
      {
        # Warpgate's admin UI (runbook §5.31), owner-only: the broker binds
        # loopback 127.0.0.1:18020 and Serve terminates TLS for the Service
        # name, so the certificate and the tailnet group gate the UI. Never
        # Funnel, never a public or host port, and never granted to another tag.
        src = ["group:owner"]
        dst = ["svc:access"]
        ip  = ["443"]
      },
      {
        # The coding sandbox's static Warpgate SSH broker path (runbook §5.32).
        # tag:smortress is the shared host/sandbox identity, not a network
        # boundary against future target grants: the sandbox also shares TCP
        # reach to any target granted from tag:smortress, but targets accept
        # only Warpgate's client key and the agent holds no target key. This
        # grant opens only the broker's 2222 port, never the admin 443 port.
        src = ["tag:smortress"]
        dst = ["svc:access"]
        ip  = ["2222"]
      },
      {
        # The names probe, from `.github/workflows/verify-fleet.yml`: a node
        # carrying tag:probe for the length of one run resolves the five names,
        # verifies each certificate and reads each application's status class. It
        # is the one non-owner client, so it is also the only way the names are
        # proven to work for anyone but the owner. One grant per Service, because
        # the probe reads six VIPs and a grant is one source/destination pair; the
        # deny test for tag:probe is what keeps it a probe.
        src = ["tag:probe"]
        dst = ["svc:immich"]
        ip  = ["443"]
      },
      {
        src = ["tag:probe"]
        dst = ["svc:navidrome"]
        ip  = ["443"]
      },
      {
        src = ["tag:probe"]
        dst = ["svc:assistant"]
        ip  = ["443"]
      },
      {
        src = ["tag:probe"]
        dst = ["svc:sync"]
        ip  = ["443"]
      },
      {
        src = ["tag:probe"]
        dst = ["svc:opds"]
        ip  = ["443"]
      },
      {
        # The public edge (design #725) gets a grant apiece, on the same 443 the
        # owner reads: the VPS resolves the three names the applications own and
        # proxies to them, and each Service terminates at one application, so the
        # rule is narrower than any host port could be. This is the edge's only path
        # into the host -- a Service destination cannot be an `acl` destination, so
        # no host-port rule names it -- and never 443 on the host's own name, which
        # also carries the agent gateway APIs and the wallpaper tree, where a
        # port-scoped rule cannot express a path.
        src = ["tag:vps"]
        dst = ["svc:immich"]
        ip  = ["443"]
      },
      {
        src = ["tag:vps"]
        dst = ["svc:opds"]
        ip  = ["443"]
      },
      {
        # The mise remote build cache: mbx-cache enforces GitHub OIDC bearer auth
        # and the protected-branch write rule server-side, so the edge's grant is
        # only the transport path to the Service, never a write bypass.
        src = ["tag:vps"]
        dst = ["svc:cache"]
        ip  = ["443"]
      },
    ]

    # The laptop stays in group:owner (tagging it would remove its owner
    # membership and the grants the owner uses from it), so the one Warpgate
    # grant to the laptop names it through this hosts alias. Update the alias
    # immediately when a laptop reinstall or tailnet address change moves it,
    # and audit stale aliases: a stale old-IP alias keeps granting tag:smortress
    # port 22 to whatever later reuses that address (still key-only; accepted
    # residual, runbook §5.36).
    hosts = {
      smorespro = "100.66.148.78"
    }

    # The advertisement is the host's own, so it approves itself: without an
    # auto-approver every re-advertise waits for the owner to approve it by hand
    # and the VIP stays dark until someone notices.
    autoApprovers = {
      services = {
        "svc:opds"        = ["tag:smortress"]
        "svc:immich"      = ["tag:smortress"]
        "svc:navidrome"   = ["tag:smortress"]
        "svc:assistant"   = ["tag:smortress"]
        "svc:sync"        = ["tag:smortress"]
        "svc:agent"       = ["tag:smortress"]
        "svc:terminal"    = ["tag:smortress"]
        "svc:dashboard"   = ["tag:smortress"]
        "svc:cache"       = ["tag:smortress"]
        "svc:agent-tools" = ["tag:smortress"]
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
      # The CI names probe (#848). An OAuth client can only mint a key carrying a
      # tag its owner may apply, so the creator's group owns the tag; nothing else
      # in the tailnet carries it. It is a probe and not a deploy identity: since
      # #1018 no tagged node reaches a port on either host, only the five Services
      # the probe reads.
      "tag:probe" = ["group:owner"]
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
      # identity, not a network boundary against target grants: it reaches the
      # agent broker, the edge root-target port and the laptop hosts-alias root
      # port, where only Warpgate's key authenticates.
      "tag:smortress" = ["group:owner"]
    }

    # The Tailscale API evaluates these every time the policy is saved, so a rule
    # that widens access fails the plan and never reaches the tailnet. Both sides
    # list every admitted destination: a test naming only :22 would save cleanly
    # beside a new rule that opened 8443 or 22000.
    tests = [
      {
        src    = var.tailscale_login
        accept = ["tag:smortress:22", "tag:smortress:443", "tag:smortress:8443", "tag:smortress:8444", "tag:smortress:8445", "tag:smortress:8448", "tag:smortress:22000", "tag:vps:22", "tag:pi:22", "svc:opds:443", "svc:immich:443", "svc:navidrome:443", "svc:assistant:443", "svc:sync:443", "svc:terminal:443", "svc:agent:443", "svc:dashboard:443", "svc:agent-tools:443", "svc:access:443"]
      },
      {
        src  = "tag:untrusted"
        deny = ["tag:smortress:22", "tag:smortress:443", "tag:smortress:8443", "tag:smortress:8444", "tag:smortress:8445", "tag:smortress:8448", "tag:smortress:22000", "tag:vps:22", "tag:pi:22", "smorespro:22", "svc:opds:443", "svc:immich:443", "svc:navidrome:443", "svc:assistant:443", "svc:sync:443", "svc:terminal:443", "svc:agent:443", "svc:dashboard:443", "svc:access:443", "svc:access:2222", "svc:cache:443", "svc:agent-tools:443"]
      },
      {
        # The edge reaches no host port at all. Its destinations are Service names
        # from the grants above, so this deny of every other host port and edge
        # login is the whole guard on the host: a rule that gave the tag a port
        # would fail here. Service destinations appear in `acl` even though the
        # comment above says they cannot; what matters is that this list and the
        # accept test below name every Service the edge is granted.
        src  = "tag:vps"
        deny = ["tag:smortress:22", "tag:smortress:443", "tag:smortress:8443", "tag:smortress:8444", "tag:smortress:8445", "tag:smortress:8448", "tag:smortress:22000", "tag:pi:22", "smorespro:22", "svc:navidrome:443", "svc:assistant:443", "svc:sync:443", "svc:terminal:443", "svc:agent:443", "svc:dashboard:443", "svc:access:443", "svc:access:2222", "svc:agent-tools:443"]
      },
      {
        # The edge's admitted set, one Service per grant; a grant added above
        # without a line here fails the policy save.
        src    = "tag:vps"
        accept = ["svc:opds:443", "svc:immich:443", "svc:cache:443"]
      },
      {
        # The names probe reaches, through the grants above, one port on each of
        # the five Services it reads; those five are the whole admitted set for
        # the tag, and it holds no host port anywhere. Another destination has to be
        # added here or this list fails the policy save.
        src    = "tag:probe"
        accept = ["svc:immich:443", "svc:navidrome:443", "svc:assistant:443", "svc:sync:443", "svc:opds:443"]
      },
      {
        # Everything else stays closed to tag:probe. A deny test may not name a
        # destination a grant admits, so no Service destination appears here: six
        # of them are admitted to this tag. The entries are every host port and
        # edge login any rule admits -- the edge's login included, which is what
        # keeps the probe a reader of Services rather than a way into a host.
        src  = "tag:probe"
        deny = ["tag:smortress:22", "tag:smortress:443", "tag:smortress:8443", "tag:smortress:8444", "tag:smortress:8445", "tag:smortress:8448", "tag:smortress:22000", "tag:vps:22", "tag:pi:22", "smorespro:22", "svc:access:443", "svc:access:2222", "svc:agent-tools:443"]
      },
      {
        # The host's own tag is shared by the coding sandbox and admits the
        # agent SSH broker port on svc:access plus the edge root-target login
        # (runbook §5.35) and the laptop hosts-alias root-target login (runbook
        # §5.36); the admin port stays owner-only, and no other target port or
        # Service is admitted.
        src    = "tag:smortress"
        accept = ["svc:access:2222", "tag:vps:22", "smorespro:22"]
      },
      {
        src  = "tag:smortress"
        deny = ["tag:smortress:22", "tag:smortress:443", "tag:smortress:8443", "tag:smortress:8444", "tag:smortress:8445", "tag:smortress:8448", "tag:smortress:22000", "tag:pi:22", "svc:opds:443", "svc:immich:443", "svc:navidrome:443", "svc:assistant:443", "svc:sync:443", "svc:terminal:443", "svc:agent:443", "svc:dashboard:443", "svc:access:443", "svc:cache:443", "svc:agent-tools:443"]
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
  depends_on = [tailscale_device_tags.smortress, tailscale_service.opds, tailscale_service.immich, tailscale_service.navidrome, tailscale_service.assistant, tailscale_service.sync, tailscale_service.terminal, tailscale_service.agent, tailscale_service.dashboard, tailscale_service.cache, tailscale_service.agent_tools, tailscale_service.access]

  # This resource is the whole policy, not a patch: the provider refuses to
  # replace a policy it did not write unless that is said out loud, and the
  # design's admitted set is the point of the apply. Rules dropped here are
  # dropped from the tailnet.
  overwrite_existing_content = true

  acl = jsonencode(local.tailnet_policy)
}

# OPDShelf's own Service: the first application off the per-port scheme. A Service
# gives the application a name of its own instead of a second port on the host's,
# and Tailscale terminates TLS there and issues the certificate for that name, so
# `https://opds.<tailnet>.ts.net/` is a URL the catalogue owns. This is also the
# experiment that proves Tailscale issues a certificate for a Service FQDN; the
# host's 8443 route (units/hosts/server/state/scripts/tailscale-serve.sh) stays as the rollback until it
# has. Owner-only: the ACL grants nothing but `group:owner` to it.
resource "tailscale_service" "opds" {
  count = var.tailnet == "" ? 0 : 1

  name  = "svc:opds"
  ports = ["tcp:443"]
}

# The rest of the core apps off the per-port scheme, the same shape and the same
# reason as OPDShelf's: a Service gives the application a name of its own instead
# of a second port on the host's, and Tailscale terminates TLS there and issues
# the certificate for that name, so `https://immich.<tailnet>.ts.net/` and its
# three siblings are URLs the applications own. The host routes in
# units/hosts/server/state/scripts/tailscale-serve.sh (443, 8448, 8444, 8445) stay as the rollback, so this
# is additive. Owner-only, like the catalogue's.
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

# The Syncthing GUI's own Service, the same shape as the rest: Serve forwards the
# client's Host unchanged and the GUI's check is on (design #897, T2), so the route
# reaches a loopback proxy that rewrites Host to the one address the GUI trusts.
# This name is the GUI's only way in; the old host route on 10000 is retired.
resource "tailscale_service" "sync" {
  count = var.tailnet == "" ? 0 : 1

  name  = "svc:sync"
  ports = ["tcp:443"]
}

# The zellij web terminal, the same shape and the same reason: zellij binds
# 127.0.0.1:8082 (the mise-declared dev.mise.zellij-web.service, which pins
# the owner it runs as) and Serve terminates TLS for the Service name,
# so `https://terminal.<tailnet>.ts.net/` is the URL the terminal owns. Owner-only, and never probed: `tag:probe` gets no grant.
resource "tailscale_service" "terminal" {
  count = var.tailnet == "" ? 0 : 1

  name  = "svc:terminal"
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

# The agent MCP broker: the broker binds the loopback-published listener
# 127.0.0.1:18015 through the agent-tools guard, and Serve terminates TLS for
# the Service name so smorespro's credential-free coding agent reaches the
# GitHub/TinyFish tool surface. Owner-only; smortress uses the direct guarded
# internal listener.
resource "tailscale_service" "agent_tools" {
  count = var.tailnet == "" ? 0 : 1

  name  = "svc:agent-tools"
  ports = ["tcp:443"]
}

# The mise remote build cache: mbx-cache binds loopback 18080 on smortress and
# Serve terminates TLS for the Service name, so `https://cache.<tailnet>.ts.net/`
# is the endpoint the public edge proxies as cache.sammohr.dev. Only tag:vps
# holds a grant on it; mbx-cache enforces GitHub OIDC bearer auth itself.
resource "tailscale_service" "cache" {
  count = var.tailnet == "" ? 0 : 1

  name  = "svc:cache"
  ports = ["tcp:443"]
}

# Warpgate's access Service: loopback 127.0.0.1:18020 serves the owner-only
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
