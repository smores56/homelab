# Collectors and the raw datasets

The `collectors` Materia component on smortress writes the raw datasets that the
personal assistant reads directly. There is no separate feed ledger, custom
collector package or agent-side ingestion service: every collector is an
upstream image or a small stdlib script scheduled by systemd through Materia.

| Dataset | Writer | Schedule | Layout |
| --- | --- | --- | --- |
| `raw/email` | `mbsync` (`docker.io/theohbrothers/docker-isync:1.5.1`) | every 15 minutes | Maildir tree at `/srv/email`, `INBOX/` and one directory per Fastmail folder |
| `raw/calendar` | `vdirsyncer` (`docker.io/bleala/vdirsyncer:2.7.1`) | every 15 minutes | one `<collection>/<uid>.ics` file per calendar event under `/srv/calendar` |
| `raw/finance` | `collectors-finance.sh` + `hledger` (`docker.io/dastapov/hledger:2.0`) | daily at 06:30 `America/New_York` | `/srv/finance/provider.json` (whole SimpleFIN AccountSet), `transactions.json`, `transactions.csv`, `finance.journal`, and the operator-owned `accounts.json` mapping |
| `raw/history` | `ffsclient` (tiny `units/ffsclient` image) | every 15 minutes | `/srv/history/history.json` snapshot of the Firefox Sync history collection |
| `raw/music` | beets (`docker.io/linuxserver/beets:2.15.0`) | operator-started oneshot after Navidrome, no timer | the organized library tree under `/srv/music`, user-mutable so beets can tag and rename it |

All five are user-mutable raw trees. Collector process state lives separately
under `/var/lib/state/collectors/`: `mbsync` sync state, `vdirsyncer` state,
`ffs/session.secret` for the operator-created Firefox Sync session, and the
beets library database/config under `beets/`.

`mbsync`, `vdirsyncer` and `finance` use the plain `collectors.network` bridge.
`ffsclient-history.service` has no direct default route: it joins the sealed
`agent-gateway.network` bridge at `10.89.75.5` and reaches the Firefox Sync
allowlist only through the secret-free egress proxy at
`http://10.89.75.4:18012`. `beets` and the `hledger` validation pass run with
`--network none`.

## Finance

`finance.service` runs `collectors-finance.sh`, which reads
`materia-collectors-simplefin-access-url` with `podman secret inspect
--showsecret` into a temporary file, fetches `/accounts` with pending items
explicitly requested, and writes the files atomically. The script refuses a
provider error or incomplete account instead of degrading the snapshot, keeps
the provider's amount sign on the mapped asset account with the exact negation
on `expenses:unknown`, marks pending rows `!` and cleared rows `*`, skips
records with no usable date, and preserves an existing `accounts.json`. The
seed mapping is `hledger-accounts.json` in the component. The service then runs
`hledger -f /data/finance.journal check` in a network-less read-only container,
so a journal hledger cannot parse fails the unit.

## Mail, calendar and history

`mbsync` is download-only: channels use `Sync Pull`, `Remove Near` and
`Expunge Near`, never upload local changes. Its password is mounted from
`materia-collectors-fastmail-mail-password` as a 0400 Podman secret and read by
`PassCmd`, not placed in argv. `vdirsyncer` discovers the Fastmail CalDAV
calendars with `collections = ["from a"]`, marks the remote storage
`read_only = true`, and mounts
`materia-collectors-fastmail-calendar-password` the same way. The `ffsclient`
service is skipped unless the operator has placed a session file at
`/var/lib/state/collectors/ffs/session.secret`.

## Backups and checks

The `feeds` service in the storage table covers `/raw/email`, `/raw/calendar`,
`/raw/finance`, `/raw/history`, `/raw/sdlc` and `/state/collectors`, so the
grouped `feeds-backup-{ssd,hdd,r2}` profiles retain all collector data.
`/srv/sdlc` is for the assistant's SDLC state export and is mounted read-only
in `agent-local`; the `feeds` backup profile includes it even when empty.

Storage layout and dataset mutability are enforced from
`units/boot-helper/src/homelab/boot_helper/storage.py`; component resources,
schedules and service hardening are checked by
`units/hosts/server/tests/test_collectors.py`,
`units/hosts/server/tests/test_agent_quadlets.py` and
`units/materia/tests/test_components.py`. Live operator procedures -- rotating
the Fastmail app passwords, SimpleFIN access URL, creating the `ffsclient`
session, running beets, and verifying one sync pass per source -- are in
`units/hosts/server/runbook.md` §5.7, and the assistant-side read proof is
§5.13.
