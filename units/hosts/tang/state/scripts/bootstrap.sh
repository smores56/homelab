#!/bin/bash
# Bootstrap a fresh 64-bit Raspberry Pi OS Lite install as smorespi, the
# LAN-only Tang server on 10.0.0.193. The script is safe to re-run: it keeps an
# existing Tang key set, refuses to overwrite one with a staged restore, and
# otherwise generates keys once and prints the vault/recovery backup.
set -euo pipefail

PROG=tang-bootstrap
ROOT="${TANG_ROOT:-/}"
ROOT="${ROOT%/}"
RAW_CONFIG_BASE="${TANG_RAW_BASE:-https://raw.githubusercontent.com/smores56/homelab/main/units/hosts/tang/state/config}"
CONFIG_FILES=(
  nftables.conf
  homelab-eth0.nmconnection
  10-homelab-sshd.conf
  20auto-upgrades
  50unattended-upgrades
  tangd.socket.conf
)
HOSTNAME_VALUE=smorespi
TANG_KEYS_DIR="${ROOT}/var/db/tang"
STAGED_KEYS_DEFAULT="${ROOT}/boot/firmware/tang-keys.tar.gz.b64"
RESTORE_KEYS="${TANG_RESTORE_KEYS:-}"
CONFIG_DIR="${TANG_CONFIG_DIR:-}"
TEMP_DIR=""

usage() {
  cat <<'USAGE'
usage: bootstrap.sh [--restore-keys FILE] [--config-dir DIR]

Runs as root on a fresh 64-bit Raspberry Pi OS Lite install. It installs and
configures Tang on port 80, nftables (default deny; TCP 80 only from the
server and laptop reserved LAN addresses; SSH only on tailscale0), Ethernet
10.0.0.193/24, hostname smorespi, key-only sshd and unattended-upgrades with
no automatic reboot. Tang keys are restored from FILE when supplied (or from
/boot/firmware/tang-keys.tar.gz.b64 when present); otherwise they are
generated only when absent. On generation the script prints TANG_THUMBPRINT
and one base64 tar archive for the vault/recovery kit. Re-running keeps the
existing key set and never prints the archive again.

Tailscale management is a manual step documented in ../../runbook.md:
  sudo tailscale up --ssh=false --hostname=smorespi
USAGE
}

say() { printf '%s: %s\n' "$PROG" "$*"; }
die() {
  printf '%s: %s\n' "$PROG" "$*" >&2
  exit 1
}
cleanup() {
  if [ -n "$TEMP_DIR" ]; then
    rm -rf "$TEMP_DIR"
  fi
}
trap cleanup EXIT

while [ "$#" -gt 0 ]; do
  case "$1" in
    --restore-keys)
      [ "$#" -ge 2 ] || die "--restore-keys needs a file"
      RESTORE_KEYS=$2
      shift 2
      ;;
    --restore-keys=*)
      RESTORE_KEYS=${1#--restore-keys=}
      shift
      ;;
    --config-dir)
      [ "$#" -ge 2 ] || die "--config-dir needs a directory"
      CONFIG_DIR=$2
      shift 2
      ;;
    --config-dir=*)
      CONFIG_DIR=${1#--config-dir=}
      shift
      ;;
    -h | --help)
      usage
      exit 0
      ;;
    *)
      usage >&2
      die "unknown argument: $1"
      ;;
  esac
done

[ "$(id -u)" = "0" ] || die "run as root (sudo)"
arch=$(uname -m)
case "$arch" in
  aarch64 | arm64) ;;
  *) die "requires 64-bit arm64 Raspberry Pi OS Lite (got $arch)" ;;
esac
os_release="${ROOT}/etc/os-release"
[ -r "$os_release" ] || die "cannot read /etc/os-release"
case "$(cat "$os_release")" in
  *Debian* | *Raspbian* | *"Raspberry Pi"*) ;;
  *) die "requires Raspberry Pi OS Lite (Debian-based); see /etc/os-release" ;;
esac

resolve_config_dir() {
  if [ -n "$CONFIG_DIR" ]; then
    [ -d "$CONFIG_DIR" ] || die "config directory does not exist: $CONFIG_DIR"
    return
  fi
  local script_dir
  script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
  if [ -d "$script_dir/../config" ]; then
    CONFIG_DIR=$(cd -- "$script_dir/../config" && pwd)
    return
  fi
  command -v curl >/dev/null 2>&1 || die "curl is required to fetch the config files"
  TEMP_DIR=$(mktemp -d)
  local name
  for name in "${CONFIG_FILES[@]}"; do
    curl -fsSL --retry 3 --connect-timeout 15 \
      -o "$TEMP_DIR/$name" "${RAW_CONFIG_BASE}/$name" ||
      die "cannot fetch config file $name"
  done
  CONFIG_DIR=$TEMP_DIR
}

resolve_config_dir
for name in "${CONFIG_FILES[@]}"; do
  [ -s "$CONFIG_DIR/$name" ] || die "missing or empty config file: $name"
done

own_root() {
  # Fixture runs use a throwaway root tree and need no ownership changes.
  [ -z "$ROOT" ] || return 0
  chown root:root "$@"
}
own_tang() {
  [ -z "$ROOT" ] || return 0
  if id tang >/dev/null 2>&1; then
    chown tang:tang "$@"
  else
    chown root:root "$@"
  fi
}

install_config() {
  local mode=$1 source=$2 destination=$3 parent
  parent=$(dirname -- "$destination")
  if [ ! -d "$parent" ]; then
    install -d -m 0755 "$parent"
  fi
  install -m "$mode" "$source" "$destination"
  own_root "$destination"
}

DEBIAN_FRONTEND=noninteractive apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
  tang nftables unattended-upgrades tailscale openssh-server ca-certificates curl

install_config 0644 "$CONFIG_DIR/nftables.conf" "$ROOT/etc/nftables.conf"
install -d -m 0700 "$ROOT/etc/NetworkManager/system-connections"
install_config 0600 "$CONFIG_DIR/homelab-eth0.nmconnection" \
  "$ROOT/etc/NetworkManager/system-connections/homelab-eth0.nmconnection"
install_config 0644 "$CONFIG_DIR/10-homelab-sshd.conf" \
  "$ROOT/etc/ssh/sshd_config.d/10-homelab-tang.conf"
install_config 0644 "$CONFIG_DIR/20auto-upgrades" \
  "$ROOT/etc/apt/apt.conf.d/20auto-upgrades"
install_config 0644 "$CONFIG_DIR/50unattended-upgrades" \
  "$ROOT/etc/apt/apt.conf.d/50unattended-upgrades"
install_config 0644 "$CONFIG_DIR/tangd.socket.conf" \
  "$ROOT/etc/systemd/system/tangd.socket.d/10-homelab.conf"

printf '%s\n' "$HOSTNAME_VALUE" >"$ROOT/etc/hostname"
own_root "$ROOT/etc/hostname"
hosts_file="$ROOT/etc/hosts"
if [ -f "$hosts_file" ]; then
  if ! grep -qE "[[:space:]]${HOSTNAME_VALUE}([[:space:]]|$)" "$hosts_file"; then
    printf '127.0.1.1 %s\n' "$HOSTNAME_VALUE" >>"$hosts_file"
  fi
else
  printf '127.0.0.1 localhost\n127.0.1.1 %s\n' "$HOSTNAME_VALUE" >"$hosts_file"
fi
if command -v hostnamectl >/dev/null 2>&1; then
  hostnamectl set-hostname "$HOSTNAME_VALUE" >/dev/null
fi

nft -c -f "$ROOT/etc/nftables.conf"

if [ -z "$ROOT" ] && command -v sshd >/dev/null 2>&1; then
  sshd -t || die "sshd configuration test failed"
fi

keys_present() {
  [ -d "$TANG_KEYS_DIR" ] || return 1
  [ -n "$(find "$TANG_KEYS_DIR" -maxdepth 1 -type f -name '*.jwk' -print -quit 2>/dev/null)" ]
}

json_string() {
  printf '%s' "$1" | tr -d '\r\n' |
    sed -n 's/.*"'"$2"'"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' |
    head -n1
}

hex_to_base64url() {
  local hex=$1 esc="" index
  for ((index = 0; index < ${#hex}; index += 2)); do
    esc+="\\x${hex:index:2}"
  done
  printf '%b' "$esc" | base64 | tr '+/' '-_' | tr -d '=\n'
}

thumbprint_json() {
  local json=$1 kty crv x y e n k canonical hex
  kty=$(json_string "$json" kty)
  case "$kty" in
    EC)
      crv=$(json_string "$json" crv)
      x=$(json_string "$json" x)
      y=$(json_string "$json" y)
      [ -n "$crv" ] && [ -n "$x" ] && [ -n "$y" ] || return 1
      canonical="{\"crv\":\"$crv\",\"kty\":\"$kty\",\"x\":\"$x\",\"y\":\"$y\"}"
      ;;
    RSA)
      e=$(json_string "$json" e)
      n=$(json_string "$json" n)
      [ -n "$e" ] && [ -n "$n" ] || return 1
      canonical="{\"e\":\"$e\",\"kty\":\"$kty\",\"n\":\"$n\"}"
      ;;
    oct)
      k=$(json_string "$json" k)
      [ -n "$k" ] || return 1
      canonical="{\"k\":\"$k\",\"kty\":\"$kty\"}"
      ;;
    *) return 1 ;;
  esac
  hex=$(printf '%s' "$canonical" | sha256sum | awk '{print $1}')
  hex_to_base64url "$hex"
}

key_set_thumbprint() {
  local directory=$1 file base stem derived
  for file in "$directory"/*.jwk; do
    [ -f "$file" ] || continue
    base=${file##*/}
    case "$base" in .*) continue ;; esac
    if ! grep -q '"sign"' "$file" || ! grep -q '"verify"' "$file"; then
      continue
    fi
    derived=$(thumbprint_json "$(cat "$file")") || continue
    stem=${base%.jwk}
    if [ "$stem" != "$derived" ]; then
      die "$base is named $stem but its thumbprint is $derived"
    fi
    printf '%s' "$derived"
    return 0
  done
  return 1
}

restore_keys() {
  local staged=$1 work entry name file base
  local -a files=()
  [ -f "$staged" ] || die "staged key backup not found: $staged"
  if keys_present; then
    die "refusing to overwrite existing Tang keys in $TANG_KEYS_DIR"
  fi
  work=$(mktemp -d)
  if ! base64 -d "$staged" >"$work/keys.tar" 2>/dev/null; then
    rm -rf "$work"
    die "cannot decode base64 key backup: $staged"
  fi
  if ! tar -tf "$work/keys.tar" >/dev/null 2>&1; then
    rm -rf "$work"
    die "key backup is not a tar archive: $staged"
  fi
  while IFS= read -r entry; do
    case "$entry" in
      . | ./) continue ;;
      ./*) name=${entry#./} ;;
      *) name=$entry ;;
    esac
    case "$name" in
      '' | */* | *..*)
        rm -rf "$work"
        die "unsafe archive entry in key backup: $entry"
        ;;
      *.jwk) ;;
      *)
        rm -rf "$work"
        die "key backup contains a non-jwk entry: $entry"
        ;;
    esac
  done <<<"$(tar -tf "$work/keys.tar")"
  install -d -m 0700 "$work/keys"
  if ! tar -xf "$work/keys.tar" -C "$work/keys" --no-same-owner 2>/dev/null; then
    rm -rf "$work"
    die "cannot extract key backup: $staged"
  fi
  shopt -s dotglob nullglob
  files=("$work/keys"/*.jwk)
  shopt -u dotglob nullglob
  if [ "${#files[@]}" -eq 0 ]; then
    rm -rf "$work"
    die "key backup contains no .jwk files: $staged"
  fi
  install -d -m 0750 "$TANG_KEYS_DIR"
  own_tang "$TANG_KEYS_DIR"
  for file in "${files[@]}"; do
    base=${file##*/}
    install -m 0640 "$file" "$TANG_KEYS_DIR/$base"
    own_tang "$TANG_KEYS_DIR/$base"
  done
  rm -rf "$work"
  say "restored ${#files[@]} Tang key files from $staged"
}

generate_keys() {
  local keygen=""
  if [ -n "${TANGD_KEYGEN:-}" ]; then
    keygen=$TANGD_KEYGEN
  elif command -v tangd-keygen >/dev/null 2>&1; then
    keygen=$(command -v tangd-keygen)
  elif [ -x /usr/libexec/tangd-keygen ]; then
    keygen=/usr/libexec/tangd-keygen
  elif [ -x /usr/lib/tang/tangd-keygen ]; then
    keygen=/usr/lib/tang/tangd-keygen
  fi
  [ -n "$keygen" ] || die "tangd-keygen not found; install the tang package or set TANGD_KEYGEN"
  install -d -m 0750 "$TANG_KEYS_DIR"
  own_tang "$TANG_KEYS_DIR"
  "$keygen" "$TANG_KEYS_DIR" >/dev/null
  keys_present || die "tangd-keygen produced no keys in $TANG_KEYS_DIR"
  local file
  for file in "$TANG_KEYS_DIR"/*.jwk; do
    [ -f "$file" ] || continue
    chmod 0640 "$file"
    own_tang "$file"
  done
}

if [ -z "$RESTORE_KEYS" ] && [ -f "$STAGED_KEYS_DEFAULT" ] && ! keys_present; then
  RESTORE_KEYS=$STAGED_KEYS_DEFAULT
fi

generated=0
if [ -n "$RESTORE_KEYS" ]; then
  restore_keys "$RESTORE_KEYS"
elif keys_present; then
  say "keeping existing Tang key set in $TANG_KEYS_DIR"
else
  generate_keys
  generated=1
fi

thumbprint=$(key_set_thumbprint "$TANG_KEYS_DIR") ||
  die "cannot derive the Tang signing-key thumbprint from $TANG_KEYS_DIR"
printf 'TANG_THUMBPRINT=%s\n' "$thumbprint"

if [ "$generated" = "1" ]; then
  encoded=$(tar -C "$TANG_KEYS_DIR" -czf - . | base64 | tr -d '\n')
  [ -n "$encoded" ] || die "cannot encode the Tang key backup"
  printf 'TANG_KEYS_BASE64_BEGIN\n%s\nTANG_KEYS_BASE64_END\n' "$encoded"
fi

systemctl daemon-reload
systemctl enable nftables.service
systemctl restart nftables.service
systemctl enable --now unattended-upgrades.service
systemctl enable ssh.service
systemctl restart ssh.service
nmcli connection reload >/dev/null
nmcli connection up homelab-eth0 >/dev/null
install -d -m 0700 "$ROOT/var/lib/tailscale"
own_root "$ROOT/var/lib/tailscale"
systemctl enable --now tailscaled.service
command -v tailscale >/dev/null 2>&1 || die "tailscale is not installed"
systemctl enable tangd.socket
systemctl restart tangd.socket
say "configured smorespi (10.0.0.193), Tang on 80; join the tailnet manually with: tailscale up --ssh=false --hostname=smorespi"
