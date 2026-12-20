# tinyfish-proxy

A thin configuration over the shared stdlib-only proxy core
(`homelab.core.proxy_core` in `units/homelab/`) that is the only thing on smortress allowed to
dial TinyFish's MCP server, and the only thing that holds the TinyFish key.

## Why the key lives here and not in the agent

The personal agent runs a broad tool surface over the owner's data. The TinyFish
key is a paid account. If the key sat in the agent's `config.json`, every tool
the agent can reach would sit next to it. So the agent's MCP entry names
`http://tinyfish-proxy:18009/mcp` with no header, and this proxy adds
`Authorization: Bearer <key>` on the way out. The key is a Podman secret mounted
from SOPS ciphertext at `/run/secrets/tinyfish-api-key`, uid 1000 mode 0400.

The search key is spent by a process the agent cannot read, and the agent talks
to a fixed local name instead of the provider. The proxy joins
`agent-egress.network` for its upstream and `agent-local.network` for the agent.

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

## The search filter

The assistant has one TinyFish tool, `search`. The proxy also refuses
`fetch_content`, and refuses a search query that is empty, longer than 512
characters, contains a newline, names a local path (`/srv/`, `/var/srv/`,
`/home/`, `/opt/data/`, `/var/lib/state/`, `~/`, `file://`), looks like a file
or hex blob, or contains an obvious email, phone number or secret. The query
and the decision are logged to the proxy journal; sensitive refusals log only
the length, and the query never reaches the upstream on a refusal. This is an
accident filter, not a DLP: a short or encoded query, or a JSON-RPC batch
(it parses single objects only), can pass, and the log and review are the
control.

## Run

```sh
TINYFISH_PROXY_KEY_FILE=/run/secrets/tinyfish-api-key \
  python3 -m homelab.tinyfish_proxy.proxy
```

`TINYFISH_PROXY_HOST` defaults to `127.0.0.1`; the container sets `0.0.0.0` so
the published port reaches it.

## Tests

```sh
uv run --locked --all-packages pytest units/tinyfish-proxy/tests
```
