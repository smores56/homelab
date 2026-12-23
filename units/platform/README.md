# platform

Shared cross-host policy, boot-plane units and helpers for the machines in this
repository. The unit is `kind = "library"`, `scope = "machine"`, with the
workspace distribution `homelab-platform` and the implicit `homelab` namespace
package under `src/homelab/platform/`.

One rule decides what lives here:

> A file lives under `units/platform/state/` only if it is consumed by more than
> one host, or by a published image unit.

A file with one consumer belongs in that consumer's tree. The rule is what keeps
a server-only helper out of the edge image and an edge-only file out of the
server's. Neither host receives anything: since #1010 there is no listener on
either host, and the daily update timer is what starts a deploy.

## Layout

| Path | Purpose |
| --- | --- |
| `state/containers/policy.json` | The one minimal static container pull policy (`insecureAcceptAnything`); no signing keys, verity material, registries.d or per-host policy tables |
| `state/greenboot/` | Greenboot's required check, per-host assertions and non-fatal wanted check |
| `state/notify/checks.tsv` | The notification check declaration: name, period, grace, delivery and pinger |
| `state/pins.env` | Shared tool pins consumed by host images, app publishers and pin refresh |
| `state/shell/tsv.bash` | The shared reader for tab-delimited tables: the stager, the updater, the host checks and the notify checks |
| `state/shell/payload.bash` | The payload table's two columns on top of `state/shell/tsv.bash`: resolved rows, field access, exact membership and duplicate destinations |
| `state/ssh/` | `authorized-keys.d/`: the one login key every host reads |
| `state/sudoers/` | The shared sudoers gate and its drop-ins |
| `state/systemd/` | Static shared boot-plane units copied byte for byte; per-host units and drop-ins live under `units/hosts/<host>/state/systemd/` |
| `tests/` | Behavior-first pytest contracts for the plane graph, notify declaration, static policy and shell table readers |

The laptop's sysext layer recipes live under `units/hosts/laptop/state/sysext/` and consume
the shared table readers and host facts from here.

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
