# Beszel: the observability dashboard

`beszel.pkl` is the one source for the hub and agent: images, network, port,
storage, devices and backup repositories. It is one component of the aggregate
`apps/materia.pkl`; `apps/render.sh` writes that aggregate to `apps/materia`,
the Materia repository the host reads over Git with
`source_subpath = apps/materia`.

The hub is the first Materia component after OPDShelf. The host plane that the
image and extension must carry first is `hosts/server/runbook.md` §5.22; the
hub's live apply is §5.23, the agent's secrets and staged start are §5.24, and
its enablement is §5.25.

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
resticprofile --dry-run --config apps/materia/components/beszel/profiles.toml \
  --name beszel-ssd backup
```

The generated `beszel-backup-{ssd,hdd,r2}` services and timers are active
component resources. Each takes its own ZFS snapshot around one resticprofile
run; `resticprofile show` and the global `--dry-run` prove the generated profiles
compose and parse without contacting a repository.

## State and backup

The hub's PocketBase data lives at `/var/lib/state/beszel`, exposed in backups at
`/state/beszel`. The generated `beszel-{ssd,hdd,r2}` profiles name only that
stable path and carry the `unit:beszel` and `verified` tags. The hub runs as root with every capability dropped, so that
directory is `root:root 0750`: a uid-1000 directory at mode 0750 would make
PocketBase's SQLite open fail, which is why the storage table names the owner
explicitly. The agent's fingerprint and unix socket live on the cache root
(`/var/lib/cache/beszel-agent`, `/var/lib/cache/beszel-socket`), which is
rebuildable and excluded from every backup and snapshot.

## The agent

The agent is rootful only because its measurements need it: the Alpine image
carries `smartctl` and the ZFS tools, host networking gives the interface
counters, the rootful Podman socket gives the container stats, and `/dev/zfs`
plus the NVMe controller and namespace give the pool and SMART data. The host's
system D-Bus socket is mounted read-only and `SERVICE_PATTERNS=*.service` makes
the agent report systemd unit health, including `nativelink-cas.service`,
`nativelink-scheduler.service` and `nativelink-worker.service`. A read-only,
relabelled bind of
`/var/lib/restic/ssd/nativelink` at `/extra-filesystems/nativelink` puts the
NativeLink cache filesystem on the Samsung 970 SSD in the disk charts; the
sibling Restic repository is not mounted. The one SELinux exception is
deliberate: `container_runtime_t` is what lets the agent connect to the
runtime's own socket; the image's `homelab.cil` adds the single
`container_t -> container_runtime_t` `connectto` allow the hub needs. The agent
runs at MCS `s0` so the hub's categories dominate the socket, and the socket
mount is not relabelled.

The key and token are minted in the hub and arrive as root-owned Podman secret
mounts. The agent reads them through `KEY_FILE` and `TOKEN_FILE`, so neither is
an environment value. It listens on `/beszel_socket/beszel.sock`, the directory
it shares with the hub.

The unit joins the component manifest only after §5.24's manual start proves
the key and token; from then on Materia starts it with the hub, and the
`RestartedBy` row restarts it when its container file changes.

## First boot

The hub publishes only `127.0.0.1:8090`; Tailscale Serve fronts it as
`https://dashboard.stonecat-jazz.ts.net` with `svc:dashboard`. The first admin
user and the smortress system row are created in the dashboard; the runbook
names the exact order.
