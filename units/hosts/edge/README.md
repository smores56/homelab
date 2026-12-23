# edge

Host unit for the public VPS (`smoresnet`). It owns:

- `unit.toml` — host unit facts (`kind = "host"`, `scope = "machine"`, `role = "edge"`).
- `image/Containerfile` — committed static bootc Containerfile deriving from
  upstream `ghcr.io/ublue-os/ucore-minimal:stable` and building the tiny
  `homelab-boot-helper` venv inline from pinned upstream uv and Debian stages.
  The final image installs no distribution Python, tooling or check modules. A
  discarded `validate` stage runs `homelab-tooling build-check edge` and
  `bootc container lint`. No renderer or host fragment tree exists.
- `state/rootfs/` — image-owned boot contract: firewalld zone files, sshd
  hardening, greenboot ordering drop-in, tmpfiles directories and boot
  entrypoint shims. Caddy and recovery are Materia gateway Quadlets.
- `state/ignition/`, `state/systemd/` — Ignition inputs/document and
  image-owned Materia controller units (`gateway-update.service`/`.timer`).
- `state/unit-paths.tsv` — every path the edge's units name and what creates it.
- `state/scripts/` — thin shell shims installed by the image.
- `src/homelab/edge/` — compatibility aliases and path checker:
  - `firewall.py` — compatibility alias to `homelab.boot_helper.firewall`, whose
    runtime owns `firewall-bind`, `firewall-prejoin` and `firewall-zones` logic.
  - `unit_paths.py` — unit-path table checker.
- `tests/` — pytest suites for boot, secrets/bootstrap, Caddy apply, health,
  triggers, firewall runtime modules and shims.
- `runbook.md` — operator procedures for rendering Ignition, installing,
  bootstrapping, releasing, rolling out and verifying the edge.

## Checks and tests

```sh
uv run --locked --all-packages homelab-tooling build-check edge
uv run --locked --all-packages pytest units/hosts/edge/tests
```

## Thread runtime shell files

The small runtime shell files are POSIX scripts; the Python-backed helpers exec
the tiny boot-helper venv and the rest are standalone shell:

- `state/rootfs/usr/libexec/firewall-bind` — execs
  `/usr/libexec/homelab/venv/bin/python -m homelab.boot_helper.cli firewall bind "$@"`.
- `state/rootfs/usr/libexec/firewall-prejoin` — execs
  `homelab.boot_helper.cli firewall prejoin "$@"`.
- `state/rootfs/usr/libexec/firewall-zones` — execs
  `homelab.boot_helper.cli firewall zones "$@"`.
- `state/rootfs/usr/libexec/deploy-page` — standalone POSIX shell script for
  `deploy-page@.service`; reads the deploy ping document and reports through
  curl without Python.
- `state/scripts/boot-counter.sh` — installed as `/usr/libexec/boot-counter`;
  installs greenboot's GRUB snippet.
- `state/scripts/update-restart.sh` — installed as `/usr/libexec/update-restart`;
  records the update window's restart.

The Containerfile uses POSIX shell for build-time package/bootc validation. The
recovery/copyparty smoke test lives in `units/recovery/image/Containerfile`.
