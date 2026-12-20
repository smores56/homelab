# tang

Host unit for `smorespi`, the arm64 Fedora IoT image serving Tang on
`10.0.0.193:7654` and Tailscale management over the tailnet. `unit.toml` binds
the unit to the `tang` role with machine scope.

## Layout

| Path | Owns |
| --- | --- |
| `unit.toml` | Unit manifest (`kind = "host"`, `scope = "machine"`, `role = "tang"`). |
| `state/pins.env` | The Fedora IoT arm64 base, the pinned raw install media URL and sha256, and the Tailscale version and arm64 sha256. |
| `state/ignition/tang.bu` | First-boot Butane/Ignition template with placeholders for the operator inputs in `state/ignition/operator/` (gitignored). |
| `state/rootfs/` | Image rootfs: Tang socket/instance drop-ins on `7654`, the two smortress allowlists, firewalld LAN/tailnet zones, hardened sshd policy, hostname, tmpfiles fragment, the root-owned `tailscaled.service` and the `firewall-bind` shim. |
| `image/Containerfile` | Fedora IoT bootc image definition: `tang`, the hash-pinned Tailscale tarball, state/rootfs, shared Python runtime and venv, rendered boot-plane units, greenboot runner/assertion, and signature policy. |
| `src/homelab/tang/check.py` | Static check driver (`python3 -m homelab.tang.check`) for the host invariants. |
| `src/homelab/tang/firewall_bind.py` | Runtime helper binding `tailscale0` to the `tailscale` firewalld zone. |
| `tests/` | Pytest behavior suites covering the checker/mutations, image/rootfs/update/policy contract, ignition rendering, greenboot assertion, thumbprint and provisioning behavior, and `firewall_bind`. |
| `runbook.md` | Operator steps: install/rebuild, key backup/restore, cutover, rollback, tailnet and staged updates. |

## Runtime and Python base

`image/Containerfile` consumes the shared `units/python-base` image in a
`python-runtime` stage (`ARG PYTHON_BASE_IMAGE`, default
`ghcr.io/smores56/homelab/python-base:latest`) and builds the workspace venv with
`uv sync --frozen --package homelab-tang --no-dev --no-editable` at
`/usr/libexec/homelab/venv`. The final Fedora image copies `/usr/libexec/homelab/python`
and that venv and puts them on `PATH`; it does not install a distribution
`python3` or `jq`. Build validation and the tang shims invoke the installed venv
Python.

## Remaining shell

The unit carries no `.sh` source files. The only shell is thin POSIX boot glue:

| File | Reason |
| --- | --- |
| `state/rootfs/usr/libexec/firewall-bind` | Tiny `/bin/sh` shim executed by `firewall-tailscale.service`; `exec`s `/usr/libexec/homelab/venv/bin/python -m homelab.tang.firewall_bind "$@"` after `/usr` is mounted. All wait and firewall logic lives in Python. |
| `/usr/libexec/expected-thumbprint` (generated in `image/Containerfile`) | One-line `/bin/sh` shim to the installed venv's `homelab.tooling.cli expected-thumbprint`; the stable path is named by the runbook and greenboot. |

All other build and validation steps use the installed venv Python inside the
Containerfile.

## Checks and tests

```sh
PYTHONPATH=units/hosts/tang/src:units/platform/src:units/tooling/src python3 -m homelab.tang.check
uv run --locked --all-packages python -m homelab.tang.check
uv run --locked --all-packages pytest units/hosts/tang/tests
mise run check
```

The check prints `ok   ...` / `FAIL ...` rows and exits 0/1; pass `--root DIR`
to judge a fixture tree. It covers the arm64 base and Tailscale/media pins, the
Tang listeners and allowlists, hardened sshd, firewalld zones, tmpfiles and
hostname, ignition facts, the rendered boot plane (stage-only update window,
tailnet join and bind unit), greenboot, signature-policy trust, shared
python-base/venv consumption, build assertions and publish trigger delegation.

## Rebuilds and staged rollout

`homelab-tooling build-image tang` builds locally at the repository root; CI
publishes on `units/hosts/tang/**` changes through
`.github/workflows/publish-tang-image.yml` and `publish-bootc.yml`. Publish the
shared `units/python-base` image first when its runtime changes. The image
follows `:latest`, and the rendered `image-update.service` runs `bootc upgrade`
without `--apply` (Sunday 04:30 window, persistent, 15 minute jitter), so an
update stages and waits for a person to reboot. The Pi's exact install, key
restore, staged update, rollback and verification commands are in
[`runbook.md`](runbook.md).
