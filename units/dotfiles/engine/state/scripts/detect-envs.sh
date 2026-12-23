#!/bin/sh
# Deterministic dotfiles profile selector and preflight.
#
# A machine's selection is the top-level `env` list in the gitignored
# <config>/miserc.local.toml beside the linked global config. mise reads it
# before any config, so every shell, shim and apply loads the same env-gated
# conf.d/<profile>/mise.<profile>.toml fragments. Fresh machines with no local
# selection seed it once from the host preset table in global/presets.toml;
# an existing selection is never overwritten by a preset change. An unknown
# host selects no profiles, so only the always-on common baseline applies.
# DOTFILES_ENVS or MISE_ENV is an explicit one-run override, and --save treats
# DOTFILES_ENVS as the operator's explicit reseed.
#
# Default mode prints the desired selection (explicit override, existing local
# selection, or fresh host preset). --save writes miserc.local.toml only when
# needed, exiting 3 when it wrote the selection, and otherwise preserves an
# existing selection. --check [envs] validates names, profile units/configs and
# conflicting dotfile targets without writing; without an argument it checks
# the effective selection (explicit override, then local selection, then none).
set -eu

usage() {
  printf 'usage: %s [--save | --check [envs]]\n' "$0" >&2
  exit 2
}

mode=query
check_given=
check_envs=
case ${1-} in
  '')
    [ $# -eq 0 ] || usage
    ;;
  --save)
    [ $# -eq 1 ] || usage
    mode=save
    ;;
  --check)
    [ $# -le 2 ] || usage
    mode=check
    if [ $# -eq 2 ]; then
      check_given=1
      check_envs=$2
    fi
    ;;
  *) usage ;;
esac

case $0 in */*) here=${0%/*} ;; *) here=. ;; esac
root=$(CDPATH='' cd -- "$here/.." && pwd -P)
group_root=$(CDPATH='' cd -- "$root/../.." && pwd -P)
units_root=$(CDPATH='' cd -- "$root/../../.." && pwd -P)
config=${MISE_CONFIG_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/mise}
local_file=$config/miserc.local.toml
presets_file=$root/global/presets.toml
base_dotfiles=$root/global/conf.d/dotfiles.toml

fail() {
  printf 'detect-envs: %s\n' "$*" >&2
  exit 1
}

platform_env() {
  case $1 in
    unix | linux | macos | windows) return 0 ;;
    unix-* | linux-* | macos-* | windows-*) return 0 ;;
  esac
  return 1
}

is_profile() {
  case $1 in
    common | personal | work | desktop-linux | desktop-macos) return 0 ;;
  esac
  return 1
}

has_env_table() {
  awk '
        /^[[:space:]]*\[\[?[[:space:]]*env([[:space:].]|\])/ { found = 1 }
        END { exit !found }
    ' "$1"
}

selection_from_file() {
  [ -f "$1" ] || return 1
  found=$(awk '
        /^[[:space:]]*\[/ { table = 1 }
        !table && /^[[:space:]]*env[[:space:]]*=/ { print 1; exit }
    ' "$1")
  [ -n "$found" ] || return 1
  raw=$(awk '
        /^[[:space:]]*\[/ { table = 1 }
        !table && /^[[:space:]]*env[[:space:]]*=/ {
            line = $0
            sub(/#.*/, "", line)
            sub(/^[^=]*=[[:space:]]*/, "", line)
            if (line !~ /^\[/ || line !~ /\]/) { print "INVALID"; exit }
            sub(/^\[/, "", line)
            sub(/\].*$/, "", line)
            n = split(line, parts, ",")
            out = ""
            for (i = 1; i <= n; i++) {
                gsub(/[[:space:]"]/, "", parts[i])
                if (parts[i] != "") out = (out == "" ? parts[i] : out "," parts[i])
            }
            print out
            exit
        }
    ' "$1")
  if [ "$raw" = INVALID ]; then return 2; fi
  printf '%s\n' "$raw"
  return 0
}

explicit_selection() {
  if [ "${DOTFILES_ENVS+x}" = x ]; then
    printf '%s\n' "${DOTFILES_ENVS}"
    return 0
  fi
  if [ -n "${MISE_ENV-}" ]; then
    printf '%s\n' "${MISE_ENV}"
    return 0
  fi
  return 1
}

host_name() {
  name=
  if command -v hostname >/dev/null 2>&1; then
    name=$(hostname -s 2>/dev/null || hostname 2>/dev/null) || name=
  fi
  if [ -z "$name" ]; then
    name=$(uname -n 2>/dev/null || true)
  fi
  printf '%s\n' "${name%%.*}"
}

preset_for_host() {
  host=$1
  [ -f "$presets_file" ] || return 1
  awk -v host="$host" '
    /^[[:space:]]*\[/ {
      in_hosts = ($0 ~ /^[[:space:]]*\[hosts\][[:space:]]*$/)
      next
    }
    in_hosts {
      line = $0
      sub(/^[[:space:]]*/, "", line)
      if (line == "") next
      key = line
      sub(/[[:space:]]*=.*$/, "", key)
      if (key != host) next
      sub(/^[^=]*=[[:space:]]*/, "", line)
      sub(/#.*/, "", line)
      if (line !~ /^\[/ || line !~ /\]/) { bad = 1; exit 2 }
      sub(/^\[/, "", line)
      sub(/\].*$/, "", line)
      n = split(line, parts, ",")
      out = ""
      for (i = 1; i <= n; i++) {
        gsub(/[[:space:]"]/, "", parts[i])
        if (parts[i] != "") out = (out == "" ? parts[i] : out "," parts[i])
      }
      print out
      found = 1
      exit 0
    }
    END { if (bad) exit 2; if (!found) exit 1 }
  ' "$presets_file"
}

check_conflicts() {
  selected=$1
  set -- "$base_dotfiles"
  old_ifs=$IFS
  IFS=,
  for profile in $selected; do
    [ -n "$profile" ] || continue
    [ "$profile" = common ] && continue
    set -- "$@" "$root/global/conf.d/$profile/mise.$profile.toml"
  done
  IFS=$old_ifs
  if conflicts=$(awk '
        FNR == 1 { in_entries = 0 }
        /^[[:space:]]*\[/ {
            if ($0 ~ /^[[:space:]]*\[dotfile_groups\.[a-z-]+\.entries\]/) {
                group = $0
                sub(/^[[:space:]]*\[dotfile_groups\./, "", group)
                sub(/\.entries\].*$/, "", group)
                in_entries = 1
            } else {
                in_entries = 0
            }
            next
        }
        in_entries && /^[[:space:]]*"/ {
            target = $0
            sub(/^[[:space:]]*"/, "", target)
            sub(/".*$/, "", target)
            if (!(target in owner)) {
                owner[target] = group
            } else if (owner[target] != group) {
                print owner[target] " and " group " both own " target
                exit 1
            }
        }
    ' "$@"); then
    return 0
  fi
  fail "conflicting dotfile target ownership: ${conflicts:-unknown conflict}"
}

validate_profiles() {
  raw=$1
  normalized=$(printf '%s' "$raw" | tr -d '[:space:]')
  seen=
  old_ifs=$IFS
  IFS=,
  # shellcheck disable=SC2086 # Intentional splitting: comma-separated set.
  set -- $normalized
  IFS=$old_ifs
  for profile; do
    [ -n "$profile" ] || continue
    if platform_env "$profile"; then
      fail "$profile is a reserved platform environment name (auto_env loads the platform config; select dotfiles profiles: common, personal, work, desktop-linux, desktop-macos)"
    fi
    if ! is_profile "$profile"; then
      fail "unknown profile $profile; known profiles are common, personal, work, desktop-linux and desktop-macos"
    fi
    case ",$seen," in
      *",$profile,"*) fail "duplicate profile $profile in selection" ;;
    esac
    seen=${seen:+$seen,}$profile
    case $profile in
      common | personal)
        profile_unit=$group_root/$profile/unit.toml
        profile_home=$group_root/$profile/state/home
        profile_config=$group_root/$profile/state/mise.$profile.toml
        ;;
      desktop-linux)
        profile_unit=$units_root/hosts/laptop/unit.toml
        profile_home=$units_root/hosts/laptop/state/dotfiles/desktop-linux/home
        profile_config=$units_root/hosts/laptop/state/dotfiles/desktop-linux/mise.desktop-linux.toml
        ;;
      desktop-macos | work)
        profile_unit=$units_root/hosts/work/unit.toml
        profile_home=$units_root/hosts/work/state/dotfiles/$profile/home
        profile_config=$units_root/hosts/work/state/dotfiles/$profile/mise.$profile.toml
        ;;
    esac
    case $profile in
      common) ;;
      *)
        [ -f "$profile_unit" ] ||
          fail "missing profile unit: $profile_unit"
        [ -d "$profile_home" ] ||
          fail "missing profile payload: $profile_home"
        [ -f "$profile_config" ] ||
          fail "missing profile config: $profile_config"
        [ -f "$root/global/conf.d/$profile/mise.$profile.toml" ] ||
          fail "missing profile fragment: $root/global/conf.d/$profile/mise.$profile.toml"
        ;;
    esac
  done
  [ -f "$group_root/common/unit.toml" ] ||
    fail "missing profile unit: $group_root/common/unit.toml"
  [ -d "$group_root/common/state/home" ] ||
    fail "missing profile payload: $group_root/common/state/home"
  [ -f "$group_root/common/state/mise.common.toml" ] ||
    fail "missing profile config: $group_root/common/state/mise.common.toml"
  [ -f "$base_dotfiles" ] ||
    fail "missing engine dotfiles config: $base_dotfiles"
  grep -q '^\[dotfile_groups\.common\]' "$base_dotfiles" ||
    fail "missing always-on common dotfile group in $base_dotfiles"
  check_conflicts "$seen"
  printf '%s\n' "$seen"
}

ensure_no_env_table() {
  if [ -f "$1" ] && has_env_table "$1"; then
    fail "$1 has an [env] table; move it to config.local.toml so the top-level env list can hold the profile selection"
  fi
}

read_local_selection() {
  if raw=$(selection_from_file "$local_file"); then
    printf '%s\n' "$raw"
    return 0
  else
    status=$?
  fi
  if [ "$status" -eq 1 ]; then return 1; fi
  return 2
}

resolve_query() {
  if explicit=$(explicit_selection); then
    validate_profiles "$explicit"
    return
  fi
  if raw=$(read_local_selection); then
    validate_profiles "$raw"
    return
  else
    status=$?
  fi
  [ "$status" -eq 2 ] && fail "invalid env selection in $local_file"
  host=$(host_name)
  if preset=$(preset_for_host "$host"); then
    validate_profiles "$preset"
    return
  else
    status=$?
  fi
  [ "$status" -eq 1 ] || fail "invalid preset entry for $host in $presets_file"
  validate_profiles ""
}

save_selection() {
  if explicit=$(explicit_selection); then
    desired=$(validate_profiles "$explicit")
  else
    if raw=$(read_local_selection); then
      validate_profiles "$raw" >/dev/null
      exit 0
    else
      status=$?
    fi
    [ "$status" -eq 2 ] && fail "invalid env selection in $local_file"
    host=$(host_name)
    if preset=$(preset_for_host "$host"); then
      desired=$(validate_profiles "$preset")
    else
      status=$?
      [ "$status" -eq 1 ] || fail "invalid preset entry for $host in $presets_file"
      desired=$(validate_profiles "")
    fi
  fi
  existing=
  have_existing=0
  if raw=$(selection_from_file "$local_file"); then
    have_existing=1
    existing=$(printf '%s' "$raw" | tr -d '[:space:]')
  else
    status=$?
    [ "$status" -eq 1 ] || fail "invalid env selection in $local_file"
  fi
  desired=$(printf '%s' "$desired" | tr -d '[:space:]')
  if [ "$have_existing" -eq 1 ] && [ "$existing" = "$desired" ]; then
    exit 0
  fi
  if [ -z "$desired" ]; then
    line='env = []'
  else
    line="env = [$(printf '%s' "$desired" | sed 's/,/", "/g; s/^/"/; s/$/"/')]"
  fi
  mkdir -p "$config" || fail "could not create $config"
  tmp=$(mktemp "$local_file.XXXXXX") || fail "could not create a temporary selection file"
  if [ -f "$local_file" ]; then
    awk -v line="$line" '
      !done && !table && /^[[:space:]]*env[[:space:]]*=/ { print line; done = 1; next }
      /^[[:space:]]*\[/ {
        if (!done) { print line; done = 1 }
        table = 1
      }
      { print }
      END { if (!done) print line }
    ' "$local_file" >"$tmp" || {
      rm -f "$tmp"
      fail "could not update $local_file"
    }
  else
    printf '%s\n' "$line" >"$tmp" || {
      rm -f "$tmp"
      fail "could not write $local_file"
    }
  fi
  mv -f "$tmp" "$local_file" || {
    rm -f "$tmp"
    fail "could not replace $local_file"
  }
  exit 3
}

ensure_no_env_table "$local_file"

if [ "$mode" = save ]; then
  save_selection
fi

if [ "$mode" = check ]; then
  if [ -n "$check_given" ]; then
    validate_profiles "$check_envs" >/dev/null
  elif explicit=$(explicit_selection); then
    validate_profiles "$explicit" >/dev/null
  elif raw=$(read_local_selection); then
    validate_profiles "$raw" >/dev/null
  else
    status=$?
    [ "$status" -eq 1 ] || fail "invalid env selection in $local_file"
    validate_profiles "" >/dev/null
  fi
  exit 0
fi

resolve_query
