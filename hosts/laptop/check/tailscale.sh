# shellcheck shell=bash
# shellcheck disable=SC2016,SC2034,SC2154  # the driver's globals, and the single-quoted literals these greps match
#
# tailscale: the vendored binaries, the package unit, and the version floor that
# makes the WireGuard handshake post-quantum.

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

# The package stays and the pinned binaries replace its own. The package is
# what installs tailscaled.service: a tree unit of that name is two bodies for
# one name, which the naming policy refuses, and tang already owns the one
# deliberate replacement.
if grep -qF 'git tailscale firewalld' Containerfile &&
  grep -qF 'tailscale_${TAILSCALE_VERSION}_${ts_arch}.tgz' Containerfile &&
  grep -q 'sha256sum -c -' Containerfile &&
  grep -qF 'install -m 0755 "/tmp/tailscale_${TAILSCALE_VERSION}_${ts_arch}/tailscale" /usr/bin/tailscale' Containerfile &&
  grep -qF 'install -m 0755 "/tmp/tailscale_${TAILSCALE_VERSION}_${ts_arch}/tailscaled" /usr/bin/tailscaled' Containerfile &&
  grep -qF 'test "$(/usr/bin/tailscale version | head -n1)" = "$TAILSCALE_VERSION"' Containerfile &&
  grep -qF 'test "$(/usr/bin/tailscaled --version | head -n1)" = "$TAILSCALE_VERSION"' Containerfile; then
  ok "the Containerfile keeps the Fedora package and replaces its binaries from the hash-pinned tarball"
else
  bad "the Containerfile keeps the Fedora package and replaces its binaries from the hash-pinned tarball"
fi

# The vendoring RUN must follow the dnf one, or the package's 1.102 binaries land
# on top of the pinned ones and the image builds green at the wrong version.
pkg_line=$(grep -nF 'git tailscale firewalld' Containerfile | head -n1 | cut -d: -f1)
ts_line=$(grep -nF 'tailscale_${TAILSCALE_VERSION}_${ts_arch}.tgz' Containerfile | head -n1 | cut -d: -f1)
if [[ -n $pkg_line && -n $ts_line ]] && ((pkg_line < ts_line)); then
  ok "the pinned binaries are installed after the package"
else
  bad "the pinned binaries are installed after the package" "package line ${pkg_line:-none}, tarball line ${ts_line:-none}"
fi

# The unit is the package's, so the tree ships none of that name and the build
# enables the one dnf installed.
if [[ ! -e rootfs/usr/lib/systemd/system/tailscaled.service ]] &&
  grep -qE '^ +tailscaled\.service \\$' Containerfile; then
  ok "the tree ships no tailscaled unit and the package's is enabled at build"
else
  bad "the tree ships no tailscaled unit and the package's is enabled at build"
fi
