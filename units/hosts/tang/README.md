# tang

Host unit for `smorespi`, the Raspberry Pi OS Lite shell bootstrap/config host
serving Tang on `10.0.0.193:7654` and Tailscale management over the tailnet.
`unit.toml` binds the unit to the `tang` role with machine scope. Tang has no
bootc image and no publish pipeline; it is provisioned from the rootfs, pins and
Ignition state under this unit.

## Layout

| Path | Owns |
| --- | --- |
| `unit.toml` | Unit manifest (`kind = "host"`, `scope = "machine"`, `role = "tang"`). |
| `state/pins.env` | The Fedora IoT arm64 base, the pinned raw install media URL and sha256, and the Tailscale version and arm64 sha256. |
| `state/ignition/tang.bu` | First-boot Butane/Ignition template with placeholders for the operator inputs in `state/ignition/operator/` (gitignored). |
| `state/rootfs/` | Image rootfs: Tang socket/instance drop-ins on `7654`, the two smortress allowlists, firewalld LAN/tailnet zones, hardened sshd policy, hostname, tmpfiles fragment, the root-owned `tailscaled.service`, and the standalone shell `firewall-bind` and `expected-thumbprint` helpers. |
| `tests/` | Pytest behavior suites covering ignition rendering, greenboot assertion, thumbprint, provisioning and the shell `firewall-bind` helper. |
| `runbook.md` | Operator steps: install/rebuild, key backup/restore, cutover, rollback, tailnet and staged updates. |

## Static checks

Tang is covered by the repository build check and its own tests:

```sh
uv run --locked --all-packages homelab-tooling build-check tang
uv run --locked --all-packages pytest units/hosts/tang/tests
mise run check
```

The old bootc image, module fragments, publish trigger and static `check.py`
driver are gone. No signing/verity policy artifacts ship on Tang; the static
container policy is the shared minimal default-allow file.

## Remaining shell

The unit carries no `.sh` source files. Its two runtime helpers are standalone
POSIX shell scripts, not Python shims:

| File | Reason |
| --- | --- |
| `state/rootfs/usr/libexec/firewall-bind` | executed by `firewall-tailscale.service`; waits for `tailscale0` and binds it to the `tailscale` firewalld zone with `firewall-cmd`. |
| `state/rootfs/usr/libexec/expected-thumbprint` | executed by greenboot and the runbook; derives JWK thumbprints with POSIX tools and proves the advertised signing key matches `/etc/homelab/expected-thumbprint`. |

The Pi's exact install, key restore, staged update, rollback and verification
commands are in [`runbook.md`](runbook.md).
