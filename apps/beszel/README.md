# Beszel: the observability dashboard

`beszel.pkl` is the one source for the hub's image, network, port, storage and
backup repositories. It is one component of the aggregate `apps/materia.pkl`;
`apps/render.sh` writes that aggregate to `apps/materia`, the Materia repository
the host reads over Git with `source_subpath = apps/materia`.

The hub is the first Materia component after OPDShelf. The host plane that the
image and extension must carry first is `hosts/server/runbook.md` §5.22; the
hub's live apply is §5.23.

## Local checks

```sh
mise run materia-render                 # rewrite apps/materia
apps/render.sh --check                  # what the gate runs
(cd apps && pkl test)                   # every component's facts and examples
systemd-analyze verify --recursive-errors=no \
  apps/materia/components/beszel/*.service \
  apps/materia/components/beszel/*.timer
resticprofile --config apps/materia/components/beszel/profiles.toml \
  --name beszel-ssd show
```

The backup service and timer files are staged, not enabled: the existing Restic
plane still owns backups until the resticprofile cutover. `resticprofile show`
proves the generated profiles parse; it does not contact a repository.

## State and backup

The hub's PocketBase data lives at `/var/lib/state/beszel` and is in the active
Restic plane's `beszel` unit. The generated `beszel-{ssd,hdd,r2}` profiles name
only that path. The hub runs as root with every capability dropped, so that
directory is `root:root 0750`: a uid-1000 directory at mode 0750 would make
PocketBase's SQLite open fail, which is why the storage table names the owner
explicitly. The agent's fingerprint and unix socket live on the cache root
(`/var/lib/cache/beszel-agent`, `/var/lib/cache/beszel-socket`), which is
rebuildable and excluded from every backup and snapshot.

## First boot

The hub publishes only `127.0.0.1:8090`; Tailscale Serve fronts it as
`https://dashboard.stonecat-jazz.ts.net` with `svc:dashboard`. The agent is a
second container in this component; it shares `/var/lib/cache/beszel-socket`
with the hub and reaches the hub over loopback. Its key and token come from the
secret plane, not Git. The first admin user and the smortress system row are
created in the dashboard; the runbook names the exact order.
