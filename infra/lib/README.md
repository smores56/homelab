# `lib`

The one shared-library root. One rule decides what lives here:

> A file lives in `infra/lib/` only if it is consumed by more than one host, or by an
> `apps/images/` publisher.

A file with one consumer belongs in that consumer's tree. The rule is what keeps
a server-only helper out of the edge image and an edge-only Caddyfile out of the
server's. Neither host receives anything: since #1010 there is no listener on
either host, and the daily update timer is what starts a deploy.

## What is here

| Path | Consumed by |
| --- | --- |
| `pins.env` | `hosts/server/Containerfile`, `apps/images/*` publishers, `infra/scripts/refresh-pins.sh` with `server` or `edge` |
| `sysext/` | the shared runtime system-extension recipe and its contract (`infra/lib/sysext/README.md`) |
| `shell/tsv.bash` | the shared reader for tab-delimited tables: the stager, the updater, the host checks and the notify checks |
| `shell/payload.bash` | the payload table's two columns on top of `shell/tsv.bash`: resolved rows, field access, exact membership and duplicate destinations |
