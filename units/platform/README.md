# platform

Shared cross-host policy, boot-plane units and helpers for the machines in this
repository. The unit is `kind = "library"`, `scope = "machine"`, with the
workspace distribution `homelab-platform` and the implicit `homelab` namespace
package under `src/homelab/platform/`.

One rule decides what lives here:

> A file lives under `units/platform/state/` only if it is consumed by more than
> one host, or by a published image unit.

A file with one consumer belongs in that consumer's tree: server-only helpers
stay out of the edge image and edge-only files stay out of the server's.

## Layout

| Path | Purpose |
| --- | --- |
| `state/containers/policy.json` | One minimal static container pull policy (`insecureAcceptAnything`); no signing keys, verity material, registries.d or per-host tables |
| `state/greenboot/` | Greenboot's required check, per-host assertions and non-fatal wanted check |
| `state/notify/checks.tsv` | Notification check declaration: name, period, grace, delivery and pinger |
| `state/pins.env` | Shared tool pins consumed by host images, app publishers and pin refresh |
| `state/shell/tsv.bash` | Shared reader for tab-delimited tables: stager, updater, host checks and notify checks |
| `state/shell/payload.bash` | Two-column payload table on top of `tsv.bash`: resolved rows, field access, exact membership and duplicate destinations |
| `state/ssh/` | `authorized-keys.d/`: login key and Warpgate client key read by hosts |
| `state/sudoers/` | Shared sudoers gate and drop-ins |
| `state/systemd/` | Static shared boot-plane units copied byte for byte; per-host units and drop-ins live under `units/hosts/<host>/state/systemd/` |
| `tests/` | pytest contracts for the plane graph, notify declaration, static policy and shell table readers |

The laptop's sysext layer recipes live under
`units/hosts/laptop/state/sysext/` and consume the shared table readers and
host facts from here.

## Why retained shell

`state/shell/tsv.bash` and `state/shell/payload.bash` stay small sourced shell
libraries because boot images, early-boot/staging scripts, host checks and
sysext publish recipes source them where only POSIX-style shell is guaranteed.
They validate the two table shapes once and are covered by pytest cases that
source the real files.

## Tests

```sh
uv run --locked --all-packages pytest units/platform/tests
```
