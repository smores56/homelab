# edge

Host unit for the public VPS (`smoresnet`) running the repository's signed bootc
image. It owns:

- `unit.toml` — host unit facts (`kind = "host"`, `scope = "machine"`, `role = "edge"`).
- `image/Containerfile` — the bootc image context. It derives the final image
  from the pinned edge stream tag and copies the shared Python/uv runtime layer
  and workspace venv from the published `units/python-base` image
  (`ghcr.io/smores56/homelab/python-base:latest`); the final image installs no
  distribution Python. The workspace venv is built with
  `uv sync --frozen --package homelab-edge --no-dev --no-editable` at
  `/usr/libexec/homelab/venv`; the `homelab-recovery` workspace member brings
  its pinned `cryptography` runtime dependency.
- `state/rootfs/` — image-owned boot contract: firewalld zone files, sshd
  hardening, the Caddy drop-in, greenboot ordering drop-in, recovery blob and
  the small boot entrypoint shims.
- `state/ignition/`, `state/systemd/` — Ignition inputs/document and the
  image-owned Materia controller units (`gateway-update.service`/`.timer`).
- `state/unit-paths.tsv` — every path the edge's units name and what creates it.
- `state/scripts/` — thin shell shims installed by the image.
- `src/homelab/edge/` — host runtime modules and static checks:
  - `firewall.py` — `firewall-bind`, `firewall-prejoin` and `firewall-zones`
    logic (zone installation, default zone, NetworkManager/firewalld bindings,
    pre-join ssh window).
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
PYTHONPATH=units/hosts/edge/src:units/platform/src:units/tooling/src python3 -m homelab.edge.check
```

The checker consumes the edge unit, the native Materia gateway component at
`units/materia/state/components/gateway`, platform facts/templates and tooling
paths. Its default root is `units/hosts/edge/state/rootfs` when checked out; pass
`--root DIR` to check a shipped rootfs. `--no-lint` skips the optional
`bootc container lint` row.

## Remaining shell glue

Every remaining shell file in this unit is intentionally tiny POSIX glue; no
host logic lives in shell:

- `state/rootfs/usr/libexec/firewall-bind` — systemd `ExecStart` path; execs
  `/usr/libexec/homelab/venv/bin/python -m homelab.edge.firewall bind "$@"`.
- `state/rootfs/usr/libexec/firewall-prejoin` — systemd `ExecStart` path; execs
  `/usr/libexec/homelab/venv/bin/python -m homelab.edge.firewall prejoin "$@"`.
- `state/rootfs/usr/libexec/firewall-zones` — systemd `ExecStart` path; execs
  `/usr/libexec/homelab/venv/bin/python -m homelab.edge.firewall zones "$@"`.
- `state/rootfs/usr/libexec/recovery` — systemd `ExecStart` path; execs
  `/usr/libexec/homelab/venv/bin/python -m homelab.recovery.server "$@"`.
- `state/rootfs/usr/libexec/deploy-page` — systemd `ExecStart` path for
  `deploy-page@.service`; execs
  `/usr/libexec/homelab/venv/bin/python -m homelab.tooling.cli deploy-page "$@"`.
- `state/scripts/boot-counter.sh` — installed as `/usr/libexec/boot-counter`;
  thin shim execing `homelab.tooling.cli boot-counter-install` from the venv.
- `state/scripts/update-restart.sh` — installed as `/usr/libexec/update-restart`;
  thin shim execing `homelab.tooling.cli update-restart` from the venv.

The Containerfile uses POSIX shell only for build-time package/bootc validation
and the copyparty smoke test, matching the bootc build contract; runtime host
logic is the Python modules above.
