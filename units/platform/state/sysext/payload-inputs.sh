#!/usr/bin/env bash
# The digest of everything one named sysext layer is built from.
#
#   units/platform/state/sysext/payload-inputs.sh --host laptop --layer laptop-session-apps
#
# The publish carries this beside the resolved package set in the layer's
# `<layer>.nevra` line, so the next run can tell "nothing changed" from "the set
# did not move but a row, a recipe fix or the static host image did". Every path
# is deduplicated and sorted before hashing.
set -euo pipefail

self_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd -- "$self_dir/../../../.." && pwd)

usage() {
  printf 'usage: %s --host <host> [--layer <layer>]\n' "${0##*/}" >&2
}

die() {
  printf 'sysext-inputs: %s\n' "$*" >&2
  exit 2
}

host='' layer=''
while (($#)); do
  case $1 in
    --host)
      host=${2:-}
      shift 2
      ;;
    --layer)
      layer=${2:-}
      shift 2
      ;;
    -h | --help)
      usage
      exit 0
      ;;
    *) die "unknown argument: $1" ;;
  esac
done
[[ -n $host ]] || {
  usage
  exit 2
}
resolve_args=(resolve --repo "$repo" --host "$host")
[[ -n $layer ]] && resolve_args+=(--layer "$layer")
resolved=$(python3 "$self_dir/layer.py" "${resolve_args[@]}") || exit 2
eval "$resolved"

cd "$repo"
# shellcheck disable=SC1091
source units/platform/state/shell/payload.bash
files=()
add_tree() {
  local tree=$1 path
  tree=$(realpath --relative-to="$repo" -- "$tree")
  if [[ -d $tree ]]; then
    while IFS= read -r -d '' path; do
      files+=("$path")
    done < <(find "$tree" -type f -print0)
  fi
}
add_tree "$LAYER_DIR"
add_tree "$SOURCE_DIR"
# The closure owner resolves every sibling layer's package closure, so a
# sibling table change is an input to its digest even though the table lives
# outside this layer directory.
if [[ ${CLOSURE:-0} == 1 && -n ${PACKAGES_FILE:-} ]]; then
  layers_root=$(dirname -- "$(dirname -- "$PACKAGES_FILE")")
  while IFS= read -r -d '' table; do
    [[ $table == "$PACKAGES_FILE" ]] && continue
    files+=("$(realpath --relative-to="$repo" -- "$table")")
  done < <(find "$layers_root" -mindepth 2 -maxdepth 2 -name packages.txt -type f -print0)
  # The closure owner subtracts the packages the bootc image already provides,
  # so changes to the host's static Containerfile, units or the layer table
  # change its payload too.
  add_tree "units/hosts/$host/image"
  add_tree "units/hosts/$host/state/systemd"
  add_tree "units/platform/state/systemd"
  if [[ -f units/hosts/$host/state/sysext/layers.toml ]]; then
    files+=("units/hosts/$host/state/sysext/layers.toml")
  fi
fi
for workflow in .github/workflows/publish-sysext.yml .github/workflows/publish.yml; do
  [[ -f $workflow ]] && files+=("$workflow")
done
if [[ -d units/platform/state/sysext ]]; then
  while IFS= read -r -d '' path; do
    files+=("$path")
  done < <(find units/platform/state/sysext -type f -print0)
fi
# The manifest's own source rows: a row may be authored outside the layer dir,
# so without this a row fix hashes equal to the release already published.
while IFS=$'\t' read -r source _dest; do
  [[ -n $source ]] || continue
  [[ $source == /* ]] || files+=("$source")
done < <(payload_rows "$PAYLOAD_MANIFEST")
printf '%s\0' "${files[@]}" | LC_ALL=C sort -zu |
  xargs -0 sha256sum | LC_ALL=C sort -k2 | sha256sum | cut -d' ' -f1
