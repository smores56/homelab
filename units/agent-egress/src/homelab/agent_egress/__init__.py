"""Collector egress: the allowlist forward proxy.

One process, one policy document. The proxy is the only thing a collector
container may reach off the host, and it accepts only the hostnames and ports its
source label holds -- for CONNECT, gated a second time on the TLS SNI. The
DNS responder that used to ship beside it is deleted: the Sync reader names the
proxy by address and carries the target host inside CONNECT, so no name is
resolved in the collector's path (and Podman ignores `--dns` on an internal
network).

Ported from smores56/nix-config's ingest plane (`modules/lib/ingest/policy.py`,
`proxy.py`) and adapted to a podman bridge network: per-tap host addresses, guest
addresses and NixOS paths have no equivalent here, so the source label arrives as
`--source` on the listener instead.
"""

from .policy import Policy, PolicyError

__all__ = ["Policy", "PolicyError"]
