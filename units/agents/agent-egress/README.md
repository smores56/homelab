# agent-egress

The allowlist egress proxy package (`homelab-agent-egress`,
`homelab.agent_egress`) and its image. One stdlib-only process is the only thing
a collector container may reach off the host: it accepts only the hostnames and
ports a source label holds, for CONNECT gated a second time on the TLS SNI. The
Sync reader names the proxy by address and carries the target host inside
CONNECT, so no name is resolved in the collector's path.

## Modules

| Module | Responsibility |
| --- | --- |
| `policy` | Pure policy document loading and validation: `{version, sources: {<label>: {allow: ["host:port", ...]}}}` with reviewed `*.` suffix grants, host normalisation and the TLS ClientHello SNI parser; every malformed document, unknown label or bad grant is a startup refusal |
| `proxy` | One listener per `--source` label: CONNECT gated on the granted `(host, port)` and the first ClientHello's SNI, absolute-form HTTP checked on both the request target and `Host`, metadata-only JSON logs (time, source, target host/port, decision, byte counts; never paths, queries or payload bytes) |
| `__main__` | `python3 -m homelab.agent_egress proxy --policy <json> --source <label> --listen <host:port>` entry point |

## Image and policy ownership

`image/Containerfile` derives from the shared `python-base` image through
`ARG PYTHON_BASE_IMAGE=ghcr.io/smores56/homelab/python-base:latest`, builds the
workspace wheels (`homelab-core` and `homelab-agent-egress`), and installs
`homelab-agent-egress` from those wheels into `/app/venv` with no package
manager, index URL, third-party dependency or trust store. It runs as numeric
`USER 1000:1000`; nothing in the image is written at runtime.

The policy document and deployment belong to the server/agent units, not this
unit:

- The JSON policy is `units/materia/state/components/agent/templates/egress-policy.json`.
  The `agent` component's `agent-egress-proxy.container` mounts it read-only from
  `/var/lib/materia/components/agent/templates/egress-policy.json` at
  `/etc/homelab/agent/egress-policy.json` and runs
  `proxy --policy /etc/homelab/agent/egress-policy.json --source ffs --listen 0.0.0.0:3128`.
- The network-wide nftables egress policy, its renderer and the bridge are
  `units/materia/state/components/agent/agent-egress.network`,
  `agent-egress.nft` and `agent-egress.sh`, wired through
  `units/hosts/server/state/rootfs/etc/systemd/system/agent-egress-network.service.d/10-egress.conf`.
  The filtered bridge also carries the secret-free `agentgateway-egress`
  CONNECT proxy, the `agentgateway-agents-egress` GitHub/TinyFish MCP adapter
  and the `agent-jmap` adapter for their pinned public origins; the collector's
  `--source ffs` listener above is a separate allowlist path.

Policy and configuration changes are edits in those owning files, reviewed
there; this unit only provides the packaged proxy.

## Run

```sh
uv run --locked --all-packages python -m homelab.agent_egress proxy \
  --policy /path/to/policy.json --source ffs --listen 127.0.0.1:3128
```

## Tests

```sh
uv run --locked --all-packages pytest units/agents/agent-egress/tests
```
