# tang

Host unit for `smorespi`, the LAN-only Tang server on a fresh 64-bit
Raspberry Pi OS Lite install at `10.0.0.193`. `unit.toml` binds the unit to
the `tang` role with machine scope. There is no custom bootc image, image
publish lane or boot-time Ignition: the declarative Pi OS state is the shell
bootstrap and its static config files, applied after the first console boot.

## Layout

| Path | Owns |
| --- | --- |
| `unit.toml` | Unit manifest (`kind = "host"`, `scope = "machine"`, `role = "tang"`). |
| `state/scripts/bootstrap.sh` | Root bootstrap fetched by `curl` from raw GitHub: installs `tang`, `nftables`, `unattended-upgrades`, `tailscale` and `openssh-server`; writes the config files; configures hostname, Ethernet, nftables, sshd and services; restores or generates the Tang key set once. |
| `state/scripts/check.sh` | Static checks for the bootstrap/config contract and the removed bootc paths. |
| `state/config/nftables.conf` | Default-deny nftables ruleset: loopback and established/related traffic; TCP 80 only from the server and laptop reserved LAN addresses (`10.0.0.125`, `10.0.0.135`); SSH only on `tailscale0`. |
| `state/config/homelab-eth0.nmconnection` | NetworkManager Ethernet profile with static `10.0.0.193/24`, gateway/DNS `10.0.0.1` (adjust if the home router differs). |
| `state/config/10-homelab-sshd.conf` | Key-only sshd policy for `smores`; LAN SSH is closed by nftables, management is over the tailnet. |
| `state/config/20auto-upgrades`, `50unattended-upgrades` | Automatic security updates enabled; automatic reboot disabled. |
| `state/config/tangd.socket.conf` | Explicit Tang listener on the standard HTTP port 80. |
| `tests/test_bootstrap.py` | Focused fixture tests for refusal/idempotence, key generate/restore/backup, config permissions, services, static checks and `nft -c` when installed. |
| `runbook.md` | Operator print/bootstrap, key backup/restore/rotation, Tailscale join and verification steps. |

## Key lifecycle and trust

On first bootstrap with no `/var/db/tang/*.jwk`, the script runs
`tangd-keygen`, prints `TANG_THUMBPRINT=<thumbprint>` and one
`TANG_KEYS_BASE64_BEGIN` ... `TANG_KEYS_BASE64_END` tar archive for the vault
and recovery kit, and only then enables `tangd.socket`. If keys already exist,
the script keeps them and never rewrites or reprints the archive; an explicit
`--restore-keys` refuses with `refusing to overwrite existing Tang keys` before
touching anything, and a staged boot-partition backup is ignored while keys
exist. Key files are mode `0640` in a `0750` directory owned by `tang` when that
account exists, else `root`.

## Tailscale management

Tailscale is installed and `tailscaled.service` is enabled, but the host is
not joined automatically. Join manually on the Pi console with
`sudo tailscale up --ssh=false --hostname=smorespi`; the node name stays
`smorespi` and state persists in `/var/lib/tailscale/tailscaled.state`.
`--ssh=false` keeps Tailscale SSH off so the only management SSH endpoint is
the host's own `sshd` reached through `tailscale0`; Tang itself stays on the
LAN and is never exposed to the tailnet.

## Checks

```sh
bash units/hosts/tang/state/scripts/check.sh
uv run --locked --all-packages pytest units/hosts/tang/tests -q
mise run check
```

The unit keeps a Python package only for the repository pytest discovery and
types; nothing Python is deployed to or required on the Pi.
