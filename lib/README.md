# `lib`

The one shared-library root. One rule decides what lives here:

> A file lives in `lib/` only if it is consumed by more than one host, or by an
> `images/` publisher.

A file with one consumer belongs in that consumer's tree. The rule is what keeps
a server-only helper out of the edge image and an edge-only Caddyfile out of the
server's. Neither host receives anything: since #1010 there is no listener on
either host, and the daily update timer is what starts a deploy.

## What is here

| Path | Consumed by |
| --- | --- |
| `pins.env` | `hosts/server/Containerfile`, `images/*` publishers, `scripts/refresh-pins.sh` with `server` or `edge` |
| `deploy/pre-switch.d/` | the hooks the daily update runs before it switches, on every host that runs one |
