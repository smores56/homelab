# platform

Shared cross-host policy, boot-plane templates and host facts for the machines
in this repository. The unit is `kind = "library"`, `scope = "machine"`, with
the workspace distribution `homelab-platform` and the implicit `homelab`
namespace package under `src/homelab/platform/`.

One rule decides what lives here:

> A file lives under `units/platform/state/` only if it is consumed by more than
> one host, or by an `apps/images/` publisher.

A file with one consumer belongs in that consumer's tree. The rule is what keeps
a server-only helper out of the edge image and an edge-only Caddyfile out of the
server's. Neither host receives anything: since #1010 there is no listener on
either host, and the daily update timer is what starts a deploy.

## Layout

| Path | Purpose |
| --- | --- |
| `state/containers/` | The shared signature-policy contract (`policy.json`, `policy.d/<role>.json`, `registries.d/`), `cosign.pub`, `sysext-verity.pem` and `render-policy.sh`, which renders one role's policy at image build, Ignition render and publish time |
| `state/greenboot/` | Greenboot's required check, per-host assertions and non-fatal wanted check |
| `state/hosts.d/` | `<role>.env`: what only that host decides (its image repository, boot-plane tokens, timer window and tailnet facts) |
| `state/notify/checks.tsv` | The notification check declaration: name, period, grace, delivery and pinger |
| `state/pins.env` | Shared tool pins consumed by host images, app publishers and pin refresh |
| `state/shell/tsv.bash` | The shared reader for tab-delimited tables: the stager, the updater, the host checks and the notify checks |
| `state/shell/payload.bash` | The payload table's two columns on top of `state/shell/tsv.bash`: resolved rows, field access, exact membership and duplicate destinations |
| `state/ssh/` | `authorized-keys.d/`: the one login key every host reads |
| `state/sudoers/` | The shared sudoers gate and its drop-ins |
| `state/systemd/units/` | The boot plane's `*.in` templates |
| `src/homelab/platform/render_units.py` | The boot-plane renderer: importable module and CLI run from host build contexts |
| `tests/` | Behavior-first pytest contracts for the renderer, plane graph, notify declaration, policy renderer and shell table readers |

The `infra/lib/sysext/` recipe and `infra/lib/python/` libraries remain outside
this unit until their own migration tasks; they consume the shared table readers
and host facts from here.

## Why retained shell

`state/shell/tsv.bash` and `state/shell/payload.bash` stay small sourced shell
libraries because the boot images, early-boot/staging scripts, host checks and
sysext publish recipe source them where only POSIX-style shell is guaranteed;
adding a Python runtime dependency to that boot glue would couple early image
steps to an interpreter before it is available in the base. They validate the
two table shapes once so callers cannot silently shift columns or accept short
rows, and their behavior is covered by pytest cases that source the real files.

## Tests

From the repository root:

```sh
uv run --locked --all-packages pytest units/platform/tests
```

The root `mise run check` gate selects this suite when platform state, code or
tests change.
