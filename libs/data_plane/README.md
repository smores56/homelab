# data_plane

Portable, stdlib-only libraries for the Nix-free personal data system in #660.
They are service-independent: nothing here imports Kubernetes, Nix, or a
provider SDK. The same code runs in the local and external planes.

## Modules

| Module | Responsibility |
| --- | --- |
| `model` | Source contracts, per-field authority, capabilities, recovery groups |
| `identity` | Signed workload claims; external profiles cannot reach personal sources |
| `confirmation` | Normalized operation, hash binding, single-use/expiry/epoch gate, plain-text render |
| `event_log` | SQLite single-writer log, epochs, durable cursors, idempotency, long-poll |
| `intents` | SQLite intent/effect journal with a closed transition table; no blind replay |
| `broker` | Scoped reads and confirmed, revision-checked writes; outcome reconciliation |
| `broker_journal` | Adapter that persists the broker's full operation in the one journal |
| `collectors.relay` | Authenticated, schema-validated, rate-limited, idempotent ingest |
| `collectors.state` | The replica store: content-addressed objects and one `state.sqlite` per source; commit, tombstones, cursors, GC (`libs/data_plane/collectors/state.py`) |
| `collectors.raw` | Raw mail, calendar, finance, Brave, notes and tasks replicas; the absence ledger (`libs/data_plane/collectors/raw/replica.py`) |
| `collectors.stream` | Push-based collectors: an IMAP event updates the mail state in place (`libs/data_plane/collectors/stream/`) |
| `derived.hledger` | The finance replica as one hledger journal: the operator's mapping, the provider's own sign, an atomic no-churn write (`libs/data_plane/derived/hledger.py`) |
| `cli` | Two offline commands: validate a catalog, render an operation |

## Invariants

- **Authority is per field.** No database is called disposable because its media survives.
- **Raw first.** A replica stores the provider's bytes; an index, a ledger view or an
  ICS projection is derived and rebuildable, never the evidence. Absence is carried
  forward with a reason, not read as deletion (`libs/data_plane/collectors/raw/replica.py`).
- **Personal is local-only.** `IdentityIssuer` rejects a personal scope on the external profile.
- **Destructive, bulk, irreversible, and local-to-general writes need a human.**
  The gate binds a token to the operation hash, intent id, and source epoch; it is
  single-use and expires.
- **No blind replay.** An `outcome_unknown` intent is reconciled by reading the
  source; it never returns to `applying`.
- **Nothing here publishes group metadata.** The recovery-group manifest, the inventory it
  was rendered from and its renderer all went with the k3s tree; a group's repository URL
  is what the host's own restic units carry and nothing exposes it offsite.
## Commands

```sh
# host Python is fine in CI; locally use nix-shell for python3

PYTHONPATH=libs python3 -m data_plane validate-catalog catalog.json
PYTHONPATH=libs python3 -m data_plane render-confirmation operation.json
PYTHONPATH=libs python3 -m data_plane.derived.hledger --replica REPLICA/finance \
  --accounts INDEX/hledger/accounts.json --out INDEX/hledger/finance.journal
```

All three read a fixture and write to stdout or to the replica they are given;
nothing here shells out, reaches a network, or needs a host.

## Integration

- The platform's SQLite journal is the single source for intent state; the
  broker reaches it through `broker_journal.BrokerJournal`.
- The services that wrap these libraries still need OCI images and manifests;
