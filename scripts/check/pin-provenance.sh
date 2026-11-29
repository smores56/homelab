#!/usr/bin/env bash
# Prove a pinned application image contains the code it must contain.
#
#   scripts/check/pin-provenance.sh [--check] [--offline] [--commit SHA]
#   scripts/check/pin-provenance.sh --write [--commit SHA]
#
# A pin is current when the commit the image was built from is an ancestor of
# the tree and no commit since has touched the image's inputs (its Containerfile
# and every COPY source). The import probe is the same assertion for
# agent-runtime: it runs the pinned digest with the consuming unit's own
# PYTHONPATH, which is the combination that a stale pin cannot satisfy.
#
# Exit 0 current, 1 stale, 2 infrastructure. `--offline` checks only that every
# unit reference equals the table pin; it never reads the registry and cannot
# report "current".
set -euo pipefail

self_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
repo=${PIN_REPO:-$(cd -- "$self_dir/../.." && pwd)}
table=${PIN_TABLE:-$repo/scripts/quadlet-images.sh}
units=${PIN_UNITS:-$repo/hosts/server/units}
mode='check'
offline='false'
commit_arg=HEAD

usage() {
  cat <<'EOF'
usage: pin-provenance.sh [--check] [--offline] [--commit SHA]
       pin-provenance.sh --write [--offline] [--commit SHA]

  --check    report whether every built pin contains its inputs (default)
  --write    move a stale pin to the build of --commit (T2)
  --offline  check only the unit copies against the table; no registry
  --commit   the revision the pins must be current for (default HEAD)
  --repo     the checkout (default: this script's repository)
  --table    the pin table (default: <repo>/scripts/quadlet-images.sh)
  --units    the unit tree (default: <repo>/hosts/server/units)
EOF
}

while (($#)); do
  case $1 in
    --check) mode=check ;;
    --write) mode='write' ;;
    --offline) offline='true' ;;
    --commit)
      shift
      commit_arg=${1:?--commit needs a revision}
      ;;
    --commit=*) commit_arg=${1#--commit=} ;;
    --repo)
      shift
      repo=${1:?--repo needs a directory}
      ;;
    --table)
      shift
      table=${1:?--table needs a file}
      ;;
    --units)
      shift
      units=${1:?--units needs a path}
      ;;
    -h | --help)
      usage
      exit 0
      ;;
    *)
      printf 'pin-provenance: unknown argument: %s\n' "$1" >&2
      usage >&2
      exit 2
      ;;
  esac
  shift
done

die() {
  printf 'pin-provenance: %s\n' "$*" >&2
  exit 2
}

[[ -r $table ]] || die "no pin table at $table"
# shellcheck source=/dev/null
source "$table"

commit=$(git -C "$repo" rev-parse --verify --quiet "$commit_arg^{commit}") ||
  die "cannot resolve $commit_arg in $repo"

if [[ $offline == false ]]; then
  for tool in skopeo jq; do
    command -v "$tool" >/dev/null 2>&1 || die "$tool is not installed"
  done
fi

container=${PIN_CONTAINER:-}
if [[ -z $container && $offline == false ]]; then
  if command -v podman >/dev/null 2>&1; then
    container=podman
  elif command -v docker >/dev/null 2>&1; then
    container=docker
  else
    die "neither podman nor docker is installed"
  fi
fi

# shellcheck disable=SC2154 # app_repo is set by the sourced table
escaped=${app_repo//./\\.}

# inputs_of <containerfile> -> the Containerfile and every COPY source, which is
# what a rebuild of this image is built from.
inputs_of() {
  local cf=$1
  printf '%s\n' "$cf"
  awk '
    /^COPY / {
      line = $0
      while (line ~ /\\$/) { getline nxt; line = line " " nxt }
      n = split(line, f, /[[:space:]]+/)
      for (i = 2; i < n; i++) {
        if (f[i] ~ /^--/ || f[i] == "." || f[i] ~ /^\//) continue
        print f[i]
      }
    }
  ' "$repo/$cf"
}

# check_name <name>: 0 current, 1 stale, 2 infrastructure.
check_name() {
  local name=$1 ref cf config rev first p found
  ref=$(app_image_ref "$name") || return 2

  found=$(grep -rhoE "${escaped}/${name}@sha256:[0-9a-f]{64}" "$units" 2>/dev/null |
    sort -u || true)
  if [[ -z $found || $found != "$ref" ]]; then
    {
      printf 'stale %s: a unit reference is not the table pin\n' "$name"
      printf '  table: %s\n' "$ref"
      printf '  units: %s\n' "${found:-<none>}"
    } >&2
    return 1
  fi
  if [[ $offline == true ]]; then
    printf 'ok %s (offline; copies only)\n' "$name"
    return 0
  fi

  cf=$(app_image_built "$name") || return 2
  config=$(skopeo inspect --config "docker://$ref") || die "cannot read $ref"
  rev=$(jq -r '.config.Labels["org.opencontainers.image.revision"] // empty' <<<"$config") ||
    die "cannot parse the config for $ref"
  [[ -n $rev ]] || die "$ref has no org.opencontainers.image.revision label"

  if ! git -C "$repo" merge-base --is-ancestor "$rev" "$commit"; then
    printf 'stale %s: pinned revision %s is not an ancestor of %s\n' "$name" "$rev" "$commit" >&2
    return 1
  fi

  local -a inputs=()
  mapfile -t inputs < <(inputs_of "$cf")
  first=$(git -C "$repo" log --format=%h -n1 "$rev..$commit" -- "${inputs[@]}")
  if [[ -n $first ]]; then
    {
      printf 'stale %s: pinned revision %s predates %s\n' "$name" "$rev" "$first"
      printf '  inputs: %s\n' "${inputs[*]}"
    } >&2
    return 1
  fi

  if [[ $name == agent-runtime ]]; then
    local -a paths=()
    mapfile -t paths < <(grep -rhoE -- '--env PYTHONPATH=[^ "]+' "$units" |
      sed 's/^--env PYTHONPATH=//' | sort -u)
    ((${#paths[@]})) || die "no --env PYTHONPATH in $units"
    for p in "${paths[@]}"; do
      if ! "$container" run --rm --network none --read-only --cap-drop=all \
        --security-opt no-new-privileges --user 1000:1000 --entrypoint python3 \
        -e "PYTHONPATH=$p" "$ref" \
        -c 'import data_plane.collectors.raw, data_plane.collectors.stream, apps.brave_ingest.seed' \
        >/dev/null 2>&1; then
        printf 'stale %s: import failed with PYTHONPATH=%s\n' "$name" "$p" >&2
        return 1
      fi
    done
  fi

  printf 'ok %s %s\n' "$name" "$rev"
  return 0
}

if [[ $mode == write ]]; then
  printf 'pin-provenance: --write is implemented in the next task\n' >&2
  exit 2
fi

rc=0
while IFS= read -r name; do
  [[ -n $name ]] || continue
  app_image_built "$name" >/dev/null 2>&1 || continue
  if check_name "$name"; then
    :
  else
    status=$?
    ((status == 2)) && exit 2
    rc=1
  fi
done < <(app_image_names)

exit "$rc"
