# Immich: the photo stack

`immich.pkl` is the one source for the API, PostgreSQL, Valkey, the
machine-learning worker, their shared network, and the staged backup profiles.
It is one component of the aggregate `apps/materia.pkl`; `apps/render.sh` writes
that aggregate to `apps/materia`, the Materia repository the host reads over Git
with `source_subpath = apps/materia`.

## Retired static units

The static `immich-{server,postgres,valkey,machine-learning}.container` and
`immich.network` payload rows and unit files are retired; the component is the
only source. Materia installs it at `/etc/containers/systemd/immich/`, and the
tests refuse to let a static row return.

The database dump units (`immich-dump.service` and `.timer`) and the
`immich-dump` script stay host-owned on purpose. Their
`Requires=immich-postgres.service` resolves to the generated service of the
same name. `agent-media` stays a second consumer of `immich.network`.

## State and backup

The library is `/srv/photos`; PostgreSQL data is
`/var/lib/state/immich/postgres`; the logical dump is under
`/var/lib/state/immich/dumps`; the Valkey and model caches are under
`/var/lib/cache/immich` and are never recovery points. The generated
`immich-{ssd,hdd,r2}` profiles name `/srv/photos` and `/var/lib/state/immich`,
matching the active Restic plane's `photos` unit. The generated backup units are
staged, not enabled: the live `photos` unit still owns this recovery point until
the resticprofile cutover, and the units stay inert behind the `backup-cutover`
sentinel.

## Network

All four containers join `immich.network`. The network deliberately sets no
`NetworkName`, so the bridge stays `systemd-immich`; `agent-media` is a second
consumer of that network and a rename would strand it. Do not add
`NetworkDeleteOnStop` without a multi-consumer audit.

## Local checks

```sh
mise run materia-render                 # rewrite apps/materia
apps/render.sh --check                  # what the gate runs
(cd apps && pkl test)                   # every component's facts and examples
systemd-analyze verify --recursive-errors=no \
  apps/materia/components/immich/immich-backup-*.service \
  apps/materia/components/immich/*.timer
resticprofile --config apps/materia/components/immich/profiles.toml \
  --name immich-ssd show
```
