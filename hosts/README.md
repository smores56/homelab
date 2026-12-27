# hosts

Host sources for the machine fleet. Each host role carries only its own boot
contract and metadata:

- `server/` -- `smortress`, the derived uCore bootc server image and boot contract.
- `edge/` -- `smoresnet`, the public VPS bootc image and gateway controller host.
- `laptop/` -- `smorespro`, the laptop bootc image and unsigned runtime layers.
- `tang/` -- `smorespi`, a Raspberry Pi OS Lite Tang shell bootstrap/config host (no bootc image).
- `shared/` -- cross-host policy, static boot-plane units, greenboot, shell
  table readers, shared sysext recipes, SSH/sudoers data and tool pins.

Each role directory carries `host.toml` (`role`, `hostname`), `README.md`,
`runbook.md`, `boot/` (the boot contract), and, for bootc roles,
`image/Containerfile` plus Python support and tests. `laptop/layers/` holds the
laptop's three unsigned runtime layer recipes and `layers.toml`. `shared/` has
no `host.toml` and holds only files consumed by more than one host or a
published image.

`hosts/` is a group container, not a source: it has only these child sources
and this README; task configuration cascades from the root `mise.toml`. Source
task IDs are path-based (`//hosts/server:test`), and the layout rules are in
[`docs/conventions.md`](../../docs/conventions.md#layout). Host operations live
in each role's `runbook.md`.
