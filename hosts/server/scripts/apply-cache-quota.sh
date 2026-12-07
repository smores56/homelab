#!/usr/bin/env bash
# Apply the cache root's project quotas (SDLC #1380 T2).
#
# The cache root is rebuildable and never enters a snapshot, so its writers are
# bounded by ZFS project quotas on the directories that can grow without the
# operator choosing their size. The table names the paths and the bytes; this
# script stamps the stable project id, sets the inherit flag recursively and
# sets `projectquota@<id>` on the containing cache dataset.
#
#   apply-cache-quota            apply what differs, verify the rest
#   apply-cache-quota --check    report drift without writing anything
#
# Paths are table paths even when CACHE_ROOT roots them somewhere else for a
# test; the table lookup never depends on the live prefix.
# shellcheck disable=SC2154  # the table and its helpers come from storage-layout.sh
set -euo pipefail

here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
layout=${STORAGE_LAYOUT:-$here/storage-layout}
[[ -r $layout ]] || layout=$layout.sh
# shellcheck source=/dev/null
source "$layout"

zfs_bin=${ZFS:-zfs}
cache_root=${CACHE_ROOT:-${lifecycle_mount[cache]}}
dataset=${CACHE_DATASET:-$(dataset_name cache)}
quota_re='^([0-9]+)([KMGT])$'

check=false
case ${1:-} in
  --check) check=true ;;
  '') ;;
  *)
    echo "usage: apply-cache-quota [--check]" >&2
    exit 2
    ;;
esac

fail() {
  echo "apply-cache-quota: $*" >&2
  exit 1
}

quota_bytes() {
  local value=$1 number unit
  [[ $value =~ $quota_re ]] || return 1
  number=${BASH_REMATCH[1]}
  unit=${BASH_REMATCH[2]}
  # Bound before multiplying: an oversized count would wrap in 64-bit
  # arithmetic and turn a quota into zero, i.e. no quota at all.
  ((number > 0 && number <= 1024 * 1024)) || return 1
  case $unit in
    K) number=$((number * 1024)) ;;
    M) number=$((number * 1024 ** 2)) ;;
    G) number=$((number * 1024 ** 3)) ;;
    T) number=$((number * 1024 ** 4)) ;;
  esac
  printf '%s\n' "$number"
}

# The table paths, in a deterministic order. Only cache rows are this script's.
paths=()
while IFS= read -r path; do
  [[ -n $path ]] || continue
  paths+=("$path")
done < <(
  for path in "${!project_quota[@]}"; do
    [[ $(path_class_for "$path") == cache ]] && printf '%s\n' "$path"
  done | LC_ALL=C sort
)
((${#paths[@]} > 0)) || fail "the storage table declares no cache project quota"

"$zfs_bin" list -H -o name "$dataset" >/dev/null 2>&1 ||
  fail "dataset $dataset does not exist"

if [[ -z ${CACHE_ROOT:-} ]] && ! mountpoint -q "$cache_root"; then
  fail "$cache_root is not a mountpoint; refusing to stamp an empty tree"
fi

problems=0
report() {
  problems=$((problems + 1))
  echo "apply-cache-quota: $*" >&2
}

exact_prop() { # property dataset -> exact bytes (0 when unset)
  "$zfs_bin" get -H -p -o value "$1" "$2"
}

dir_project() { # dir -> "<id> <flag>"
  "$zfs_bin" project -d "$1" | awk 'NR == 1 { print $1, $2 }'
}

live_path() { # table path
  local path=$1
  if [[ -n ${CACHE_ROOT:-} ]]; then
    printf '%s%s\n' "$CACHE_ROOT" "${path#"${lifecycle_mount[cache]}"}"
  else
    printf '%s\n' "$path"
  fi
}

for table_path in "${paths[@]}"; do
  path=$(live_path "$table_path")
  bytes=$(quota_bytes "$(project_quota_for "$table_path")") ||
    fail "invalid quota for $table_path: $(project_quota_for "$table_path")"
  project=$(project_id_for "$table_path") ||
    fail "no project id declared for $table_path"
  [[ $project =~ ^[0-9]+$ ]] || fail "invalid project id for $table_path: $project"

  if [[ ! -d $path ]]; then
    if $check; then
      report "$table_path: directory is missing"
      continue
    fi
    install -d -m "$(path_mode_for "$table_path")" "$path" ||
      fail "could not create $path"
    if ((EUID == 0)); then
      chown "$(path_owner_for "$table_path")" "$path" ||
        fail "could not chown $path"
    fi
  fi

  # `zfs project -d` prints P for an explicitly stamped directory and I for an
  # inherited one; both are stamped. The recursive inherit guard is the walk.
  read -r current_id current_flag < <(dir_project "$path") || true
  if [[ $current_id != "$project" || ($current_flag != P && $current_flag != I) ]]; then
    if $check; then
      report "$table_path: project id is $current_id/${current_flag:--}, want $project/P"
    else
      "$zfs_bin" project -p "$project" -r -s "$path" ||
        fail "could not assign project $project to $path"
    fi
  fi

  got=$(exact_prop "projectquota@$project" "$dataset") ||
    fail "could not read the project quota for $table_path"
  if [[ $got != "$bytes" ]]; then
    if $check; then
      report "$table_path: project quota is $got, want $bytes"
    else
      "$zfs_bin" set "projectquota@$project=$bytes" "$dataset" ||
        fail "could not set the project quota for $table_path"
    fi
  fi

  if $check; then
    if ! drift=$("$zfs_bin" project -c -p "$project" -r "$path"); then
      report "$table_path: could not check the project tree"
    elif [[ -n $drift ]]; then
      report "$table_path: project drift under $(printf '%s\n' "$drift" | head -1)"
    fi
  fi
done

if $check; then
  ((problems == 0)) || exit 1
  echo "apply-cache-quota: all ${#paths[@]} cache paths match"
else
  ((problems == 0)) || exit 1
  echo "apply-cache-quota: applied ${#paths[@]} cache paths under $dataset"
fi
