#!/usr/bin/env bash
# Ensure the coding agent owns one private 65536-ID subordinate range in both
# /etc/subuid and /etc/subgid. An existing valid range is adopted; a malformed
# or overlapping range fails closed and requires the explicit runbook migration.
set -euo pipefail

account=agent
size=65536
first_start=524288
subuid_file=${PRINCIPALS_SUBUID_FILE:-/etc/subuid}
subgid_file=${PRINCIPALS_SUBGID_FILE:-/etc/subgid}
usermod_bin=${PRINCIPALS_USERMOD_BIN:-usermod}

die() {
  printf 'principals-subuid: %s\n' "$*" >&2
  exit 1
}

valid_range() { # file
  local file=$1 rows start count
  [[ -f $file ]] || return 1
  rows=$(awk -F: -v user="$account" '
    $1 == user { n++; s = $2; c = $3 }
    END {
      if (n > 1) exit 2
      if (n == 1) print s ":" c
    }' "$file") || die "$file has more than one $account row"
  [[ -n $rows ]] || return 1
  start=${rows%%:*}
  count=${rows#*:}
  [[ $start =~ ^[0-9]+$ && $count =~ ^[0-9]+$ ]] ||
    die "$file has a malformed $account range"
  [[ $count -eq $size ]] ||
    die "$file gives $account $count IDs; expected $size; fix it with the runbook migration"
  awk -F: -v user="$account" -v s="$start" -v n="$count" '
      $1 != user {
        rs = $2 + 0
        rn = $3 + 0
        if (rs < s + n && rs + rn > s) bad = 1
      }
      END { exit bad ? 1 : 0 }' "$file" ||
    die "$file gives $account a range overlapping another account"
}

free_start() { # file
  local file=$1 start=$first_start
  until awk -F: -v s="$start" -v n="$size" '
      {
        rs = $2 + 0
        rn = $3 + 0
        if (rs < s + n && rs + rn > s) bad = 1
      }
      END { exit bad ? 1 : 0 }' "$file"; do
    start=$((start + size))
    ((start < 4294967296)) || die "no free 65536-ID block remains in $file"
  done
  printf '%s\n' "$start"
}

ensure_range() { # file kind
  local file=$1 kind=$2 start
  [[ -e $file ]] || install -m 0644 /dev/null "$file"
  if valid_range "$file"; then
    return 0
  fi
  start=$(free_start "$file")
  "$usermod_bin" "--add-${kind}s" "$start-$((start + size - 1))" "$account"
  valid_range "$file" ||
    die "usermod did not write a valid $kind range for $account"
}

ensure_range "$subuid_file" subuid
ensure_range "$subgid_file" subgid
