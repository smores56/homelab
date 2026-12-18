# OPDShelf: the Pkl/Materia pilot

`opdshelf.pkl` is the one source for the catalog's image, network, port,
storage, secret, and backup repositories. It is one component of the aggregate
`apps/materia.pkl`; `apps/render.sh` writes that aggregate to `apps/materia`
(from the repository root), the Materia repository the host reads over Git with
`source_subpath = apps/materia`.

The generated tree is committed because the host has no Pkl. A change is not
applied until the Pkl, the rendered tree, and the commit are together; the gate
runs `apps/render.sh --check` so a hand edit or a forgotten render fails.

## Local checks

```sh
mise run materia-render                 # rewrite apps/materia
apps/render.sh --check                  # what the gate runs
(cd apps && pkl test)                   # every component's facts and examples
systemd-analyze verify --recursive-errors=no \
  apps/materia/components/opdshelf/*.service \
  apps/materia/components/opdshelf/*.timer
resticprofile --config apps/materia/components/opdshelf/profiles.toml \
  --name books-ssd show
resticprofile --dry-run --config apps/materia/components/opdshelf/profiles.toml \
  --name books-ssd backup
```

The generated `books-backup-{ssd,hdd,r2}` services and timers are active
component resources. Each takes its own ZFS snapshot around one resticprofile
run; `resticprofile show` and the global `--dry-run` prove the generated profiles
compose and parse without contacting a repository.

## One-time cutover

The controller is the image's, so the first deployment lands with an ordinary
image update. After that, application and network changes are a merge and a
`materia update`; no bootc or extension build is involved.

```sh
sudo systemctl status materia-update.timer
sudo systemctl start materia-update.service
sudo journalctl -u materia-update.service -b --no-pager
sudo systemctl status opdshelf.service opdshelf-network.service
```

Materia clones this repository into `/var/lib/materia/source`, reads
`apps/materia/MANIFEST.toml`, and installs the component under
`/etc/containers/systemd/opdshelf/`. The extension's static
`opdshelf.container`, `opdshelf.network`, and their payload rows are retired, so
that directory is the only source; removing the component cannot re-expose an
old `/usr` copy.

The extension's old network predated `NetworkDeleteOnStop`, so the first apply
removed the old consumer and bridge explicitly. That bridge was
`systemd-opdshelf` because the extension's `.network` set no `NetworkName`;
the generated file names it `opdshelf`. The generated files own both from then
on, and a change to the network takes the recreate path.

```sh
sudo systemctl stop opdshelf.service opdshelf-network.service
sudo podman rm -f opdshelf
sudo podman network rm systemd-opdshelf
# Images before StateDirectory/ConfigurationDirectory need both directories.
sudo install -d -m 0700 /var/lib/materia /etc/materia
sudo install -d -m 0755 /etc/containers/systemd
# :stable is Materia v0.8.3, which validates source_subpath before it clones.
# Seed the source cache once; the controller updates this clone on every run.
# Drop this when the pinned image contains the upstream subpath fix.
sudo git clone --branch main https://github.com/smores56/homelab /var/lib/materia/source
sudo systemctl start materia-update.service
```

The host key in the repository manifest (`[Hosts.smortress]`) must match
Materia's hostname. The unit takes that from the host (`HostName=%q`); if the
host's static hostname ever differs, the manifest is the side to change.

## Network recreate proof

Run this before changing the real network. It creates a scratch network under
`/run`, proves the stop deletes it, and leaves the real network alone.

```sh
sudo install -d /run/containers/systemd
sudo tee /run/containers/systemd/materia-scratch.network >/dev/null <<'EOF'
[Unit]
Description=Scratch network recreate proof

[Network]
NetworkName=materia-scratch
NetworkDeleteOnStop=true
Options=mtu=1400
EOF
sudo systemctl daemon-reload
sudo systemctl start materia-scratch-network.service
sudo podman network inspect materia-scratch --format '{{.Options.mtu}}'   # 1400
sudo systemctl stop materia-scratch-network.service
sudo podman network exists materia-scratch                               # must fail
sudo rm /run/containers/systemd/materia-scratch.network
sudo systemctl daemon-reload
```

Then make the real change: edit `networkMtu` in `opdshelf.pkl`, run
`mise run materia-render`, commit, merge, and start `materia-update.service`.
The component manifest restarts `opdshelf-network.service` when the network
resource changes; its `NetworkDeleteOnStop=true` deletes the bridge, and the
next start recreates it. The container's `Requires=`/`After=` and its
`RestartedBy` entry order the container behind the new bridge.

```sh
sudo podman network inspect opdshelf --format '{{.Options.mtu}}'
sudo systemctl is-active immich-server.service navidrome.service   # unrelated
```

Record the before/after of `podman network inspect`, the container's
`StartedAt`, and the unrelated services' active state. A successful
`materia update` is not the proof; the inspected options and the untouched
unrelated units are.

## Rollback

`MATERIA_ROLLBACK__KIND=service` is set in the unit. If a service Materia
changed enters `failed`, or the final state differs from the plan, Materia
checks out the previous source revision from `/var/lib/materia/source` and
re-applies it. The journal names both revisions.

For a bad commit that still reports healthy, revert it in Git, merge, and start
the unit again:

```sh
git revert <commit>
git push
sudo systemctl start materia-update.service
```

Do not delete `/var/lib/materia/source`: it holds the revision that rollback
returns to.

## What this pilot does not do

- The backup profiles are generated here, but live backup, restore and ZFS
  snapshot-hook proofs belong to `operator-runtime-validation`; the local checks
  only show and dry-run the rendered profiles.
- It did not remove the OPDShelf rows from `hosts/server/sysext/payload.tsv`
  itself; the stateless-app task retired them with the static Quadlets, so the
  component is the only source.
- It does not migrate another application by itself. The aggregate and shared
  schema are the test: a second component adds one model and one aggregate
  entry, never a renderer beside them.
