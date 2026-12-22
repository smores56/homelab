# server

Host unit for the `smortress` server machine.

## Layout

- `image/modules.txt` and `image/fragments/`: the host's module selection and
  host-specific Containerfile deltas. `homelab-tooling build-image server`
  renders the Containerfile into a temporary build context from the shared
  template under `units/platform/state/modules/` plus the selected module
  fragments into a temporary build context; no generated Containerfile is
  committed. Build-context staging renders the boot-plane units and container
  policy before the image build. The `python-runtime` stage builds the shared
  `homelab/python-base` runtime and the locked virtualenv from the tiny
  `units/boot-helper` package only, then copies `/usr/libexec/homelab/python`
  and `/usr/libexec/homelab/venv` into the final image so the
  `homelab.boot_helper.cli` helpers run from the pinned runtime. The final image
  installs no distribution Python, no `check*.py` module and no full
  `homelab-tooling` package.
- `state/rootfs/`: image-owned root filesystem (sshd and PAM policy, sudoers
  wiring, firewall zones, sysusers/tmpfiles, systemd drop-ins, SELinux module,
  the deploy and greenboot unit lists and the boot secrets manifest). No vault
  ciphertext or runtime secrets index ships in the image. Agent config templates
  are Materia component content under
  `units/materia/state/components/agent/templates/`; the Syncthing GUI proxy is
  `units/materia/state/components/syncthing/syncthing-gui-proxy.container`; and
  the browser runs the derived image from `units/agents/browser/image/Containerfile`.
  The host image installs no Caddy, Zellij, CJK font package or host git-core.
- `state/systemd/`: server-owned systemd units and mounts.
- `state/scripts/`: standalone POSIX shell script entry points:
  - `access-bootstrap.sh` opens SSH on wired interfaces until tailnet enrolment
  - `boot-counter.sh` installs greenboot's GRUB snippet at `/boot/grub2/custom.cfg`
  - `update-restart.sh` records the restart the update window took
- `state/rootfs/usr/libexec/ssh-agent-sock`: a thin shell shim in the rootfs
  that execs `/usr/libexec/homelab/venv/bin/python -m homelab.boot_helper.cli
  ssh-agent-sock`; the runtime logic lives in `units/boot-helper` and
  `src/homelab/server/ssh_agent_sock.py` is a source-compatibility alias.
- `state/ignition/smortress.bu`: the Butane template for the install media.
  `render-ignition` embeds the operator's age-encrypted
  `state/ignition/operator/boot-secrets` at `/var/lib/homelab/boot-secrets`
  (root-only) for first boot; the machine age identity is staged separately
  from the recovery kit and `sops-decrypt` writes only `/run/homelab/secrets`.
- `state/`: also owns the Materia controller unit
  (`systemd/materia-update.service`), whose source subpath is
  `units/materia/state`.
- `src/homelab/server/`: server Python. `check` is the static server check
  (`python3 -m homelab.server.check`, with `--root DIR` for fixture checkouts);
  it is excluded from the runtime package.
- `tests/`: pytest integration and behavior suites. The state-tree tests
  exercise the actual shell scripts and Python modules with temporary fixtures;
  the static checks cover the image, boot contract, access, secrets, egress,
  quadlets, backups, health and Ignition invariants.
- `runbook.md`: operator procedures for install, deploy, rotation, recovery
  and decommission.

## Commands

Run the server check from the repository root:

```sh
PYTHONPATH=units/hosts/server/src:units/platform/src:units/boot-helper/src:units/tooling/src \
  python3 -m homelab.server.check
```

Run the server tests through the locked workspace environment:

```sh
uv run --locked --all-packages pytest units/hosts/server/tests -q
```

The Containerfile generates the remaining `/usr/libexec/*` helpers
(`storage-layout`, `init-zpool`, `zfs-ready`, `apply-cache-quota`,
`init-data-luks`, `open-hdd`, `fix-crypttab`, `access-lockdown`,
`sops-decrypt`, `selinux-policy-converge`, `user-password` and `data-health`)
as tiny `exec /usr/libexec/homelab/venv/bin/python -m
homelab.boot_helper.cli ...` shims. `deploy-page` is the standalone shell
script from the `boot-helper-runtime` module; no tooling source tree, check
module, `PYTHONPATH` shim, baked vault or runtime secrets index is shipped.
