# Syncthing: the file service

`syncthing.pkl` is the one source for the sync container, the GUI host-check
container, their storage, and the staged backup profiles. It is one component of
the aggregate `apps/materia.pkl`; `apps/render.sh` writes that aggregate to
`apps/materia`, the Materia repository the host reads over Git with
`source_subpath = apps/materia`.

## Config-only first release

The static `syncthing.container` and `syncthing-hostcheck.container` payload
rows still ship for this release, and the generated containers are byte-for-byte
identical to them. The component copy shadows the static copy by unit basename;
the parity tests in `tests/syncthing-pkl.bats` hold the two copies together
until the retirement build removes the static rows and files.

The GUI proxy unit is component-owned (`syncthing-gui-proxy.service`), copied
byte-for-byte from the host unit for this release. The Caddyfile and the SELinux
label unit stay host-owned. The component installs and starts the proxy beside
the host-check so a hostcheck restart cannot leave the route disabled.

## State and backup

The vault is `/srv/files`; identity and configuration are
`/var/lib/state/syncthing/config`, and the version history is
`/var/lib/state/syncthing/versions`. Syncthing runs on the host network because
the sync protocol is not HTTP; the GUI listens only on `127.0.0.1:8384` and is
fronted by the proxy and Tailscale Serve as `svc:sync`.

The generated `syncthing-{ssd,hdd,r2}` profiles name `/srv/files` and
`/var/lib/state/syncthing`, matching the active Restic plane's `files` unit. The
generated backup units are staged, not enabled: the live `files` unit still owns
this recovery point until the resticprofile cutover, and the units stay inert
behind the `backup-cutover` sentinel.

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
  --name syncthing-ssd show
```
