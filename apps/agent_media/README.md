# agent_media

The MCP sidecar that gives the sealed personal agent Immich albums, mail
folders and Sieve rules, and calendars, without handing it a credential.

## Why the credentials live here and not in the agent

The appliance agent (`hosts/server/units/quadlet/agent-local.container`) has no
default route by design and mounts `/srv/photos` read-only. Immich needs an API
key and mail needs an app password; putting either in the agent's `config.json`
would sit it next to every tool the agent can reach. So the agent's MCP entry
names `http://smortress-agent-media:18010/mcp` with no header, and this
sidecar holds both credentials as Podman secrets mounted read-only at
`/run/secrets/agent-immich-api-key` and `/run/secrets/agent-mail-app-password`.

It joins `agent-local.network` to face the agent, `immich.network` for the
library API and `agent-collect.network` for the mail and calendar hosts. It
never joins `agent-general.network`, and neither of the other two networks has
a route to it. The design is SDLC #1266; the locked choices are the
`agent-media-holds-service-credentials`, `agent-owns-the-active-sieve-script`
and `agent-deletes-only-empty-containers` decision nodes.

## What exists today

The transport: `POST /mcp` answers the MCP handshake over JSON-RPC 2.0
(`initialize`, `ping`, `notifications/initialized`) and an empty `tools/list`.
Tools arrive one commit at a time behind the explicit enabled-tools list, and a
tool that is not registered is refused as an unknown tool, never as an empty
success. `GET /healthz` is the probe; every other route is a 404 or a 405 with a
JSON body. The stream half of streamable HTTP is not offered: the sidecar never
sends a server-initiated message, so `GET /mcp` is a 405.

## Run

```sh
python3 -m apps.agent_media
```

`AGENT_MEDIA_HOST` defaults to `0.0.0.0`, which is the container's wildcard
address: the Quadlet publishes a loopback port, and a process bound to loopback
inside its own namespace would never see the DNATed traffic. `AGENT_MEDIA_PORT`
defaults to `18010` and a value that is not a TCP port is a startup error, not
a fallback.

## Tests

```sh
python -m pytest apps/agent_media/tests
```
