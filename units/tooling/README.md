# tooling

Machine-scoped Python package (`homelab-tooling`) for CI, publish, deploy,
operator, secret and check CLIs. The single `homelab-tooling` console entry
point dispatches subcommands dynamically: each `homelab/tooling/*.py` module
(excluding `cli.py`) exports `COMMANDS: dict[str, Callable[[list[str]], int]]`,
and `homelab-tooling --list` prints the available command names.

```
uv run --locked --all-packages homelab-tooling --list
uv run --locked --all-packages pytest units/tooling/tests
```

Shell survives only as documented boot/container glue and thin shims that exec
a `homelab-tooling` subcommand; converted commands own their behavior and tests
under this unit.
