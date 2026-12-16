#!/usr/bin/env bash
# Resolve the moving upstream references behind one host's pins file.
#
#   infra/scripts/refresh-pins.sh [server|edge|laptop]            # print <tag>@<digest>
#   infra/scripts/refresh-pins.sh [server|edge|laptop] --check    # report the base digest
#   infra/scripts/refresh-pins.sh [server|edge|laptop] --write    # move the pins that may move
#
# One program with one meaning per flag, whichever host is named: no flag prints
# what the references resolve to today, `--check` reads and reports and never
# writes a file, and `--write` is the only mode that may edit a pins file.
#
# No host pins its base. infra/lib/pins.env tracks a uCore stream tag and
# hosts/laptop/pins.env the fedora-bootc release tag; each build resolves that
# tag and records the digest in the image's
# org.opencontainers.image.base.digest label, so there is no base pin to refresh
# and nothing here writes one -- quay and ghcr collect the manifests behind a
# pinned digest within hours, and writing it down is what used to rot a build
# into `manifest unknown`. The digest printed below answers "what would the next
# build get today" and is information only: a build that cannot resolve the tag
# fails where this script only reports.
set -euo pipefail

repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)

host=''
mode=print
for arg in "$@"; do
  case $arg in
    --check | --write)
      if [[ $mode != print ]]; then
        echo "refresh-pins.sh: --check and --write are one at a time" >&2
        exit 2
      fi
      mode=${arg#--}
      ;;
    server | edge | laptop)
      if [[ -n $host ]]; then
        echo "refresh-pins.sh: one host at a time (already $host)" >&2
        exit 2
      fi
      host=$arg
      ;;
    -h | --help)
      sed -n '2,6p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
      exit 0
      ;;
    *)
      echo "usage: refresh-pins.sh [server|edge|laptop] [--check|--write]" >&2
      exit 2
      ;;
  esac
done
host=${host:-server}

# Everything that differs between the hosts is named here: which pins file holds
# the base.
case $host in
  server | edge)
    pins_file=$repo/infra/lib/pins.env
    ;;
  laptop)
    pins_file=$repo/hosts/laptop/pins.env
    ;;
esac
pins_name=${pins_file#"$repo"/}
# shellcheck source=/dev/null
source "$pins_file"

case $host in
  server) base_var=UCORE_IMAGE ;;
  edge) base_var=EDGE_IMAGE ;;
  laptop) base_var=BASE_IMAGE ;;
esac
base=${!base_var}

# The base is a stream tag on every host. `:latest` tracks a release nobody
# chose and a digest rots, so both are refused here as the build refuses them.
case $base in
  *:latest)
    echo "refresh-pins.sh: $base_var must be a stream tag, not :latest: $base" >&2
    exit 2
    ;;
  *@sha256:*)
    echo "refresh-pins.sh: $base_var must be a stream tag, not a digest: $base" >&2
    exit 2
    ;;
  *:*) ;;
  *)
    echo "refresh-pins.sh: $base_var is not a tagged reference: $base" >&2
    exit 2
    ;;
esac
# The laptop follows the Fedora release its image runs (FEDORA_VERSION); a tag
# that drifts from that knob would track a release nobody chose.
if [[ $host == laptop ]] && [[ $base != "quay.io/fedora/fedora-bootc:${FEDORA_VERSION}" ]]; then
  echo "refresh-pins.sh: BASE_IMAGE is not the fedora-bootc:${FEDORA_VERSION} release tag: $base" >&2
  exit 2
fi

# --- the base, informationally ---------------------------------------------

# skopeo reads the digest the tag resolves to right now. A host without it still
# has nothing to refresh -- the base is the tag -- so this degrades to the tag
# alone instead of failing the watchers.
digest=''
if command -v skopeo >/dev/null 2>&1; then
  if ! digest=$(skopeo inspect --format '{{.Digest}}' "docker://$base"); then
    echo "refresh-pins.sh: cannot read $base from the registry; a build would fail here too" >&2
    exit 2
  fi
  if [[ ! $digest =~ ^sha256:[0-9a-f]{64}$ ]]; then
    echo "refresh-pins.sh: the registry returned no usable digest for $base: $digest" >&2
    exit 2
  fi
else
  echo "refresh-pins.sh: skopeo is not installed; install skopeo to read $base's digest" >&2
  echo "refresh-pins.sh: the base is a tag ($base); no pin needs refreshing" >&2
fi

# --- modes -----------------------------------------------------------------

case $mode in
  print)
    if [[ -z $digest ]]; then
      printf '%s\n' "$base"
    else
      printf '%s@%s\n' "$base" "$digest"
    fi
    ;;
  check)
    printf '%s: current (base %s resolves to %s)\n' "$pins_name" "$base" "${digest:-unresolved}"
    exit 0
    ;;
  write)
    echo "refresh-pins.sh: $pins_name tracks the tag; nothing to write" >&2
    exit 0
    ;;
esac
