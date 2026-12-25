#!/usr/bin/env bash
# Seed the server's declarative Syncthing config only when no live config exists.
# Syncthing writes its device identity, certificates and paired peers into that
# file, so later Materia applies must leave the live copy alone.
set -euo pipefail

component_dir=${SYNCTHING_COMPONENT_DIR:-/var/lib/materia/components/syncthing}
state_dir=${SYNCTHING_STATE_DIR:-/var/lib/state/syncthing}
config=$state_dir/config/config.xml
template=$component_dir/config.xml

die() {
  printf 'syncthing-config: %s\n' "$*" >&2
  exit 1
}

[[ $EUID -eq 0 ]] || die "must run as root"
[[ -d $state_dir ]] || die "state directory $state_dir is missing; zfs-ready@state did not mount tank/state"
[[ ! -L $state_dir/config ]] || die "refusing symlinked config directory: $state_dir/config"
[[ ! -L $config ]] || die "refusing symlinked config file: $config"

install -d -m 0750 -o 1000 -g 1000 -- "$state_dir/config" "$state_dir/versions"

if [[ -e $config ]]; then
  [[ -f $config ]] || die "config path $config is not a regular file"
  exit 0
fi

[[ -f $template ]] || die "rendered template $template is missing"
umask 0077
tmp=$(mktemp "$state_dir/config/.config.xml.XXXXXX")
trap 'rm -f -- "$tmp"' EXIT HUP INT TERM
install -m 0600 -o 1000 -g 1000 -- "$template" "$tmp"
mv -f -- "$tmp" "$config"
trap - EXIT HUP INT TERM
