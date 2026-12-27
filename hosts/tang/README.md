# tang

Host source for `smorespi`, the LAN-only Tang server on a fresh 64-bit
Raspberry Pi OS Lite install at `10.0.0.193`. `host.toml` declares the `tang`
role and `smorespi` hostname. There is no bootc image, publish lane or
Ignition: the declarative Pi OS state is a shell bootstrap plus static config
files applied after first console boot.

## Layout

| Path | Owns |
| --- | --- |
| `host.toml` | Host metadata (`role = "tang"`, `hostname = "smorespi"`). |
| `boot/scripts/bootstrap.sh` | Root bootstrap fetched over curl: installs `tang`, `nftables`, `unattended-upgrades`, `tailscale` and `openssh-server`; writes config; sets hostname, Ethernet, nftables, sshd and services; restores or generates the Tang key set once. |
| `boot/scripts/check.sh` | Static checks for the bootstrap/config contract. |
| `boot/config/nftables.conf` | Default-deny ruleset: loopback and established/related; TCP 80 only from the server and laptop reserved LAN addresses (`10.0.0.125`, `10.0.0.135`); SSH only on `tailscale0`. |
| `boot/config/homelab-eth0.nmconnection` | NetworkManager Ethernet profile with static `10.0.0.193/24`, gateway/DNS `10.0.0.1`. |
| `boot/config/10-homelab-sshd.conf` | Key-only sshd policy for `smores`; LAN SSH is closed by nftables and management is over the tailnet. |
| `boot/config/20auto-upgrades`, `50unattended-upgrades` | Automatic security updates enabled; automatic reboot disabled. |
| `boot/config/tangd.socket.conf` | Explicit Tang listener on port 80. |
| `tests/test_bootstrap.py` | Fixture tests for refusal/idempotence, key generate/restore/backup, config permissions, services, static checks and `nft -c` when installed. |
| `runbook.md` | Operator print/bootstrap, key backup/restore/rotation, Tailscale join and verification. |

## Key lifecycle and trust

On first bootstrap with no `/var/db/tang/*.jwk`, the script runs
`tangd-keygen`, prints `TANG_THUMBPRINT=<thumbprint>` and one
`TANG_KEYS_BASE64_BEGIN` ... `TANG_KEYS_BASE64_END` tar archive for the vault
and recovery kit, and only then enables `tangd.socket`. If keys exist, the
script keeps them and never rewrites or reprints the archive. An explicit
`--restore-keys` refuses with `refusing to overwrite existing Tang keys`
before touching anything; a staged boot-partition backup is ignored while
keys exist. Key files are mode `0640` in a `0750` directory owned by `tang`
when that account exists, else `root`.

## Tailscale management

Tailscale is installed and `tailscaled.service` is enabled, but the host is
not joined automatically. Join manually on the Pi console with
`sudo tailscale up --ssh=false --hostname=smorespi`; the node name stays
`smorespi` and state persists in `/var/lib/tailscale/tailscaled.state`.
`--ssh=false` keeps Tailscale SSH off so the only management SSH endpoint is
the host's own `sshd` reached through `tailscale0`; Tang stays on the LAN and
is never exposed to the tailnet.

## Checks

```sh
bash hosts/tang/boot/scripts/check.sh
uv run --locked --all-packages pytest hosts/tang/tests -q
mise run check
```

The unit keeps a Python package only for pytest discovery and types; nothing
Python is deployed to or required on the Pi.
