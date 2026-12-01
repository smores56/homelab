#!/usr/bin/env bash
# The tenant's converge program: make the host match `homelab-apps` main.
#
#   apps-sync sync
#
# One run: take the lock, resolve the tenant tip, and if it differs from the
# commit this host last converged to, fetch that tree, validate and render it,
# write every unit and the plan, and start, restart or remove as the tenant.
# Convergence is total -- any tree change restarts every planned app -- because a
# differential restart needs a record of what was restarted, and a record that
# can lag a crash is the thing this program exists without. The marker is written
# last for the same reason: a run that dies anywhere earlier leaves the previous
# commit recorded, so the next tick converges again instead of trusting it.
#
# The marker records convergence, not health: a container that starts and then
# dies is the probe's business, and recovery is the next tenant commit. Nothing
# here reverts, and `podman auto-update --rollback` covers only an image that
# fails to start.
#
# Images are not its business: the rendered units carry a tag and
# `AutoUpdate=registry`, and `podman auto-update` moves them independently.
set -euo pipefail

self_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)

_smolib=$self_dir/lib/log.sh
[[ -r $_smolib ]] || _smolib=/usr/libexec/lib/log.sh
# shellcheck source=/dev/null
source "$_smolib"

usage() {
  printf 'usage: apps-sync sync\n' >&2
  exit 2
}

run_dir=${DEPLOY_RUN_DIR:-/run/smortress-deploy}
lock_wait=${DEPLOY_LOCK_WAIT:-900}
work_root=${DEPLOY_WORK_DIR:-/var/lib/homelab/deploy/work}
plan_file=${DEPLOY_PLAN_FILE:-/var/lib/homelab/apps/plan.json}
marker=${DEPLOY_MARKER:-/var/lib/homelab/apps/commit}
tip_url=${DEPLOY_APPS_TIP_URL:-https://api.github.com/repos/smores56/homelab-apps/commits/main}
fetch_timeout=${DEPLOY_FETCH_TIMEOUT:-120}
tenant_secrets=${DEPLOY_TENANT_SECRETS:-}
tenant_user=${DEPLOY_APPS_USER:-apps}
ingress_unit=${DEPLOY_INGRESS_UNIT:-smortress-apps-ingress-reconcile}
curl_bin=${DEPLOY_CURL_BIN:-curl}
tar_bin=${DEPLOY_TAR_BIN:-tar}

# The tenant's manager reads the user-scope generator, never the system one; a
# converge that wrote the system directory would install units the user manager
# cannot see.
tenant_home() {
  local home
  home=$(getent passwd "$tenant_user" 2>/dev/null | cut -d: -f6) || home=""
  printf '%s\n' "${home:-${DEPLOY_APPS_HOME:-/var/home/apps}}"
}
unit_dir=${DEPLOY_UNIT_DIR:-$(tenant_home)/.config/containers/systemd}

work=
trap 'rm -rf -- "${work:-}"' EXIT

take_lock() {
  install -d -m 0700 "$run_dir"
  exec {lock_fd}>"$run_dir/deploy.lock"
  flock -w "$lock_wait" "$lock_fd" || {
    warn "another sync holds $run_dir/deploy.lock"
    return 1
  }
}

# A work directory can survive a kill and holds the rendered tree; one older
# than an hour belongs to no live run.
sweep_work() {
  [[ -d $work_root ]] || return 0
  find "$work_root" -mindepth 1 -maxdepth 1 -type d -mmin +60 -exec rm -rf {} + 2>/dev/null || true
}

apps_tip() {
  local doc tip
  doc=$("$curl_bin" --fail --silent --show-error --max-time 30 \
    -H 'Accept: application/vnd.github+json' "$tip_url") || return 1
  tip=$(jq -r '.sha // ""' <<<"$doc" 2>/dev/null) || return 1
  [[ $tip =~ ^[0-9a-f]{40}$ ]] || return 1
  printf '%s\n' "$tip"
}

fetch_tree() { # <commit> <dir>
  local archive=$2/tree.tar.gz dirs
  "$curl_bin" --fail --silent --show-error --location --max-time "$fetch_timeout" \
    -o "$archive" "${DEPLOY_APPS_TARBALL_URL:-https://codeload.github.com/smores56/homelab-apps/tar.gz/$1}" || return 1
  "$tar_bin" --no-same-owner -xzf "$archive" -C "$2" || return 1
  mapfile -t dirs < <(find "$2" -mindepth 1 -maxdepth 1 -type d)
  # codeload answers with exactly one top-level directory. A second one is not a
  # tenant tree, and guessing which is would validate and install the wrong one.
  ((${#dirs[@]} == 1)) || {
    warn "expected one directory in the archive, found ${#dirs[@]}"
    return 1
  }
  # A tree without `apps/` is a mistyped root or half an extraction, and the
  # renderer would fold it into an empty plan this program would then apply as a
  # teardown. An operator who means to empty the tenant leaves the directory.
  [[ -d ${dirs[0]}/apps ]] || {
    warn "${dirs[0]} has no apps/ directory"
    return 1
  }
  printf '%s\n' "${dirs[0]}"
}

schema_bin() {
  if [[ -n ${DEPLOY_SCHEMA_BIN:-} ]]; then
    printf '%s\n' "$DEPLOY_SCHEMA_BIN"
  elif [[ -x $self_dir/apps-schema.py ]]; then
    printf '%s\n' "$self_dir/apps-schema.py"
  else
    printf '%s\n' /usr/libexec/apps-schema
  fi
}

# `--allow-empty` is the deploy's alone: an `apps/` an operator emptied is a
# tenant they meant to empty, and without the flag the last app could never be
# removed. `fetch_tree` is what keeps a broken tree from arriving as empty.
render_tree() { # <tree> <out>
  local -a args=(render --root "$1" --out "$2" --allow-empty)
  [[ -n $tenant_secrets && -r $tenant_secrets ]] && args+=(--secrets "$tenant_secrets")
  "$(schema_bin)" "${args[@]}"
}

# The plan is what this program converges to; an unreadable one must fail before
# a unit is touched, never read as "no apps" and applied as a teardown.
plan_apps() { # <plan file>
  local doc
  doc=$(jq -e -r '(.apps | type) == "object"' "$1" >/dev/null 2>&1 &&
    jq -r '.apps | keys[]' "$1") || return 1
  printf '%s\n' "$doc"
}

# The tenant's manager is reached the one way a system unit may reach it: no
# captured stdout, which would make sd-bus fall back to `systemd-run --pipe`.
user_ctl() {
  if [[ -n ${DEPLOY_USER_CTL:-} ]]; then
    "$DEPLOY_USER_CTL" "$@"
    return
  fi
  runuser -u "$tenant_user" -- env -u DBUS_SESSION_BUS_ADDRESS \
    XDG_RUNTIME_DIR="/run/user/$(id -u "$tenant_user")" systemctl --user "$@"
}

system_ctl() {
  if [[ -n ${DEPLOY_SYSTEM_CTL:-} ]]; then
    "$DEPLOY_SYSTEM_CTL" "$@"
    return
  fi
  systemctl "$@"
}

install_units() { # <render dir>
  local file
  install -d -m 0755 "$unit_dir"
  for file in "$1"/*.container "$1"/*.network; do
    [[ -e $file ]] || continue
    install -m 0644 -- "$file" "$unit_dir/$(basename -- "$file")"
  done
  install -d -m 0755 "$(dirname -- "$plan_file")"
  install -m 0644 -- "$1/plan.json" "$plan_file"
}

# A file this platform did not render is an operator's, and a converge that
# deleted it would be a converge that edits the host.
rendered_file() { # <file>
  IFS= read -r first <"$1" 2>/dev/null || true
  [[ ${first:-} == '# Rendered from apps/'* ]]
}

# Names reach `systemctl --user` as argv, so one starting with `-` would be read
# as an option; the plan's own names are validated by the schema, and this is the
# guard for a name taken from a directory listing.
name_ok() {
  [[ $1 =~ ^[a-z][a-z0-9-]{0,29}$ ]]
}

in_list() { # <needle> <haystack...>
  local needle=$1 item
  shift
  for item in "$@"; do
    [[ $item == "$needle" ]] && return 0
  done
  return 1
}

# A unit the plan no longer defines is stopped and removed. A failed disable is
# not fatal: the file still goes, and the next daemon-reload drops the generated
# unit. Aborting here would wedge every later tick on one unit systemd refuses.
remove_departed() { # <render dir> <planned...>
  local render=$1 file name
  shift
  for file in "$unit_dir"/*.container; do
    [[ -e $file ]] || continue
    name=$(basename -- "$file" .container)
    rendered_file "$file" || {
      warn "leaving $file, which this platform did not render"
      continue
    }
    name_ok "$name" || {
      warn "refusing the unit name '$name'"
      continue
    }
    in_list "$name" "$@" && continue
    user_ctl disable --now "$name.service" ||
      warn "could not disable $name.service; removing its unit anyway"
    rm -f -- "$file"
  done
  for file in "$unit_dir"/*.network; do
    [[ -e $file ]] || continue
    [[ -e $render/$(basename -- "$file") ]] && continue
    rendered_file "$file" || continue
    rm -f -- "$file"
  done
}

converge() { # <render dir>
  local planned_doc installed_file
  local -a planned=()
  planned_doc=$(plan_apps "$1/plan.json") || {
    warn "cannot read the plan at $plan_file"
    return 1
  }
  [[ -n $planned_doc ]] && mapfile -t planned <<<"$planned_doc"
  install_units "$1"
  user_ctl daemon-reload
  for installed_file in "${planned[@]}"; do
    user_ctl enable --now "$installed_file.service"
    user_ctl restart "$installed_file.service"
  done
  remove_departed "$1" "${planned[@]}"
  system_ctl restart "$ingress_unit"
  count=${#planned[@]}
}

write_marker() { # <commit>
  local tmp
  install -d -m 0755 "$(dirname -- "$marker")"
  tmp=$(mktemp "$(dirname -- "$marker")/.commit.XXXXXX")
  printf '%s\n' "$1" >"$tmp"
  mv -f -- "$tmp" "$marker"
}

count=0

sync() {
  local tip tree
  take_lock
  sweep_work
  tip=$(apps_tip) || {
    warn "cannot resolve the tenant tip from $tip_url"
    return 1
  }
  if [[ -f $marker ]] && [[ $(<"$marker") == "$tip" ]]; then
    say "homelab-apps $tip is already applied"
    return 0
  fi
  install -d -m 0700 "$work_root"
  work=$(mktemp -d "$work_root/run.XXXXXX")
  tree=$(fetch_tree "$tip" "$work") || return 1
  render_tree "$tree" "$work/render"
  # Not `|| return 1`: a `||` list turns errexit off for the whole function, and
  # a failure inside converge would be swallowed until the marker.
  converge "$work/render"
  write_marker "$tip"
  say "converged $count apps at homelab-apps $tip"
}

(($# == 1)) || usage
case $1 in
  sync) sync ;;
  *) usage ;;
esac
