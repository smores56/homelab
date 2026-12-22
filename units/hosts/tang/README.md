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
| `state/rootfs/` | Image rootfs: Tang socket/instance drop-ins on `7654`, the two smortress allowlists, firewalld LAN/tailnet zones, hardened sshd policy, hostname, tmpfiles fragment, the root-owned `tailscaled.service`, and the standalone shell `firewall-bind` and `expected-thumbprint` helpers. |
| `image/modules.txt` + `image/fragments/` | module selection and host-specific Containerfile deltas, rendered by `homelab-tooling` into a temporary build context with rendered boot-plane units and signature policy (no checked-in Containerfile). The rendered image installs `tang`, the hash-pinned Tailscale tarball, state/rootfs, the rendered boot-plane units, greenboot runner/assertion, and signature policy, with no Python, uv, venv, jq or workspace tooling. |
| `src/homelab/tang/check.py` | Static check driver (`python3 -m homelab.tang.check`) for the host invariants. |
| `tests/` | Pytest behavior suites covering the checker/mutations, image/rootfs/update/policy contract, ignition rendering, greenboot assertion, thumbprint and provisioning behavior, and the shell `firewall-bind` helper. |
| `runbook.md` | Operator steps: install/rebuild, key backup/restore, cutover, rollback, tailnet and staged updates. |

## Runtime and no Python

The rendered host Containerfile has no Python runtime stage, no `uv`/venv, no
distribution `python3` or `jq`, and no workspace tooling or `homelab-boot-helper`
package. Build-context staging renders the boot-plane units, container policy and
sysext layer configuration into the context before the build, so the Fedora IoT
image receives only the rendered files. The shared `sysext-support` module adds
the verity trust anchor, signed drop-in, updater entry point and an empty layer
configuration (`layers = []`); Tang has no layers and no runtime Python, so no
sysext units are rendered or enabled. The Pi's static checks run from the
operator checkout, not in the image.

## Remaining shell

The unit carries no `.sh` source files. Its two runtime helpers are standalone
POSIX shell scripts, not Python shims:

| File | Reason |
| --- | --- |
| `state/rootfs/usr/libexec/firewall-bind` | executed by `firewall-tailscale.service`; waits for `tailscale0` and binds it to the `tailscale` firewalld zone with `firewall-cmd`. |
| `state/rootfs/usr/libexec/expected-thumbprint` | executed by greenboot and the runbook; derives JWK thumbprints with POSIX tools and proves the advertised signing key matches `/etc/homelab/expected-thumbprint`. |

## Checks and tests

```sh
PYTHONPATH=units/hosts/tang/src:units/platform/src:units/tooling/src:units/boot-helper/src python3 -m homelab.tang.check
uv run --locked --all-packages python -m homelab.tang.check
uv run --locked --all-packages pytest units/hosts/tang/tests
mise run check
```

The check prints `ok   ...` / `FAIL ...` rows and exits 0/1; pass `--root DIR`
to judge a fixture tree. It covers the arm64 base and Tailscale/media pins, the
Tang listeners and allowlists, hardened sshd, firewalld zones, tmpfiles and
hostname, ignition facts, the module selection, the rendered boot plane
(stage-only update window, tailnet join and bind unit), greenboot,
signature-policy trust, sysext-support trust with no enabled sysext units, the
Python-free runtime, build assertions and publish trigger delegation.

## Rebuilds and staged rollout

`homelab-tooling build-image tang` builds locally at the repository root; CI
publishes on `units/hosts/tang/**` changes through
`.github/workflows/publish.yml` and `publish-bootc.yml`. The image has no shared
Python runtime dependency, so its build never waits on `python-base`. It follows
`:latest`, and the rendered
`image-update.service` runs `bootc upgrade`
without `--apply` (Sunday 04:30 window, persistent, 15 minute jitter), so an
update stages and waits for a person to reboot. The Pi's exact install, key
restore, staged update, rollback and verification commands are in
[`runbook.md`](runbook.md).
