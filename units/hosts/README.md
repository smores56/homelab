# hosts

Non-owning group for the five machine-scope host units and boot contracts:

- `server` -- `smortress`, the derived uCore bootc server image and boot contract.
- `edge` -- `smoresnet`, the public VPS bootc image and gateway controller host.
- `laptop` -- `smorespro`, the laptop bootc image and unsigned runtime layers.
- `tang` -- `smorespi`, a Raspberry Pi OS Lite Tang shell bootstrap/config host (no bootc image).
- `work` -- `smoreswork`, the non-bootc pseudo-host holding the work Mac's
  `desktop-macos` and `work` host-specific dotfiles payloads.

Each bootc child directory carries its own `unit.toml`, `README.md`,
`runbook.md`, image, state, checks and tests; `work` is the non-bootc
pseudo-host holding only the work Mac's host-specific dotfiles payloads. The
host trees are described in
[`docs/conventions.md`](../../docs/conventions.md#layout) and operated through
each unit's own documentation.

This directory is a group, not a unit: it is a non-owning, scope-homogeneous
container holding only these child units and this README. It has no `unit.toml`,
`mise.toml`, `pyproject.toml`, `state/`, tests or tasks, and all children share
`scope = "machine"`. Canonical unit IDs and task IDs are path-based, for example
`units/hosts/server` and `//units/hosts/server:test`. Cross-cutting units
(`homelab`, `platform`, `materia`, `secrets`, `tofu`, `recovery`,
`tooling`) stay flat under `units/`.
