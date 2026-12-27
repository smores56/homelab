# SDLC tooling unit

The stdlib-only `sdlc` state ledger CLI and checker live here. `state/skills/`
holds the agent skills deployed through the dotfiles mise groups, and
`state/hooks/` holds the pre-commit gate installer for state checkouts.

The dotfiles `sdlc` launcher resolves this unit inside the homelab checkout:

```sh
python3 "$HOME/Repos/github.com/smores56/homelab/packages/sdlc/src/homelab/sdlc/sdlc_commands.py" --help
```

State checkouts name the tool directory in `flow.toml`:

```toml
[repos]
tool = "../homelab/packages/sdlc/src/homelab/sdlc"
```

Install the gate into a state checkout once with:

```sh
sh packages/sdlc/state/hooks/install.sh /path/to/state
```

The dotfiles install skills through normal mise profile groups: the personal
payload carries them for smortress and the laptop, and the work payload carries
them for the work Mac (`~/Repos/github.com/smores56/homelab` clones it at the
same path there).
