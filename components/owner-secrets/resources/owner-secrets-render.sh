#!/usr/bin/env bash
# Render the five owner-only files from component-scoped Podman secrets.
# Values stay in root-only temporary files and are never printed, logged, or
# placed on a command line. Every installed file is mode 0600 owned by the
# owner home's numeric uid/gid: ~/.config/gh/token, ~/.ssh/id_smortress,
# ~/.config/opencode/server-password, ~/.config/noctalia/fastmail-caldav-password
# and ~/.config/sops/keys.age.
set -euo pipefail
umask 077

owner_home=${OWNER_HOME:-/var/home/smores}
podman_bin=${PODMAN_BIN:-podman}

die() {
  printf 'owner-secrets-render: %s\n' "$*" >&2
  exit 1
}

ensure_dir() { # path mode
  local path=$1 mode=$2 parent
  if [[ -e $path || -L $path ]]; then
    [[ -d $path && ! -L $path ]] || die "refusing non-directory or symlink: $path"
    return 0
  fi
  parent=$(dirname -- "$path")
  [[ -d $parent && ! -L $parent ]] || die "parent directory is missing: $parent"
  mkdir -m "$mode" -- "$path"
  chown "$owner_uid:$owner_gid" -- "$path"
}

install_secret() { # podman-secret-name destination mode
  local secret=$1 destination=$2 mode=$3 directory base tmp
  directory=$(dirname -- "$destination")
  base=$(basename -- "$destination")
  [[ ! -L $destination ]] || die "refusing symlinked destination: $destination"
  tmp=$(mktemp "$directory/.$base.XXXXXX")
  if ! "$podman_bin" secret inspect --showsecret --format '{{.SecretData}}' \
    "$secret" >"$tmp" 2>/dev/null; then
    rm -f -- "$tmp"
    die "Podman secret $secret is missing or unreadable"
  fi
  if [[ ! -s $tmp ]]; then
    rm -f -- "$tmp"
    die "Podman secret $secret is empty"
  fi
  if [[ "$(tail -c 1 -- "$tmp" | wc -l)" -eq 0 ]]; then
    printf '\n' >>"$tmp"
  fi
  chmod "$mode" -- "$tmp"
  chown "$owner_uid:$owner_gid" -- "$tmp"
  mv -f -- "$tmp" "$destination"
}

[[ $EUID -eq 0 ]] || die "must run as root"
[[ -d $owner_home && ! -L $owner_home ]] || die "owner home is missing: $owner_home"
owner_id=$(stat -c '%u:%g' -- "$owner_home")
owner_uid=${owner_id%%:*}
owner_gid=${owner_id#*:}
[[ $owner_uid =~ ^[0-9]+$ && $owner_gid =~ ^[0-9]+$ ]] || die "owner home has an invalid owner: $owner_home"

ensure_dir "$owner_home/.config" 0755
ensure_dir "$owner_home/.config/gh" 0755
ensure_dir "$owner_home/.config/opencode" 0700
ensure_dir "$owner_home/.config/noctalia" 0755
ensure_dir "$owner_home/.config/sops" 0700
ensure_dir "$owner_home/.ssh" 0700

install_secret materia-github-token "$owner_home/.config/gh/token" 0600
install_secret materia-smortress-private-key "$owner_home/.ssh/id_smortress" 0600
install_secret materia-opencode-server-password "$owner_home/.config/opencode/server-password" 0600
install_secret materia-fastmail-caldav-password "$owner_home/.config/noctalia/fastmail-caldav-password" 0600
install_secret materia-sops-age-key "$owner_home/.config/sops/keys.age" 0600

# The old per-provider copies and separate OpenCode password files are retired;
# remove them so no stale credential remains readable by the owner's clients.
rm -f -- "$owner_home/.config/opencode/.env" \
  "$owner_home/.config/opencode/remote-password" \
  "$owner_home/.config/opencode/assistant-password" \
  "$owner_home/.config/zellij/web-token"

printf 'owner-secrets-render: rendered 5 owner-only files under %s\n' "$owner_home"
