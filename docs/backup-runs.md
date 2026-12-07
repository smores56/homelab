# Backup runs

A backup run is one point in time. Every service the run covers is read from the
same recursive `tank@run-<id>` snapshot, so a database and the files beside it
cannot disagree about when they were taken. `hosts/server/scripts/run-lifecycle.sh`
owns that snapshot and nothing else; the per-service restore point is the Restic
plane's job, and T6's `restic-backup@.service` is the caller that starts a run,
marks each service complete and closes it.

## The id

A run id is `<scope>-<UTC slot>`: `ssd` and `hdd` slot to the hour, `r2` to the
day, and the slot is the epoch rounded down before it is formatted. The id is a
pure function of the scope and the time, so two invocations in one slot name one
run and a retry resumes it. Nothing random and no pid reaches the name, which is
what makes the name safe to compute again after a crash.

```sh
/usr/libexec/run-lifecycle id hdd
```

## The lifecycle

`begin` is idempotent. It runs every declared service hook once, takes
`zfs snapshot -r tank@run-<id>`, and puts the run's hold tag on every snapshot in
the set. A second `begin` in the same slot finds the snapshot and the holds and
does neither again. A hook that fails records the service as failed and pages;
the snapshot is still taken, because the crash-consistent tree is the fallback
the design chose.

`wait` holds until every service in the run has marked itself with `complete`,
or until the run's retry window ends. The deadline is fixed when the run begins
and is never extended, so a retry loop cannot hold blocks forever. A service
that fails backs up again from the same snapshot while the window is open.

The three destroy paths are one function: success, failure and stop differ in the
outcome recorded, not in what they leave behind. Success destroys after every
service is complete. Failure destroys when a hook failed or the window expired
with a service missing. Stop destroys when the unit is stopped. Each releases
only the run's own hold tag and destroys only snapshots whose name ends in
`@run-<id>`, so another run, a pre-update snapshot or a rollback point is never
in scope.

## State

The run writes under `/var/lib/homelab/run` (root, `0700`): `state/<id>.json`
is the record, `active/<scope>` points at the run a stop should destroy, and
`last/<scope>` keeps the last id so a second `wait` reports the same verdict. The
state is a record, not the source of truth: the ZFS snapshot list is what
`destroy_run` acts on, and a missing state file does not stop it from destroying
a named run.

## What is not here

The service backup itself — the Restic snapshot, its tags, freshness and
retention — belongs to the service plane (`hosts/server/scripts/restic-backup.sh`
and `restic-verify.sh`). This program gives it the snapshot to read and the
`complete` call that closes the service's part of the run. The template still
has no `[Install]` section and no timer: a run starts only when a unit names one,
and `restic-backup@<backend>.service` is that caller.

The operator commands, including every `sudo` step, are in
`hosts/server/runbook.md` §6.4 and §6.5.
