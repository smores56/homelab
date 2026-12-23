# edge

Host unit for the public VPS (`smoresnet`). It owns:

- `unit.toml` — host unit facts (`kind = "host"`, `scope = "machine"`, `role = "edge"`).
- `image/Containerfile` — the committed static bootc Containerfile. It derives
  from upstream `ghcr.io/ublue-os/ucore-minimal:stable` and builds the tiny
  `homelab-boot-helper` venv inline from pinned upstream uv and Debian stages;
  the final image installs no distribution Python, tooling or check modules. A
  discarded `validate` stage runs `homelab-tooling build-check edge` and
  `bootc container lint`. There is no module renderer or host fragment tree.
- `state/rootfs/` — image-owned boot contract: firewalld zone files, sshd
  hardening, greenboot ordering drop-in, tmpfiles directories and the small
  boot entrypoint shims. Caddy and recovery are Materia gateway Quadlets, not
  image files.
- `state/ignition/`, `state/systemd/` — Ignition inputs/document and the
  image-owned Materia controller units (`gateway-update.service`/`.timer`).
- `state/unit-paths.tsv` — every path the edge's units name and what creates it.
- `state/scripts/` — thin shell shims installed by the image.
- `src/homelab/edge/` — host source-compatibility aliases and path checker:
  - `firewall.py` — compatibility alias to `homelab.boot_helper.firewall`, whose
    runtime owns `firewall-bind`, `firewall-prejoin` and `firewall-zones` logic.
  - `unit_paths.py` — unit-path table checker.
- `tests/` — hermetic behavior pytest suites for boot, secrets/bootstrap,
  Caddy apply, health, triggers, firewall runtime modules and shims.
- `runbook.md` — operator procedures for rendering Ignition, installing,
  bootstrapping, releasing, rolling out and verifying the edge.

## Checks and tests

```sh
uv run --locked --all-packages homelab-tooling build-check edge
uv run --locked --all-packages pytest units/hosts/edge/tests
```

## Remaining shell glue

The small runtime shell files in this unit are POSIX scripts; the Python-backed
helpers exec the tiny boot-helper venv and the rest are standalone shell:

- `state/rootfs/usr/libexec/firewall-bind` — systemd `ExecStart` path; execs
  `/usr/libexec/homelab/venv/bin/python -m homelab.boot_helper.cli firewall bind "$@"`.
- `state/rootfs/usr/libexec/firewall-prejoin` — systemd `ExecStart` path; execs
  `/usr/libexec/homelab/venv/bin/python -m homelab.boot_helper.cli firewall prejoin "$@"`.
- `state/rootfs/usr/libexec/firewall-zones` — systemd `ExecStart` path; execs
  `/usr/libexec/homelab/venv/bin/python -m homelab.boot_helper.cli firewall zones "$@"`.
- `state/rootfs/usr/libexec/deploy-page` — standalone POSIX shell script for
  `deploy-page@.service`; reads the deploy ping document and reports through
  curl without Python.
- `state/scripts/boot-counter.sh` — installed as `/usr/libexec/boot-counter`;
  standalone POSIX shell script installing greenboot's GRUB snippet.
- `state/scripts/update-restart.sh` — installed as `/usr/libexec/update-restart`;
  standalone POSIX shell script recording the update window's restart.

The Containerfile uses POSIX shell for build-time package/bootc validation,
matching the bootc build contract. The recovery/copyparty smoke test lives in
the recovery image Containerfile at `units/recovery/image/Containerfile`.
