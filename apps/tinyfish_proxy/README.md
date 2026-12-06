# tinyfish_proxy

A thin configuration over the shared stdlib-only proxy core
(`apps/_shared/proxy_core.py`) that is the only thing on smortress allowed to
dial TinyFish's MCP server, and the only thing that holds the TinyFish key.

## Why the key lives here and not in the agent

The general agent (`hosts/server/units/quadlet/agent-general.container`) is
internet-connected by design and runs a broad tool surface. The TinyFish key is a
paid account. If the key sat in the agent's `config.json`, every tool the agent
can reach would sit next to it. So the agent's MCP entry names
`http://tinyfish-proxy:18009/mcp` with no header, and this proxy adds
`Authorization: Bearer <key>` on the way out. The key is a Podman secret mounted
from SOPS ciphertext at `/run/secrets/tinyfish-api-key`, uid 1000 mode 0400.

This is the same boundary as `apps/agent_proxy`: the hosted model key and the
search key are both spent by a process the agent cannot read, and the agent talks
to a fixed local name instead of the provider.

## What it refuses, structurally

- One pinned upstream (`https://agent.tinyfish.ai/mcp`) is a module constant. No
  request field, header or environment variable moves it.
- Four routes only: `POST /mcp`, `GET /mcp` (the server-to-client SSE stream),
  `DELETE /mcp` (session termination), `GET /healthz`. Everything else is a 404
  with a JSON body and `Cache-Control: no-store`.
- A request body over 1 MiB is refused from its `Content-Length` before a byte of
  it is read.
- The inbound `Authorization` is dropped and replaced. `Host`, hop-by-hop headers
  and every `X-Forwarded-*` are never forwarded. The MCP session, protocol version
  and SSE resume headers are the allowlist.
- Redirects are not followed, and an upstream `Location` header is dropped.
- Responses are relayed unbuffered, so an SSE stream stays a stream.
- The key is never logged, echoed or placed in argv.

## Run

```sh
TINYFISH_PROXY_KEY_FILE=/run/secrets/tinyfish-api-key python3 proxy.py
```

`TINYFISH_PROXY_HOST` defaults to `127.0.0.1`; the container sets `0.0.0.0` so
the published port reaches it.

## Tests

```sh
python -m pytest apps/tinyfish_proxy/tests
```
