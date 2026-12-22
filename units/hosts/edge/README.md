# edge

Host unit for the public VPS (`smoresnet`) running the repository's signed bootc
image. It owns:

- `unit.toml` — host unit facts (`kind = "host"`, `scope = "machine"`, `role = "edge"`).
- `image/modules.txt` and `image/fragments/` — the edge's module selection and
  host-specific Containerfile deltas. `homelab-tooling render-host edge` or
  `build-image edge` renders the shared template and selected module fragments
  into the temporary build context at build time along with the rendered
  boot-plane units and container policy; no Containerfile is checked in. It
  derives the final image from the pinned edge stream tag and copies the shared
  Python/uv runtime layer from the published `units/python-base` image
  (`ghcr.io/smores56/homelab/python-base:latest`); the final image installs no
  distribution Python. The venv is built with `uv sync --frozen --package
  homelab-boot-helper --no-dev --no-editable` at `/usr/libexec/homelab/venv`, so
  it contains only the tiny `homelab-boot-helper` runtime and its pinned
  closure — never the recovery package, `cryptography`, the edge package or its
  checks, and never full `homelab-tooling`.
- `state/rootfs/` — image-owned boot contract: firewalld zone files, sshd
  hardening, greenboot ordering drop-in, tmpfiles directories and the small
  boot entrypoint shims. Caddy and recovery are Materia gateway Quadlets, not
  image files.
- `state/ignition/`, `state/systemd/` — Ignition inputs/document and the
  image-owned Materia controller units (`gateway-update.service`/`.timer`).
- `state/unit-paths.tsv` — every path the edge's units name and what creates it.
- `state/scripts/` — thin shell shims installed by the image.
- `src/homelab/edge/` — host checks and source-compatibility aliases:
  - `firewall.py` — compatibility alias to `homelab.boot_helper.firewall`, whose
    runtime owns `firewall-bind`, `firewall-prejoin` and `firewall-zones` logic.
  - `unit_paths.py` — unit-path table checker.
  - `check.py` — static source/invariant checker, runnable with
    `python3 -m homelab.edge.check` (stdlib-only; `--root DIR`, `--lint`/`--no-lint`).
- `tests/` — hermetic behavior pytest suites for boot, secrets/bootstrap,
  Caddy apply, health, image checks, triggers, firewall runtime modules and
  shims.
- `runbook.md` — operator procedures for rendering Ignition, installing,
  bootstrapping, releasing, rolling out and verifying the edge.

## Checks and tests

```sh
uv run --locked --all-packages pytest units/hosts/edge/tests
uv run --locked --all-packages python -m homelab.edge.check
# Without uv (CI system Python; stdlib-only checker):
PYTHONPATH=units/hosts/edge/src:units/platform/src:units/boot-helper/src:units/tooling/src python3 -m homelab.edge.check
```

The checker consumes the edge unit, the native Materia gateway component at
`units/materia/state/components/gateway`, platform facts/templates and tooling
paths. Its default root is `units/hosts/edge/state/rootfs` when checked out; pass
`--root DIR` to check a shipped rootfs. `--no-lint` skips the optional
`bootc container lint` row.

## Remaining shell glue

The small runtime shell files in this unit are POSIX scripts; the Python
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
the signed recovery image Containerfile at `units/recovery/image/Containerfile`.
