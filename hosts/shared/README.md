# hosts/shared

Shared cross-host policy, boot-plane sources and helpers for the machines in
this repository. It has no `host.toml` and no Python package of its own.

One rule decides what lives here:

> A file lives under `hosts/shared/` only if it is consumed by more than
> one host, or by a published image source.

A file with one consumer belongs in that consumer's tree: server-only helpers
stay out of the edge image and edge-only files stay out of the server's.

## Layout

| Path | Purpose |
| --- | --- |
| `containers/policy.json` | One minimal static container pull policy (`insecureAcceptAnything`); no signing keys, verity material, registries.d or per-host tables |
| `greenboot/` | Greenboot's required check, per-host assertions and non-fatal wanted check |
| `notify/checks.tsv` | Notification check declaration: name, period, grace, delivery and pinger |
| `pins.env` | Shared tool pins consumed by host images, app publishers and pin refresh |
| `shell/tsv.bash` | Shared reader for tab-delimited tables: stager, updater, host checks and notify checks |
| `shell/payload.bash` | Two-column payload table on top of `tsv.bash`: resolved rows, field access, exact membership and duplicate destinations |
| `ssh/` | `authorized-keys.d/`: login key and Warpgate client key read by hosts |
| `sudoers/` | Shared sudoers gate and drop-ins |
| `systemd/` | Static shared boot-plane units copied byte for byte; per-host units and drop-ins live under `hosts/<role>/boot/systemd/` |
| `scripts/` | Shared host scripts such as `deploy-page` |
| `sysext/` | Shared sysext recipe scripts (`stage`, `build`, `label`, boundary check, payload extractors, `sysext-update.sh` shim) |
| `mise-tasks.toml` | The shared `[test]` task definition included once by the root `mise.toml` |

Tests for this tree live in `packages/control/tests/shared/`.

The laptop's sysext layer recipes live under
`hosts/laptop/layers/` and consume the shared table readers and
host facts from here.

## Why retained shell

`shell/tsv.bash` and `shell/payload.bash` stay small sourced shell
libraries because boot images, early-boot/staging scripts, host checks and
sysext publish recipes source them where only POSIX-style shell is guaranteed.
They validate the two table shapes once and are covered by pytest cases that
source the real files.

## Tests

```sh
uv run --locked --all-packages pytest packages/control/tests/shared
```
