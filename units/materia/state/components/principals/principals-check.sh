#!/usr/bin/env bash
# Fail-closed live drift check for the principals component. It compares NSS,
# group membership, home ownership and ACLs, linger and subuid ranges against
# the declarations and fails on a mismatch instead of changing account state.
set -euo pipefail

conf=${PRINCIPALS_CONF:-/var/lib/materia/components/principals/principals.conf}
subuid_file=${PRINCIPALS_SUBUID_FILE:-/etc/subuid}
subgid_file=${PRINCIPALS_SUBGID_FILE:-/etc/subgid}
failures=0
accounts=()

fail() {
  printf 'principals-check: %s\n' "$*" >&2
  failures=$((failures + 1))
}

acl_has() { # text line
  grep -Fqx -- "$2" <<<"$1"
}

acl_rejects() { # text regex message
  if grep -Eq -- "$2" <<<"$1"; then
    fail "$3"
  fi
}

check_home() { # account uid gid home
  local account=$1 uid=$2 gid=$3 home=$4 info acl named
  info=$(stat -c '%F %u %g' -- "$home" 2>/dev/null) ||
    {
      fail "$account home $home is missing"
      return
    }
  [[ ${info%% *} == directory ]] || fail "$account home $home is not a directory"
  [[ $(awk '{print $2 ":" $3}' <<<"$info") == "$uid:$gid" ]] ||
    fail "$account home $home is owned $(awk '{print $2 ":" $3}' <<<"$info"), expected $uid:$gid"
  acl=$(getfacl -cp -- "$home" 2>/dev/null) ||
    {
      fail "$account home $home ACL cannot be read"
      return
    }
  acl_has "$acl" "user::rwx" || fail "$account home $home owner has no rwx mode"
  acl_has "$acl" "group::---" || fail "$account home $home group bits are not private"
  acl_has "$acl" "other::---" || fail "$account home $home other bits are not private"
  acl_rejects "$acl" '^(default:)?group:[^:]' "$account home $home has an unexpected named group"
  if [[ $account == agent ]]; then
    acl_has "$acl" "user:smores:r-x" ||
      fail "$account home $home lacks the owner read-only ACL"
    acl_has "$acl" "mask::r-x" ||
      fail "$account home $home lacks the effective read-only access mask"
    acl_has "$acl" "default:user:smores:r-x" ||
      fail "$account home $home lacks the owner read-only default ACL"
    acl_has "$acl" "default:mask::r-x" ||
      fail "$account home $home lacks the effective read-only default mask"
    acl_has "$acl" "default:user::rwx" ||
      fail "$account home $home lacks the default owner mode"
    acl_rejects "$acl" '^(default:)?user:[^:]+$' "$account home $home has an unexpected named user"
    named=$(grep -E '^(default:)?user:' <<<"$acl" | grep -Ev '^(default:)?user::|^(default:)?user:smores:r-x$' || true)
    [[ -z $named ]] || fail "$account home $home has unexpected user ACL: $named"
    acl_has "$acl" "default:group::---" || fail "$account home $home default group bits are not private"
    acl_has "$acl" "default:other::---" || fail "$account home $home default other bits are not private"
  else
    acl_rejects "$acl" '^(default:)?user:[^:]' "$account home $home has an unexpected named user"
    acl_rejects "$acl" '^default:' "$account home $home has unexpected default ACLs"
  fi
}

grant_acl=
check_grant() { # path required-line...
  local path=$1 acl line
  shift
  acl=$(getfacl -cp -- "$path" 2>/dev/null) ||
    {
      fail "$path ACL cannot be read"
      grant_acl=
      return
    }
  grant_acl=$acl
  for line in "$@"; do
    acl_has "$acl" "$line" || fail "$path lacks ACL entry $line"
  done
}

check_subid() { # file label
  local file=$1 label=$2 rows start count
  rows=$(awk -F: -v user=agent '$1 == user { n++; print $2 ":" $3 } END { if (n != 1) exit 2 }' "$file" 2>/dev/null) ||
    {
      fail "$file does not carry exactly one agent $label range"
      return
    }
  start=${rows%%:*}
  count=${rows#*:}
  if [[ ! $start =~ ^[0-9]+$ || ! $count =~ ^[0-9]+$ ]]; then
    fail "$file has a malformed agent $label range"
    return
  fi
  [[ $count -eq 65536 ]] || fail "$file gives agent $count $label IDs, expected 65536"
  if ! awk -F: -v s="$start" -v n="$count" '
    $1 != "agent" {
      rs = $2 + 0
      rn = $3 + 0
      if (rs < s + n && rs + rn > s) bad = 1
    }
    END { exit bad ? 1 : 0 }' "$file"; then
    fail "$file agent $label range overlaps another account"
  fi
}

while IFS= read -r line; do
  [[ -z $line || $line == \#* ]] && continue
  if [[ $line =~ ^g[[:space:]]+([^[:space:]]+)[[:space:]]+([0-9]+)$ ]]; then
    group=${BASH_REMATCH[1]}
    want_gid=${BASH_REMATCH[2]}
    entry=$(getent group "$group" 2>/dev/null) || entry=
    if [[ -z $entry ]]; then
      fail "group $group is missing"
    else
      IFS=: read -r g_name _ g_gid _ <<<"$entry"
      [[ $g_name == "$group" && $g_gid == "$want_gid" ]] ||
        fail "group $group has gid $g_gid, expected $want_gid"
    fi
    continue
  fi
  if [[ $line =~ ^u[[:space:]]+([^[:space:]]+)[[:space:]]+([0-9]+):([0-9]+)[[:space:]]+\"([^\"]*)\"[[:space:]]+([^[:space:]]+)[[:space:]]+([^[:space:]]+)$ ]]; then
    account=${BASH_REMATCH[1]}
    want_uid=${BASH_REMATCH[2]}
    want_gid=${BASH_REMATCH[3]}
    want_home=${BASH_REMATCH[5]}
    want_shell=${BASH_REMATCH[6]}
    accounts+=("$account")
    entry=$(getent passwd "$account" 2>/dev/null) || entry=
    if [[ -z $entry ]]; then
      fail "account $account is missing"
      continue
    fi
    IFS=: read -r p_name _ p_uid p_gid _ p_home p_shell <<<"$entry"
    [[ $p_name == "$account" && $p_uid == "$want_uid" ]] ||
      fail "account $account has uid $p_uid, expected $want_uid"
    [[ $p_gid == "$want_gid" ]] ||
      fail "account $account has primary gid $p_gid, expected $want_gid"
    [[ $p_home == "$want_home" ]] ||
      fail "account $account has home $p_home, expected $want_home"
    [[ $p_shell == "$want_shell" ]] ||
      fail "account $account has shell $p_shell, expected $want_shell"
    [[ $want_uid == "$want_gid" ]] ||
      fail "account $account declares a different uid and gid: $want_uid:$want_gid"
    groups=$(id -G "$account" 2>/dev/null) || groups=
    read -r -a group_list <<<"$groups"
    if [[ ${#group_list[@]} -ne 1 || ${group_list[0]} != "$want_gid" ]]; then
      fail "account $account has groups '$groups', expected only private gid $want_gid"
    fi
    check_home "$account" "$want_uid" "$want_gid" "$want_home"
    continue
  fi
  fail "unrecognized principals.conf line: $line"
done <"$conf"

[[ ${#accounts[@]} -gt 0 ]] || fail "principals.conf declares no accounts"

check_grant /var/home/smores \
  "user::rwx" "user:agent:--x" "mask::--x" "group::---" "other::---"
owner_acl=$grant_acl
[[ -z $owner_acl ]] || acl_rejects "$owner_acl" '^default:' "/var/home/smores has unexpected default ACLs"

check_grant /var/home/smores/Documents \
  "user::rwx" "user:agent:rwx" "group::---" "other::---" "mask::rwx" \
  "default:user::rwx" "default:user:agent:rwx" "default:user:smores:rwx" \
  "default:group::---" "default:other::---" "default:mask::rwx"
doc_acl=$grant_acl
if [[ -n $doc_acl ]]; then
  unexpected=$(grep -E '^(default:)?user:' <<<"$doc_acl" |
    grep -Ev '^(default:)?user::|^(default:)?user:agent:rwx|^default:user:smores:rwx' || true)
  [[ -z $unexpected ]] || fail "/var/home/smores/Documents has unexpected user ACL: $unexpected"
fi

if stat -c '%F' -- /var/home/agent/.local/share/containers >/dev/null 2>&1; then
  store_acl=$(getfacl -cp -- /var/home/agent/.local/share/containers 2>/dev/null) ||
    store_acl=
  [[ -n $store_acl ]] || fail "container store ACL cannot be read"
  acl_rejects "$store_acl" '^(default:)?(user|group):[^:]' \
    "container store retains an inherited or named ACL"
  acl_rejects "$store_acl" '^default:' "container store retains a default ACL"
fi

linger=$(stat -c '%a %u %g' -- /var/lib/systemd/linger/agent 2>/dev/null) ||
  linger=
[[ $linger == "644 0 0" ]] ||
  fail "linger file /var/lib/systemd/linger/agent is '${linger:-missing}', expected 644 0 0"

if printf '%s\n' "${accounts[@]}" | grep -Fqx agent; then
  check_subid "$subuid_file" subuid
  check_subid "$subgid_file" subgid
fi

if ((failures > 0)); then
  printf 'principals-check: %d finding(s)\n' "$failures" >&2
  exit 1
fi
printf 'principals-check: principals match declarations\n'
