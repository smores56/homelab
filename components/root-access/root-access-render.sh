#!/usr/bin/env bash
# Render the two root-only root-access web credentials from component-scoped
# Podman secrets. Values stay in root-only temporary files and are never
# printed, logged, or placed on a command line. The unprivileged web service
# reads them through systemd LoadCredential; malformed values fail closed
# before install. The broker uses the existing Warpgate access wrapper, so it
# needs no root-access credential files of its own.
set -euo pipefail
umask 077

runtime_dir=${ROOT_ACCESS_RUNTIME_DIR:-/run/root-access}
runtime_gid=${ROOT_ACCESS_RUNTIME_GID:-65532}
podman_bin=${PODMAN_BIN:-podman}
tmp=

cleanup() {
  [[ -z $tmp ]] || rm -f -- "$tmp"
}
trap cleanup EXIT

die() {
  printf 'root-access-render: %s\n' "$*" >&2
  exit 1
}

[[ $EUID -eq 0 ]] || die "must run as root"

if [[ -e $runtime_dir || -L $runtime_dir ]]; then
  [[ -d $runtime_dir && ! -L $runtime_dir ]] || die "refusing non-directory or symlink: $runtime_dir"
else
  install -d -m 0750 -o root -g "$runtime_gid" -- "$runtime_dir"
fi
chown root:"$runtime_gid" -- "$runtime_dir"
chmod 0750 -- "$runtime_dir"
install -d -m 0750 -o root -g "$runtime_gid" -- "$runtime_dir/assets"

validate_secret() { # name file
  local name=$1 file=$2 line
  case $name in
    password-hash)
      [[ $(grep -c . -- "$file" || true) -eq 1 ]] || die "password-hash must hold exactly one line"
      # shellcheck disable=SC2016 # the regex matches literal scrypt dollar fields
      grep -Eq '^scrypt\$16384\$8\$1\$[A-Za-z0-9_-]+\$[A-Za-z0-9_-]+$' -- "$file" ||
        die "password-hash is malformed"
      ;;
    totp-secret)
      line=$(tr -d '[:space:]' <"$file")
      [[ $line =~ ^[A-Za-z2-7]+=*$ && ${#line} -ge 16 ]] || die "totp-secret is malformed"
      ;;
    *)
      die "unknown root-access secret: $name"
      ;;
  esac
}

install_secret() { # secret name destination mode
  local secret=$1 name=$2 destination=$3 mode=$4
  [[ ! -L $destination ]] || die "refusing symlinked destination: $destination"
  tmp=$(mktemp "$runtime_dir/.$name.XXXXXX")
  if ! "$podman_bin" secret inspect --showsecret --format '{{.SecretData}}' \
    "$secret" >"$tmp" 2>/dev/null; then
    die "Podman secret $secret is missing or unreadable"
  fi
  [[ -s $tmp ]] || die "Podman secret $secret is empty"
  validate_secret "$name" "$tmp"
  chmod "$mode" -- "$tmp"
  chown root:root -- "$tmp"
  mv -f -- "$tmp" "$destination"
  tmp=
}

install_secret materia-root-access-password-hash password-hash \
  "$runtime_dir/password-hash" 0600
install_secret materia-root-access-totp-secret totp-secret \
  "$runtime_dir/totp-secret" 0600

printf 'root-access-render: rendered 2 root-only files under %s\n' "$runtime_dir"
