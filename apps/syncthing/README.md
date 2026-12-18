# Syncthing: the file service

`syncthing.pkl` is the one source for the sync container, the GUI host-check
container, their storage, and the per-repository backup profiles. It is one component of
the aggregate `apps/materia.pkl`; `apps/render.sh` writes that aggregate to
`apps/materia`, the Materia repository the host reads over Git with
`source_subpath = apps/materia`.

## Retired static units

The static `syncthing.container`, `syncthing-hostcheck.container`, and
`syncthing-gui-proxy.service` payload rows and files are retired; the component
is the only source. The GUI proxy is component-owned. The Caddyfile and the
SELinux label unit stay host-owned. The component installs and starts the proxy
beside the host-check so a hostcheck restart cannot leave the route disabled.

## State and backup

The vault is `/srv/files`; identity and configuration are
`/var/lib/state/syncthing/config`, and the version history is
`/var/lib/state/syncthing/versions`. Syncthing runs on the host network because
the sync protocol is not HTTP; the GUI listens only on `127.0.0.1:8384` and is
fronted by the proxy and Tailscale Serve as `svc:sync`.

The generated `files-{ssd,hdd,r2}` profiles name the stable backup paths
`/raw/files` and `/state/syncthing` and carry the `unit:files` and `verified`
tags. The generated `files-backup-{ssd,hdd,r2}` services and timers are active
component resources; each takes its own ZFS snapshot around one resticprofile
run.

A restored identity must not be started as a second live Syncthing. Restore it
to a scratch path, pause the peers, and designate a primary first; the runbook's
§6.1 covers the drill.

## Local checks

```sh
mise run materia-render                 # rewrite apps/materia
apps/render.sh --check                  # what the gate runs
(cd apps && pkl test)                   # every component's facts and examples
systemd-analyze verify --recursive-errors=no \
  apps/materia/components/syncthing/*.service \
  apps/materia/components/syncthing/*.timer
resticprofile --config apps/materia/components/syncthing/profiles.toml \
  --name files-ssd show
resticprofile --dry-run --config apps/materia/components/syncthing/profiles.toml \
  --name files-ssd backup
```
