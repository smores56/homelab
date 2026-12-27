# control

Machine-scoped Python package (`homelab-control`) for CI, publish, deploy,
operator, secret and check CLIs. The single `homelab-control` console entry
point dispatches subcommands from the `inventory`, `render`, `release`,
`verify`, `operate` and `cli` layers; each command module exports
`COMMANDS: dict[str, Callable[[list[str]], int]]`, and `homelab-control --list`
prints available command names.

```sh
uv run --locked --all-packages homelab-control --list
uv run --locked --all-packages pytest packages/control/tests
```

The backup spec lives in `components/backups/specs/backups.toml` and its
renderer in `packages/control/src/homelab/control/render/backups.py`; render
checked-in native Materia state from component sources with
`homelab-control state render` and fail on drift with
`homelab-control state check`.

Shell survives only as documented boot/container glue and thin shims that exec
a `homelab-control` subcommand; converted commands own behavior and tests under
`packages/control`.
