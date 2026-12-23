# Documentation

Five pages. Anything else belongs in the code it describes, in `git log`, or in
the owning unit's `README.md`/`runbook.md`.

| Document | What it is |
| --- | --- |
| `conventions.md` | The rules the homelab repositories share: the machine/human boundary, naming, layout, ownership, and secrets. Read it before adding a path or a file. This is the one ownership and layout map. |
| `datasets.md` | What a `raw/` tree may hold, what belongs in `state/` and `cache/`, and the mount rule that enforces it. |
| `recovery-kit.md` | What has to survive every machine, and the drill that proves it. Start here. |
| `agent-data-plane.md` | What an agent reads: per feed, the mount it is read at, what a feed's `state.json` means, and how a folder name is encoded on disk. |
| `secrets.md` | One row per credential: where it lives, who reads it, how it rotates. |

Unit operations and local checks live beside their code. In particular,
`units/materia/README.md` holds the component map, local component checks and
component notes, and `units/recovery/README.md` holds the recovery reader's
design, at-rest guarantees and operator procedure.

Operator steps live beside the code they operate:

| Runbook | Host |
| --- | --- |
| `units/hosts/server/runbook.md` | smortress: install, secrets, deploy, applications, recovery. |
| `units/hosts/laptop/runbook.md` | smorespro: disk unlock, sudo, the tailnet widget, Syncthing and Stremio, a staged update, and the fresh-install Flatpak verification. |
| `units/hosts/edge/runbook.md` | smoresnet: Ignition, install, bootstrap, release. |
| `units/hosts/tang/runbook.md` | smorespi: Pi OS Lite bootstrap, Tang key backup/restore/rotation and manual tailnet join. |
