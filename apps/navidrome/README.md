# Navidrome: the music server

`navidrome.pkl` is the one source for the music server: image, network, port,
storage and backup repositories. It is one component of the aggregate
`apps/materia.pkl`; `apps/render.sh` writes that aggregate to `apps/materia`,
the Materia repository the host reads over Git with
`source_subpath = apps/materia`.

Navidrome is the last stateless application to move from a static Quadlet. The
live cutover and the old `systemd-navidrome` bridge cleanup are
`hosts/server/runbook.md` §5.26.

## Local checks

```sh
mise run materia-render                 # rewrite apps/materia
apps/render.sh --check                  # what the gate runs
(cd apps && pkl test)                   # every component's facts and examples
systemd-analyze verify --recursive-errors=no \
  apps/materia/components/navidrome/*.service \
  apps/materia/components/navidrome/*.timer
resticprofile --config apps/materia/components/navidrome/profiles.toml \
  --name music-ssd show
resticprofile --dry-run --config apps/materia/components/navidrome/profiles.toml \
  --name music-ssd backup
```

The generated `music-backup-{ssd,hdd,r2}` services and timers are active
component resources. Each takes its own ZFS snapshot around one resticprofile
run; `resticprofile show` and the global `--dry-run` prove the generated profiles
compose and parse without contacting a repository.

## State and backup

The library at `/srv/music` is mounted read-only; the database and plugins live
at `/var/lib/state/navidrome`. The generated `music-{ssd,hdd,r2}` profiles name
the stable backup paths `/raw/music` and `/state/navidrome` and carry the
`unit:music` and `verified` tags. The transcode and artwork caches are tmpfs, so
a snapshot holds only the database and its plugins.

The server runs as `1000:1000` with `ND_ENFORCENONROOTUSER=true`: the image
would otherwise run as root, and a dropped `User=` must fail instead of writing
root-owned files into a uid-1000 dataset.

## Network

The server talks to no other container, so it gets its own bridge with
`NetworkDeleteOnStop=true`. The old static network set no `NetworkName`, so its
bridge was `systemd-navidrome`; the generated file names it `navidrome`. The
first apply removes the old consumer and bridge explicitly, then the generated
files own both. The only reachable surface is `127.0.0.1:4533`, fronted by
Tailscale Serve as `svc:navidrome`.
