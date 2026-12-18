# The names the public edge serves (design #725). This file held the cluster
# tunnel: its ingress map, its remotely-managed config and the DNS set derived
# from them. SDLC #833 retired all three with the tunnel, so what is left is the
# desired state of the edge alone.
locals {
  # The names the A records point at the VPS. They were the cluster tunnel's
  # until the grey-cloud records replaced their CNAMEs, so nothing here names a
  # tunnel any more.
  edge_hosts     = ["@", "bootstrap", "builder", "photos", "opds", "recovery", "mta-sts", "resume", "keyboards", "www"]
  edge_dns_hosts = var.edge_ipv4 == "" ? [] : local.edge_hosts

  # Names whose origin is the VPS itself, not a tunnel route. The recovery
  # reader reads R2 directly and never had one, bootstrap is a redirect Caddy
  # answers on this box, the MTA-STS policy is a `respond` block here, the
  # public builder endpoint terminates TLS and mTLS on this box, and the apex,
  # resume, keyboards and www are Caddy sites on the box too.
  edge_only_hosts = ["@", "bootstrap", "builder", "recovery", "mta-sts", "resume", "keyboards", "www"]
}
