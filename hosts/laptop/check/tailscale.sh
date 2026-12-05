# shellcheck shell=bash
# shellcheck disable=SC2016,SC2034,SC2154  # the driver's globals, and the single-quoted literals these greps match
#
# tailscale: the vendored release, its unit, and the version floor that makes
# the WireGuard handshake post-quantum.

if tspins=$(bash -c 'set -euo pipefail; source "$1"; printf "%s %s\n" "$TAILSCALE_VERSION" "$TAILSCALE_SHA256_AMD64"' _ pins.env 2>/dev/null); then
  read -r tsver tssha <<<"$tspins"
  if [[ $tsver =~ ^1\.(10[6-9]|[2-9][0-9])\.[0-9]+$ ]] && [[ $tssha =~ ^[0-9a-f]{64}$ ]]; then
    ok "the Tailscale pin is >=1.106 and carries a tarball hash"
  else
    bad "the Tailscale pin is >=1.106 and carries a tarball hash" "$tspins"
  fi
else
  bad "the Tailscale pin is >=1.106 and carries a tarball hash"
fi

# The tarball is the only source: the image must not also install Fedora's
# 1.102 package, or the two would fight over /usr/bin and the unit.
if grep -qF 'tailscale_${TAILSCALE_VERSION}_${ts_arch}.tgz' Containerfile &&
  grep -q 'sha256sum -c -' Containerfile &&
  grep -qF 'install -m 0755 "/tmp/tailscale_${TAILSCALE_VERSION}_${ts_arch}/tailscale" /usr/bin/tailscale' Containerfile &&
  grep -qF 'install -m 0755 "/tmp/tailscale_${TAILSCALE_VERSION}_${ts_arch}/tailscaled" /usr/bin/tailscaled' Containerfile &&
  grep -qF 'test "$(/usr/bin/tailscale version | head -n1)" = "$TAILSCALE_VERSION"' Containerfile &&
  ! grep -qF 'git tailscale firewalld' Containerfile; then
  ok "the Containerfile vendors the hash-pinned tarball and drops the Fedora package"
else
  bad "the Containerfile vendors the hash-pinned tarball and drops the Fedora package"
fi

# The tarball ships no unit; this one is Fedora's, with the firewall-mode
# default the host ran before the source switch.
unit=rootfs/usr/lib/systemd/system/tailscaled.service
if grep -qx 'Type=notify' "$unit" 2>/dev/null &&
  grep -qx 'Environment="PORT=41641"' "$unit" &&
  grep -qx 'Environment="TS_DEBUG_FIREWALL_MODE=auto"' "$unit" &&
  grep -qx 'ExecStart=/usr/bin/tailscaled --state=/var/lib/tailscale/tailscaled.state --socket=/run/tailscale/tailscaled.sock --port=${PORT}' "$unit" &&
  grep -qE '^ +tailscaled\.service \\$' Containerfile; then
  ok "the shipped tailscaled unit is the Fedora one and is enabled at build"
else
  bad "the shipped tailscaled unit is the Fedora one and is enabled at build"
fi
