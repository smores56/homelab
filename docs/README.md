# Documentation

Nine pages. Anything else belongs in the code it describes, in `git log`, or in
the runbook for the host it operates on.

| Document | What it is |
| --- | --- |
| `conventions.md` | The rules the homelab repositories share: the machine/human boundary, naming, layout, and secrets. Read it before adding a path or a file. |
| `datasets.md` | What a `raw/` tree may hold, what belongs in `state/`, and the mount rule that enforces it. |
| `backup-runs.md` | The run-id snapshot lifecycle: the deterministic id, the hook, the hold, the retry window, the three destroy paths, and the service backup that closes each run. |
| `recovery-kit.md` | What has to survive every machine, and the drill that proves it. Start here. |
| `agent-data-plane.md` | What an agent reads: per feed, the mount it is read at, what a feed's `state.json` means, and how a folder name is encoded on disk. |
| `recovery.md` | The reader on the edge: the one login, the view, what resumes, and the at-rest guarantees. |
| `secrets.md` | One row per credential: where it lives, who reads it, how it rotates. |
| `kanbei-critical.md` | Which paths need owner review before they land. |
| `agent-sandbox-spike.md` | The throwaway two-host sandbox spike: the laptop prerequisites, the measured cells it records, and the decision it feeds. |

Operator steps live beside the code they operate:

| Runbook | Host |
| --- | --- |
| `hosts/server/runbook.md` | smortress: install, secrets, deploy, applications, recovery. |
| `hosts/laptop/runbook.md` | smorespro: disk unlock, sudo, the tailnet widget, Syncthing, a staged update. |
| `hosts/edge/runbook.md` | smoresnet: Ignition, install, bootstrap, release. |
| `hosts/tang/runbook.md` | smorespi: the Tang server's key copy, cutover, rollback and staged update. |
