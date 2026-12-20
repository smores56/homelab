# server

Host unit for the `smortress` server machine.

## Layout

- `image/Containerfile`: derived uCore bootc image. It builds the shared
  `homelab/python-base` runtime and the locked workspace virtualenv in a
  `python-runtime` stage, then copies `/usr/libexec/homelab/python` and
  `/usr/libexec/homelab/venv` into the final image so `python3` and every
  `homelab.tooling.cli` helper run from the pinned runtime. No distribution
  Python is installed.
- `state/rootfs/`: image-owned root filesystem (sshd and PAM policy, sudoers
  wiring, firewall zones, sysusers/tmpfiles, systemd drop-ins, agent config
  templates, SELinux module, the deploy and greenboot unit lists and the boot
  secrets manifest).
- `state/systemd/`: server-owned systemd units and mounts.
- `state/scripts/`: server script entry points. The behavior lives in the
  pinned Python workspace packages; each file is only a `#!/bin/sh` exec shim:
  - `access-bootstrap.sh` execs
    `/usr/libexec/homelab/venv/bin/python -m homelab.tooling.cli access-bootstrap`
  - `boot-counter.sh` execs
    `/usr/libexec/homelab/venv/bin/python -m homelab.tooling.cli boot-counter-install`
  - `update-restart.sh` execs
    `/usr/libexec/homelab/venv/bin/python -m homelab.tooling.cli update-restart`
- `state/rootfs/usr/libexec/ssh-agent-sock`: the one runtime helper kept as a
  thin shell shim in the rootfs. It execs
  `/usr/libexec/homelab/venv/bin/python -m homelab.server.ssh_agent_sock`, whose
  `publish()` and `main()` live in
  `src/homelab/server/ssh_agent_sock.py`.
- `state/ignition/smortress.bu`: the Butane template for the install media.
- `state/`: also owns the Materia controller unit
  (`systemd/materia-update.service`), whose source subpath is
  `units/materia/state`.
- `src/homelab/server/`: server Python. `ssh_agent_sock` is the forwarded-agent
  publisher; `check` is the static server check (`python3 -m
  homelab.server.check`, with `--root DIR` for fixture checkouts).
- `tests/`: pytest integration and behavior suites. The state-tree tests
  exercise the actual shell scripts and Python modules with temporary fixtures;
  the static checks cover the image, boot contract, access, secrets, egress,
  quadlets, backups, health and Ignition invariants.
- `runbook.md`: operator procedures for install, deploy, rotation, recovery
  and decommission.

## Commands

Run the server check from the repository root:

```sh
PYTHONPATH=units/hosts/server/src:units/platform/src:units/tooling/src \
  python3 -m homelab.server.check
```

Run the server tests through the locked workspace environment:

```sh
uv run --locked --all-packages pytest units/hosts/server/tests -q
```

The Containerfile generates the remaining `/usr/libexec/*` tooling helpers
(`storage-layout`, `init-zpool`, `zfs-ready`, `apply-cache-quota`,
`init-data-luks`, `open-hdd`, `fix-crypttab`, `access-lockdown`,
`secrets-seed`, `sops-decrypt`, `selinux-policy-converge`, `user-password`,
`deploy-page`, `data-health` and `secrets-index`) as tiny `exec
/usr/libexec/homelab/venv/bin/python -m homelab.tooling.cli ...` shims; no
standalone source copies or `PYTHONPATH` shims are shipped.
