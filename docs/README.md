# Documentation

Five cross-cutting pages. Everything else belongs in the unit `README.md` or
`runbook.md` that operates it, in the code it describes, or in `git log`.
Documentation states only what an operator installs, operates, recovers or
proves; pending owner migration gates live only with the procedure in
`docs/secrets.md`.

| Document | What it is |
| --- | --- |
| `conventions.md` | The shared rules: machine/human boundary, naming, layout, ownership and secrets. Read it before adding a path or a file. |
| `datasets.md` | What a `raw/` tree may hold, what belongs in `state/` and `cache/`, and the mount rule that enforces it. |
| `recovery-kit.md` | What has to survive every machine, and the drill that proves it. |
| `collectors.md` | What writes each raw dataset, its schedule and layout, and how the assistant reads it directly. |
| `secrets.md` | One row per credential: where it lives, who reads it, how it rotates. |

Host operations live beside the code they operate:

| Runbook | Host |
| --- | --- |
| `units/hosts/server/runbook.md` | smortress: install, secrets, deploy, applications, recovery, access. |
| `units/hosts/laptop/runbook.md` | smorespro: unlock, sudo/polkit, updates, runtime layers, desktop, Warpgate target, Materia host. |
| `units/hosts/edge/runbook.md` | smoresnet: Ignition, install, bootstrap, release, public names. |
| `units/hosts/tang/runbook.md` | smorespi: Pi OS Lite bootstrap, Tang key backup/restore/rotation, manual tailnet join. |

`units/materia/README.md` holds the component map, local component checks and
notes; `units/recovery/README.md` holds the recovery reader's design and
operator procedure.
