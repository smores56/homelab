#!/usr/bin/env bash
# Apply the recursive Documents grants that tmpfiles cannot express for an
# existing tree, and strip inherited ACLs from the rootless Podman store. A
# default ACL in the container store strips execute bits from unpacked images,
# so that tree is cleared after tmpfiles has applied the agent home grants.
set -euo pipefail

documents=${PRINCIPALS_DOCUMENTS:-/var/home/smores/Documents}
container_store=${PRINCIPALS_CONTAINER_STORE:-/var/home/agent/.local/share/containers}

command -v setfacl >/dev/null 2>&1 || {
  printf 'principals-acl: setfacl is not installed\n' >&2
  exit 1
}

if [[ -L $documents ]]; then
  printf 'principals-acl: refusing symlinked Documents tree %s\n' "$documents" >&2
  exit 1
fi
[[ -d $documents ]] || {
  printf 'principals-acl: Documents tree %s is missing\n' "$documents" >&2
  exit 1
}
setfacl -R -P -m "u:agent:rwX,g::---,o::---,m::rwx" -- "$documents"
setfacl -R -P -d -m "u:agent:rwX,u:smores:rwX,g::---,o::---,m::rwx" -- "$documents"

if [[ -L $container_store ]]; then
  printf 'principals-acl: refusing symlinked container store %s\n' "$container_store" >&2
  exit 1
fi
[[ -e $container_store ]] || exit 0
[[ -d $container_store ]] || {
  printf 'principals-acl: %s is not a directory\n' "$container_store" >&2
  exit 1
}
setfacl -R -P -k -- "$container_store"
setfacl -R -P -b -- "$container_store"
