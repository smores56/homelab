# `lib`

The one shared-library root. One rule decides what lives here:

> A file lives in `lib/` only if it is consumed by more than one host, or by an
> `images/` publisher.

A file with one consumer belongs in that consumer's tree. The rule is what keeps
a server-only helper out of the edge image and an edge-only Caddyfile out of the
server's, and it is why the deploy decision is here: the server and the edge run
the same queue loop over the same file format, and differ only in the policy each
passes in. Neither receives anything: since #1010 there is no listener on either
host, and the poll is what fills the queue.

## What is here

| Path | Consumed by |
| --- | --- |
| `pins.env` | `hosts/server/Containerfile`, `images/*` publishers, `scripts/refresh-pins.sh` with `server` or `edge` |
| `python/deploy/` | the deploy package: `decisions.py` (the repo allowlist per role, the tag name, the digest and label shapes, descendancy, the journal vocabulary, the coalesce key, the state and denylist records) and `verify.py` (the program both hosts install, run under each host's `deploy/policy.d/<host>.json`) |
| `deploy/drain.sh` | both drains: the FIFO/pop/retry loop, with the role's gate and action as hooks |
| `deploy/fixtures/` | both hosts' policy tables: one JSON document per accept/hold/refuse outcome, replayed by `tests/deploy/fixtures.bats` (the server's programs under the server's table) and `tests/deploy/edge-verify.bats` (the same documents through the same program under the edge's, which is what makes the set a contract between the hosts rather than a description of one) |

The image installs the package at `/usr/libexec/deploy/` and the verifier at
`/usr/libexec/deploy-verify.py`; the program imports `deploy.decisions` by name,
so a checkout names `lib/python` on `PYTHONPATH` and the host resolves the
installed package from the program's own directory.
