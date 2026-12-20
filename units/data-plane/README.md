# data-plane

The `homelab-data-plane` workspace member (`homelab.data_plane`): portable,
stdlib-only libraries for the current-state personal data system in #660 and
#979. They are service-independent: nothing here imports Kubernetes,
Nix, or a provider SDK. The host collectors write the feeds; the same code
runs wherever those collectors run.

The write broker, confirmation surface, event log, intent journal, identity
issuer and their CLI were deleted with the retired access layer (#995, #988).
Git history and those issues keep the design; nothing in this package imports
them. The relay, the JSON Schema layer it validated against, and the adapter
and fidelity declarations that fed it went the same way: the raw collectors
carry their own `fidelity_fields`, and nothing outside that cluster imported it.

## Modules

| Module | Responsibility |
| --- | --- |
| `model` | Fidelity limits: a field a provider cannot preserve faithfully |
| `collectors.state` | The feed a collector writes -- a page per object, `state.json` last -- and the absence ledger it carries (`src/homelab/data_plane/collectors/state.py`) |
| `collectors.raw` | Raw calendar, finance and browsing collectors; the report and commit one pass returns (`src/homelab/data_plane/collectors/raw/feed.py`) |
| `collectors.stream` | Push-based collectors: an IMAP event updates the mail state in place (`src/homelab/data_plane/collectors/stream/`) |
| `derived.hledger` | The finance feed as one hledger journal: the operator's mapping, the provider's own sign, an atomic no-churn write (`src/homelab/data_plane/derived/hledger.py`) |

## Invariants

- **Authority is per field.** No database is called disposable because its media survives.
- **Raw first.** A feed stores the provider's bytes; an index, a ledger view or an
  ICS projection is derived and rebuildable, never the evidence. Absence is carried
  forward with a reason, not read as deletion (`src/homelab/data_plane/collectors/state.py`).
- **Nothing here publishes group metadata.** The recovery-group manifest, the inventory it
  was rendered from and its renderer all went with the k3s tree; a group's repository URL
  is what the host's own restic units carry and nothing exposes it offsite.

## Commands

```sh
uv run --locked --all-packages python -m homelab.data_plane.derived.hledger --feed FEEDS/finance \
  --accounts INDEX/hledger/accounts.json --out INDEX/hledger/finance.journal
```

It reads a feed and writes the journal it is given; nothing here shells out,
reaches a network, or needs a host.

The package's tests live beside it under `units/data-plane/tests/` and run as
the `//units/data-plane:test` workspace task; the unit depends on
`homelab-agent-media` for the shared IMAP LIST corpus under its upstream
`tests/fixtures/` tree.

## Integration

- The host units run the raw and stream collectors and the ledger derivation;
  each is a `python3 -m` invocation with `PYTHONPATH` naming this package.
- The services that wrap these libraries still need OCI images and manifests;
  that wiring lives outside this package, in the host's Quadlets and units.
