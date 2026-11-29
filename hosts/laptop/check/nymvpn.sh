# shellcheck shell=bash
# shellcheck disable=SC2016,SC2034,SC2154  # the driver's globals, and the single-quoted literals these greps match
#
# nymvpn: the vendored daemon, its unit, its polkit action and the pin that
# moves it.

if nympins=$(bash -c 'set -euo pipefail; source "$1"; printf "%s %s %s\n" "$NYM_VERSION" "$NYM_SHA256_AMD64" "$NYM_SHA256_ARM64"' _ pins.env 2>/dev/null); then
  read -r nymver nymamd nymarm <<<"$nympins"
  if [[ $nymver =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] \
      && [[ $nymamd =~ ^[0-9a-f]{64}$ ]] && [[ $nymarm =~ ^[0-9a-f]{64}$ ]]; then
    ok "the NymVPN pin is a stable version and two tarball hashes"
  else
    bad "the NymVPN pin is a stable version and two tarball hashes" "$nympins"
  fi
else
  bad "the NymVPN pin is a stable version and two tarball hashes"
fi

# shellcheck disable=SC2016 # the literal ${NYM_VERSION} is what must appear
if grep -qF 'nym-vpn-core-v${NYM_VERSION}_linux_${arch}.tar.gz' Containerfile \
    && grep -qF 'sha256sum -c -' Containerfile \
    && grep -q 'aarch64)' Containerfile \
    && grep -q -- '--location' Containerfile \
    && grep -q -- '--strip-components=1' Containerfile; then
  ok "the Containerfile fetches the pinned tarball per arch and verifies its hash"
else
  bad "the Containerfile fetches the pinned tarball per arch and verifies its hash"
fi

# The install line is the allowlist: the tarball also ships nym-exclude (a
# setuid split-tunnel helper), nym-diagnostic and the NetworkManager plugin.
if grep -qF 'install -m 0755 /tmp/nym/nym-vpnd /tmp/nym/nym-vpnc /tmp/nym/nym-socks5-proxy /usr/bin/' \
    Containerfile; then
  ok "the Containerfile installs exactly the daemon, CLI and SOCKS5 proxy"
else
  bad "the Containerfile installs exactly the daemon, CLI and SOCKS5 proxy"
fi

unit=rootfs/usr/lib/systemd/system/smorespro-nym-vpnd.service
if grep -qx 'ExecStart=/usr/bin/nym-vpnd run-as-service' "$unit" 2>/dev/null \
    && grep -qx 'NoNewPrivileges=true' "$unit" \
    && grep -qx 'ProtectSystem=strict' "$unit" \
    && grep -qx 'StateDirectory=nym-vpnd' "$unit" \
    && grep -qx 'LimitCORE=0' "$unit" \
    && grep -q '^WantedBy=multi-user.target$' "$unit" \
    && grep -q 'smorespro-nym-vpnd.service' Containerfile; then
  ok "the shipped daemon unit is hardened and enabled by the build"
else
  bad "the shipped daemon unit is hardened and enabled by the build"
fi

# This release has no DNS env override: the daemon detects its backend, so
# ordering on resolved and shipping resolved enabled are what choose it.
if grep -q '^After=.*systemd-resolved.service' "$unit" 2>/dev/null \
    && grep -q '^Wants=.*systemd-resolved.service' "$unit" \
    && grep -q 'systemd-resolved nftables' Containerfile \
    && grep -q 'systemd-resolved.service' Containerfile \
    && ! grep -q 'NYM_DNS_MODULE' "$unit"; then
  ok "the daemon is ordered after systemd-resolved, which the image installs and enables"
else
  bad "the daemon is ordered after systemd-resolved, which the image installs and enables"
fi

if grep -q 'nft delete table inet nym' "$unit" 2>/dev/null \
    && grep -q 'vendor-manifest' Containerfile; then
  ok "the unit clears a stale kill-switch and the build records the vendor binaries"
else
  bad "the unit clears a stale kill-switch and the build records the vendor binaries"
fi

policy=rootfs/usr/share/polkit-1/actions/com.nymvpn.vpnd.unix-access.policy
if grep -q 'com.nymvpn.vpnd.unix-access' "$policy" 2>/dev/null \
    && grep -q '<allow_active>auth_admin</allow_active>' "$policy" \
    && ! grep -q 'auth_self' "$policy"; then
  ok "the baked polkit action demands admin auth, never the caller's own"
else
  bad "the baked polkit action demands admin auth, never the caller's own"
fi

if ! grep -q '^g[[:space:]]*nym-vpn' rootfs/usr/lib/sysusers.d/*.conf 2>/dev/null; then
  ok "no nym-vpn group gives passwordless control of a root daemon"
else
  bad "no nym-vpn group gives passwordless control of a root daemon"
fi

if grep -q 'NYM_SHA256_AMD64' "$repo/scripts/refresh-pins.sh" \
    && grep -q 'curl_opts=' "$repo/scripts/refresh-pins.sh" \
    && grep -q 'laptop)' "$repo/scripts/refresh-pins.sh"; then
  ok "the one refresh program watches the NymVPN pin, laptop branch and bounded fetches"
else
  bad "the one refresh program watches the NymVPN pin, laptop branch and bounded fetches"
fi
