# server

Host source for the `smortress` server.

## Layout

- `host.toml`: role and hostname metadata (`role = "server"`, `hostname = "smortress"`).
- `image/Containerfile`: committed static bootc Containerfile deriving from
  upstream `ghcr.io/ublue-os/ucore-minimal:stable` (server-only NVIDIA
  packaging proof with documented `ucore-minimal:stable-nvidia` fallback). A
  `python-runtime` stage builds pinned Python and the tiny
  `homelab-boot` venv inline from upstream uv and Debian and copies only
  `/usr/libexec/homelab/python` and `/usr/libexec/homelab/venv` into the final
  image. A discarded `validate` stage copies the workspace and runs
  `homelab-control build-check server` plus `bootc container lint`. The final
  image ships no control tooling, check modules or full workspace venv.
- `boot/rootfs/`: image-owned root files (sshd and PAM policy, sudoers wiring,
  firewall zones, minimal tmpfiles, systemd drop-ins, SELinux module, deploy
  and greenboot unit lists, boot secrets manifest). No vault ciphertext or
  runtime secrets index ships. Agent config templates are Materia component
  content under `components/agent/resources/templates/`.
- `boot/systemd/`: server-owned systemd units and mounts copied into the
  image, including `materia-update.service`, which reads branch `state` at its root.
- `boot/scripts/`: standalone POSIX shell entry points:
  - `boot-counter.sh` installs greenboot's GRUB snippet at `/boot/grub2/custom.cfg`
  - `update-restart.sh` records the restart the update window took
- `boot/ignition/smortress.bu`: Butane template for the install media.
  `render-ignition` embeds the operator's age-encrypted
  `boot/ignition/operator/boot-secrets` at `/var/lib/homelab/boot-secrets`.
  The machine age identity is staged separately from the recovery kit;
  `sops-decrypt` writes only `/run/homelab/secrets`.
- `tests/`: pytest suites over the Containerfile, boot contract, secrets,
  egress, Quadlets, backups, health, Ignition and agent contracts.
- `runbook.md`: operator procedures for install, secrets, rotation, deploy,
  applications, recovery, access and decommission.

## Boot and storage contract

- `tmpfiles.d/homelab.conf` creates only `/var/lib/homelab` (`0711`) and labels
  `/var/lib/materia/scripts`; there is no server sysctl or watchdog drop-in.
- Data LUKS is p5 opened by `init-data-luks` from a root-only `/etc/luks/data`
  keyfile plus the offline recovery passphrase. Backup SSD/HDD are plain ext4
  mounts.
- `image-update.timer` runs at 03:00 local with `bootc upgrade --apply
  --soft-reboot=auto`; kernel or boot-contract changes stay staged for an
  operator reboot. `podman-auto-update.timer` runs every 15 minutes on every
  bootc host.

## Commands

```sh
uv run --locked --all-packages homelab-control build-check server
uv run --locked --all-packages pytest hosts/server/tests -q
```

The image generates `/usr/libexec/*` helpers as tiny
`exec /usr/libexec/homelab/venv/bin/python -m homelab.boot.cli ...`
shims. `deploy-page` is the standalone shell script under
`hosts/shared/scripts/deploy-page`; no tooling source tree, check
module, `PYTHONPATH` shim, baked vault or runtime secrets index is shipped.
