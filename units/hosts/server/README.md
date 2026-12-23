# server

Host unit for the `smortress` server machine.

## Layout

- `image/Containerfile`: committed static bootc Containerfile deriving from
  upstream `ghcr.io/ublue-os/ucore-minimal:stable` (with the server-only
  NVIDIA packaging proof and documented `ucore-minimal:stable-nvidia` fallback).
  Its `python-runtime` stage builds the pinned Python runtime and the tiny
  `homelab-boot-helper` venv inline from upstream uv and Debian and copies only
  `/usr/libexec/homelab/python` and `/usr/libexec/homelab/venv` into the final
  image. A discarded `validate` stage copies the workspace tooling and runs
  `homelab-tooling build-check server` plus `bootc container lint`. The final
  image ships no tooling, check modules, full workspace venv or custom python
  base image.
- `state/rootfs/`: image-owned root filesystem (sshd and PAM policy, sudoers
  wiring, firewall zones, sysusers/tmpfiles, systemd drop-ins, SELinux module,
  the deploy and greenboot unit lists and the boot secrets manifest). No vault
  ciphertext or runtime secrets index ships in the image. Agent config templates
  are Materia component content under
  `units/materia/state/components/agent/templates/`. The Syncthing container and
  declarative config template are under
  `units/materia/state/components/syncthing/` (GUI loopback only, no proxy).
- `state/systemd/`: server-owned systemd units and mounts, copied directly into
  the image.
- `state/scripts/`: standalone POSIX shell script entry points:
  - `access-bootstrap.sh` opens SSH on wired interfaces until tailnet enrolment
  - `boot-counter.sh` installs greenboot's GRUB snippet at `/boot/grub2/custom.cfg`
  - `update-restart.sh` records the restart the update window took
- `state/rootfs/usr/libexec/ssh-agent-sock`: a thin shell shim in the rootfs
  that execs `/usr/libexec/homelab/venv/bin/python -m homelab.boot_helper.cli
  ssh-agent-sock`; the runtime logic lives in `units/boot-helper`.
- `state/ignition/smortress.bu`: the Butane template for the install media.
  `render-ignition` embeds the operator's age-encrypted
  `state/ignition/operator/boot-secrets` at `/var/lib/homelab/boot-secrets`
  (root-only) for first boot; the machine age identity is staged separately
  from the recovery kit and `sops-decrypt` writes only `/run/homelab/secrets`.
- `state/`: also owns the Materia controller unit
  (`systemd/materia-update.service`), whose source subpath is
  `units/materia/state`.
- `src/homelab/server/ssh_agent_sock.py`: source-compatibility alias to the
  boot-helper runtime module.
- `tests/`: pytest integration and behavior suites over the committed
  Containerfile, boot contract, secrets, egress, quadlets, backups, health and
  Ignition invariants.
- `runbook.md`: operator procedures for install, deploy, rotation, recovery
  and decommission.

## Commands

Run the build check for this host from the repository root:

```sh
uv run --locked --all-packages homelab-tooling build-check server
```

Run the server tests through the locked workspace environment:

```sh
uv run --locked --all-packages pytest units/hosts/server/tests -q
```

The Containerfile generates the `/usr/libexec/*` helpers (`storage-layout`,
`init-zpool`, `zfs-ready`, `apply-cache-quota`, `init-data-luks`, `open-hdd`,
`fix-crypttab`, `access-lockdown`, `sops-decrypt`, `selinux-policy-converge`,
`user-password` and `data-health`) as tiny shims over
`homelab.boot_helper.cli`. `deploy-page` is a standalone shell script under
`units/platform/state/scripts/`; no tooling source tree, check module,
`PYTHONPATH` shim, baked vault or runtime secrets index is shipped.
