# Backup runs

A backup run is one point in time. Every service the run covers is read from the
same recursive `tank@run-<id>` snapshot, so a database and the files beside it
cannot disagree about when they were taken. `hosts/server/scripts/run-lifecycle.sh`
owns that snapshot and nothing else; the per-service restore point is the Restic
plane's job, and T6's `restic-backup@.service` is the caller that starts a run,
marks each service complete and closes it.

## The id

A slot id is `<scope>-<UTC slot>`: `ssd` and `hdd` slot to the hour, `r2` to the
day, and the slot is the epoch rounded down before it is formatted. The slot id
is a pure function of the scope and the time, so two invocations in one slot
name the same slot. A retry after a failed attempt is a new run in that slot,
`<slot-id>-r<N>` (`-r1`, `-r2`, …), with its own record, snapshot and hold; `N`
is one more than the highest attempt seen in the slot's records and surviving
snapshots, so a retry never reuses an id even when a record was lost.
The slot id never names a second attempt, which is what lets a writer still
holding the dead attempt's id run harmlessly while the retry is live. Nothing
random and no pid reaches the name, so it is safe to compute again after a
crash.

```sh
/usr/libexec/run-lifecycle id hdd
```

## The lifecycle

`begin` is idempotent while an attempt is running. It runs every declared
service hook once, takes `zfs snapshot -r tank@run-<id>`, and puts the run's hold
tag on every snapshot in the set; a second `begin` finds the snapshot and the
holds and does neither again. A second `begin` after a failed attempt starts the
next attempt under `<slot-id>-r<N>`, with a fresh snapshot and hold under that
id, and points `active/<scope>` at it. A successful slot and a deliberately
stopped slot are not retried: there is nothing to recover, and a stop is an
operator decision rather than a fault the timer may undo. `begin` exits nonzero
with the slot's outcome there, so a unit fails at its precondition instead of
starting a driver that reports "no active run". A hook that fails records the
service as failed and pages; the snapshot is still taken, because the
crash-consistent tree is the fallback the design chose.

`wait` holds until every service in the run has marked itself with `complete`,
or until that attempt's retry window ends. The deadline is fixed when each
attempt begins and is never extended: a retry is a different run with its own
window, not a longer one. A service that fails backs up again from the same
snapshot while that attempt's window is open. A `wait` whose run is no longer
named by `active/<scope>` returns without destroying anything, so a writer from
the attempt it replaced cannot close the retry.

The three destroy paths are one function: success, failure and stop differ in the
outcome recorded, not in what they leave behind. Success destroys after every
service is complete. Failure destroys when a hook failed or the window expired
with a service missing. Stop destroys when the unit is stopped. Each releases
only the run's own hold tag and destroys only snapshots whose name ends in
`@run-<id>`, so another run, a pre-update snapshot or a rollback point is never
in scope. `finish <run-id>` refuses a live run unless the caller also names its
scope, and refuses an id whose record names a different scope. If the terminal
verdict cannot be written, `finish` leaves the record, pointer and snapshot
intact; it never destroys a snapshot while the record still says running.

## State

The run writes under `/var/lib/homelab/run` (root, `0700`): `state/<id>.json`
is the record, one per attempt, with `attempt` 0 for the slot's first run and
`N` for `<slot-id>-r<N>`; `active/<scope>` points at the run a stop should
destroy, and `last/<scope>` keeps the last id so a second `wait` reports the same
verdict. The state is a record, not the source of truth: the ZFS snapshot list
is what `destroy_run` acts on and what a retry counts, so a missing state file
neither stops a named destroy nor lets a retry re-mint an id whose snapshot
still exists.

## What is not here

The service backup itself — the Restic snapshot, its tags, freshness and
retention — belongs to the service plane (`hosts/server/scripts/restic-backup.sh`
and `restic-verify.sh`). This program gives it the snapshot to read and the
`complete <run-id>` call that closes the service's part of the run. The template
still has no `[Install]` section and no timer: a run starts only when a unit names one,
and `restic-backup@<backend>.service` is that caller.

The operator commands, including every `sudo` step, are in
`hosts/server/runbook.md` §6.4 and §6.5.
