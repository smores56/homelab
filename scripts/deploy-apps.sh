#!/usr/bin/env bash
# The tenant's converge program: make the host match `homelab-apps` main.
#
#   deploy-apps <sync|status>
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
# dies is the probe's business. A probe failure is counted in the tenant state
# directory; the second consecutive failure converges the previous commit once,
# records what it reverted to, and pages with both SHAs. A failure after that
# revert pages and does not revert again, so a broken tip cannot flap. The
# previous commit is the one the marker held before the failing tip landed.
#
# Images are not its business: the rendered units carry a tag and
# `AutoUpdate=registry`, and `podman auto-update` moves them independently. A
# revert moves the commit, not the image, so a floated tag can stay moved; the
# page names that residual.
set -euo pipefail

self_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)

_smolib=$self_dir/lib/log.sh
[[ -r $_smolib ]] || _smolib=/usr/libexec/lib/log.sh
# shellcheck source=/dev/null
source "$_smolib"
_notifylib=$self_dir/lib/notify.sh
[[ -r $_notifylib ]] || _notifylib=/usr/libexec/lib/notify.sh
# shellcheck source=/dev/null
source "$_notifylib"

usage() {
  printf 'usage: deploy-apps <sync|status>\n' >&2
  exit 2
}

run_dir=${DEPLOY_RUN_DIR:-/run/deploy}
lock_wait=${DEPLOY_LOCK_WAIT:-240}
work_root=${DEPLOY_WORK_DIR:-/var/lib/homelab/deploy/work}
plan_file=${DEPLOY_PLAN_FILE:-/var/lib/homelab/apps/plan.json}
marker=${DEPLOY_MARKER:-/var/lib/homelab/apps/commit}
# The revert state lives beside the marker, on the dataset the unit may write.
state_dir=${DEPLOY_STATE_DIR:-$(dirname -- "$marker")}
previous_file=$state_dir/previous
failures_file=$state_dir/probe-failures
reverted_from_file=$state_dir/reverted-from
reverted_to_file=$state_dir/reverted-to
tip_url=${DEPLOY_APPS_TIP_URL:-https://api.github.com/repos/smores56/homelab-apps/commits/main}
fetch_timeout=${DEPLOY_FETCH_TIMEOUT:-120}
tenant_user=${DEPLOY_APPS_USER:-apps}
ingress_unit=${DEPLOY_INGRESS_UNIT:-apps-ingress-reconcile}
quota_unit=${DEPLOY_QUOTA_UNIT:-apps-quota}
curl_bin=${DEPLOY_CURL_BIN:-curl}
tar_bin=${DEPLOY_TAR_BIN:-tar}
podman_bin=${DEPLOY_PODMAN_BIN:-podman}
sops_bin=${DEPLOY_SOPS_BIN:-sops}
age_key=${DEPLOY_AGE_KEY:-/var/lib/homelab/age/keys.txt}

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
# The work directory holds the decrypted tenant secrets, so it must not outlive
# the run even when the run is killed: a TERM exits, which runs the EXIT trap.
trap 'exit 143' TERM INT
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
  local tarball_base=${DEPLOY_APPS_TARBALL_URL:-https://codeload.github.com/smores56/homelab-apps/tar.gz}
  "$curl_bin" --fail --silent --show-error --location --max-time "$fetch_timeout" \
    -o "$archive" "$tarball_base/$1" || return 1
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
  # codeload names the directory after the commit. Anything else is a cache, a
  # proxy or a redirect answering for a different tree, and recording $1 for it
  # would make the no-op path trust the wrong revision forever.
  [[ $(basename -- "${dirs[0]}") == "homelab-apps-$1" ]] || {
    warn "the archive holds ${dirs[0]##*/}, not homelab-apps-$1"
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
render_tree() { # <tree> <out> [<secrets>]
  local -a args=(render --root "$1" --out "$2" --allow-empty)
  [[ -n ${3:-} ]] && args+=(--secrets "$3")
  "$(schema_bin)" "${args[@]}"
}

# 0: wrote <out>; 10: the tree carries no tenant secrets; 1: cannot decrypt.
# Every step is checked here because the caller needs the 10, which means the
# call sits in a `|| rc=$?` and errexit does not apply inside.
decrypt_secrets() { # <tree> <out>
  local src=$1/secrets/apps.json
  [[ -e $src ]] || return 10
  [[ -s $src ]] || {
    warn "$src is empty"
    return 1
  }
  [[ -s $age_key ]] || {
    warn "$age_key is missing; stage the age identity from the recovery kit"
    return 1
  }
  SOPS_AGE_KEY_FILE="$age_key" "$sops_bin" --decrypt --input-type json \
    --output-type json "$src" >"$2.tmp" || {
    warn "cannot decrypt $src with $age_key"
    rm -f -- "$2.tmp"
    return 1
  }
  chmod 0600 "$2.tmp" || return 1
  mv -f -- "$2.tmp" "$2" || return 1
}

# The plan's secretNames map a definition's hyphenated name to its podman name
# and the SOPS key is the same name with underscores; a ciphertext that decrypts
# to nothing is a fault, never an empty secret.
resolve_secret_files() { # <plan> <secrets json|""> <dir>
  local app key pname tenant_key
  install -d -m 0700 "$3" || return 1
  [[ -n $2 ]] || return 0
  while IFS=$'\t' read -r app key pname; do
    [[ -n $app && -n $key && -n $pname ]] || continue
    name_ok_secret "$pname" || {
      warn "the render names an unusable secret: $pname"
      return 1
    }
    tenant_key=${key//-/_}
    jq -j --arg a "$app" --arg k "$tenant_key" '.apps[$a][$k] // empty' "$2" \
      >"$3/$pname.tmp" 2>/dev/null || true
    if [[ ! -s $3/$pname.tmp ]]; then
      warn "the tenant SOPS file has no value for $app/$key"
      rm -f -- "$3/$pname.tmp"
      return 1
    fi
    chmod 0600 "$3/$pname.tmp" || return 1
    mv -f -- "$3/$pname.tmp" "$3/$pname" || return 1
  done < <(jq -r '(.apps // {}) | to_entries[] | .key as $a
    | (.value.secretNames // {}) | to_entries[] | [$a, .key, .value] | @tsv' "$1")
}

name_ok_secret() {
  [[ $1 =~ ^[a-z0-9][a-z0-9._-]*$ ]]
}

# A planned secret must exist before its app starts, so this runs before the
# units do; `--replace` is what makes a rotation land.
create_secrets() { # <plan> <secret files dir>
  local pname
  while IFS= read -r pname; do
    [[ -n $pname ]] || continue
    tenant_podman secret create --replace "$pname" - <"$2/$pname" >/dev/null || {
      warn "cannot create the podman secret $pname"
      return 1
    }
  done < <(jq -r '(.apps // {}) | .[] | (.secretNames // {}) | .[]' "$1")
}

# A secret whose app or key left the plan is removed; anything not named
# app-<tenant>- belongs to someone else.
# Only a name an earlier plan declared is this program's to remove: a secret an
# operator made for the tenant is not.
remove_unplanned_secrets() { # <new plan> <previous plan|"">
  local planned name
  planned=$(jq -r '(.apps // {}) | .[] | (.secretNames // {}) | .[]' "$1") || return 1
  [[ -n $2 ]] || return 0
  while IFS= read -r name; do
    [[ -n $name ]] || continue
    grep -qxF -- "$name" <<<"$planned" && continue
    tenant_podman secret rm "$name" >/dev/null 2>&1 ||
      warn "could not remove the podman secret $name"
  done < <(jq -r '(.apps // {}) | .[] | (.secretNames // {}) | .[]' "$2" 2>/dev/null || true)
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

tenant_podman() {
  if [[ -n ${DEPLOY_TENANT_CMD:-} ]]; then
    "$DEPLOY_TENANT_CMD" "$podman_bin" "$@"
    return
  fi
  runuser -u "$tenant_user" -- env -u DBUS_SESSION_BUS_ADDRESS \
    XDG_RUNTIME_DIR="/run/user/$(id -u "$tenant_user")" "$podman_bin" "$@"
}

system_ctl() {
  if [[ -n ${DEPLOY_SYSTEM_CTL:-} ]]; then
    "$DEPLOY_SYSTEM_CTL" "$@"
    return
  fi
  systemctl "$@"
}

tenant_mkdir() { # <dir>
  if [[ -n ${DEPLOY_TENANT_CMD:-} ]]; then
    "$DEPLOY_TENANT_CMD" mkdir "$1"
    return
  fi
  runuser -u "$tenant_user" -- mkdir -p -- "$1"
}

tenant_write() { # <src> <dst>
  if [[ -n ${DEPLOY_TENANT_CMD:-} ]]; then
    "$DEPLOY_TENANT_CMD" write "$2" <"$1"
    return
  fi
  runuser -u "$tenant_user" -- tee -- "$2" <"$1" >/dev/null
}

install_units() { # <render dir>
  local file
  # Root never opens a path under the tenant's home: the tenant writes its own
  # units, so a symlink the tenant plants cannot redirect a root write into the
  # rootful generator.
  tenant_mkdir "$unit_dir"
  for file in "$1"/*.container "$1"/*.network; do
    [[ -e $file ]] || continue
    tenant_write "$file" "$unit_dir/$(basename -- "$file")"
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
  local planned_doc installed_file previous_plan
  local previous_plan_file=$1/../previous-plan.json
  local -a planned=()
  planned_doc=$(plan_apps "$1/plan.json") || {
    warn "cannot read the plan at $plan_file"
    return 1
  }
  [[ -n $planned_doc ]] && mapfile -t planned <<<"$planned_doc"
  previous_plan=''
  if [[ -f $plan_file ]]; then
    previous_plan=$(cat -- "$plan_file")
    printf '%s\n' "$previous_plan" >"$previous_plan_file" || return 1
  fi
  # Every step returns on failure: this function's caller is a `||` list, which
  # turns errexit off, and a swallowed failure would write the marker over a
  # half-applied tree.
  install_units "$1" || return 1
  # The applier creates the data directory and its project quota. `Wants=` does
  # not re-run an active RemainAfterExit unit, so a new app needs this restart.
  system_ctl restart "$quota_unit" || return 1
  user_ctl daemon-reload || return 1
  # A rendered Quadlet is a generated unit: its [Install] section is what
  # starts it, and `enable` on one answers "does not exist". Restart is the
  # whole converge for an app.
  for installed_file in "${planned[@]}"; do
    user_ctl restart "$installed_file.service" || return 1
  done
  remove_departed "$1" "${planned[@]}"
  system_ctl restart "$ingress_unit" || return 1
  count=${#planned[@]}
}

# A stand-in for the connect, so a suite can drive this exact code without
# binding a port; production sets none and the real connect runs.
probe_one() { # <port>
  if [[ -n ${DEPLOY_PROBE_CMD:-} ]]; then
    timeout 2 "$DEPLOY_PROBE_CMD" "$1" 2>/dev/null
    return
  fi
  # shellcheck disable=SC2016  # $1 is the inner bash's, not this one's
  timeout 2 bash -c 'exec 3<>/dev/tcp/127.0.0.1/$1' _ "$1" 2>/dev/null
}

# A planned app is serving when its own loopback port accepts a connection. The
# connect is bash's, so nothing here needs nc or curl, and a name is printed for
# every app that is not -- the page carries the unit, the journal carries this.
probe_plan() { # <plan>
  local name port failed=0
  [[ -f $1 ]] || return 0
  while IFS=$'\t' read -r name port; do
    [[ -n $name && -n $port ]] || continue
    probe_one "$port" && continue
    # `podman auto-update` may have restarted this container seconds ago.
    sleep 2
    probe_one "$port" && continue
    warn "$name is not accepting connections on 127.0.0.1:$port"
    failed=1
  done < <(jq -r '.apps | to_entries[] | [.key, (.value.loopbackPort | tostring)] | @tsv' "$1")
  return "$failed"
}

# The dead-man check: a clean run pings it, and a tick that stops running is
# what turns it red. scripts/lib/notify.sh owns the url and the curl call.
ping_check() {
  notify_ping smortress-deploy success
}

write_marker() { # <commit>
  local tmp
  install -d -m 0755 "$(dirname -- "$marker")"
  tmp=$(mktemp "$(dirname -- "$marker")/.commit.XXXXXX")
  printf '%s\n' "$1" >"$tmp"
  mv -f -- "$tmp" "$marker"
}

count=0

# State under the marker: the revert target, the consecutive failure count, and
# the pair that says a revert already happened. One-line values keep the format
# a caller can read back without a parser.
read_state() { cat -- "$1" 2>/dev/null || true; }
write_state() { # <file> <value>
  install -d -m 0755 "$state_dir" || return 1
  printf '%s\n' "$2" >"$1"
}
reset_failures() { rm -f -- "$failures_file"; }
clear_revert() { rm -f -- "$failures_file" "$reverted_from_file" "$reverted_to_file"; }

# The commit this host was serving before the next one lands is the revert
# target. A first deploy has none, and a revert must not overwrite it with the
# failing tip.
record_previous() { # <next>
  local old
  old=$(read_state "$marker")
  [[ -n $old && $old != "$1" ]] || return 0
  write_state "$previous_file" "$old" ||
    warn "could not record the previous commit at $previous_file"
}

# Apply one commit: fetch, decrypt, render, install and move images. Shared by
# the forward converge and the one revert, so a revert runs exactly what a
# converge runs. <record-previous> is 0 on the revert path.
apply_commit() { # <commit> [<record-previous>]
  local commit=$1 record=${2:-1} tree rc=0 secrets_file=''
  install -d -m 0700 "$work_root" || return 1
  [[ -z ${work:-} ]] || rm -rf -- "$work"
  work=$(mktemp -d "$work_root/run.XXXXXX") || return 1
  tree=$(fetch_tree "$commit" "$work") || return 1
  decrypt_secrets "$tree" "$work/secrets.json" || rc=$?
  case $rc in
    0) secrets_file=$work/secrets.json ;;
    10) ;; # a tenant that declares no secrets
    *) return 1 ;;
  esac
  # `|| return 1` on every step: this function is called from a `||` list, so
  # errexit is not what stops a half-applied tree here.
  render_tree "$tree" "$work/render" "$secrets_file" || return 1
  resolve_secret_files "$work/render/plan.json" "$secrets_file" "$work/secrets" || return 1
  create_secrets "$work/render/plan.json" "$work/secrets" || return 1
  converge "$work/render" || return 1
  if [[ -f $work/previous-plan.json ]]; then
    remove_unplanned_secrets "$work/render/plan.json" "$work/previous-plan.json" ||
      warn "some secrets were not removed"
  fi
  # The image plane: podman pulls a tag whose digest moved, restarts only that
  # container, and rolls the previous image back when the new one does not start.
  # A registry that is unreachable costs the tick, not the converge.
  tenant_podman auto-update || warn "podman auto-update did not complete"
  if ((record)); then
    record_previous "$commit"
  fi
  write_marker "$commit" || return 1
  say "converged $count apps at homelab-apps $commit"
}

# The page names both commits and the image residual; notify_ping is the same
# dead-man check a clean tick pings.
page_revert() { # <reverted> <failed> <verdict>
  local reverted=$1 failed=$2 verdict=$3 body
  body=$(mktemp) || {
    warn "$verdict; failed homelab-apps $failed, reverted homelab-apps $reverted"
    return 0
  }
  {
    printf '%s\n\n' "$verdict"
    printf 'failed:   homelab-apps %s\n' "$failed"
    printf 'reverted: homelab-apps %s\n' "$reverted"
    printf 'images float on AutoUpdate=registry: the commit moved, a tag may not have.\n'
  } >"$body"
  notify_ping smortress-deploy fail --body "$body"
  rm -f -- "$body"
}

# A failed probe is counted, never written to the marker: the marker says what
# landed. The second failure reverts once; a failure after that pages and stops.
handle_probe_failure() { # <tip>
  local tip=$1 failures previous
  failures=$(read_state "$failures_file")
  [[ $failures =~ ^[0-9]+$ ]] || failures=0
  failures=$((failures + 1))
  write_state "$failures_file" "$failures" ||
    warn "could not record a probe failure at $failures_file"
  if ((failures < 2)); then
    warn "probe failed ($failures of 2); not reverting yet"
    return 1
  fi
  previous=$(read_state "$previous_file")
  if [[ -z $previous || $previous == "$tip" ]]; then
    warn "probe failed twice and no previous commit is recorded; not reverting"
    return 1
  fi
  warn "reverting homelab-apps $tip to $previous"
  if ! apply_commit "$previous" 0; then
    warn "revert to $previous failed; homelab-apps $tip is still installed"
    page_revert "$previous" "$tip" "the revert did not land; $tip is still installed"
    return 1
  fi
  write_state "$reverted_from_file" "$tip" ||
    warn "could not record the reverted tip at $reverted_from_file"
  write_state "$reverted_to_file" "$previous" ||
    warn "could not record the revert target at $reverted_to_file"
  if probe_plan "$plan_file"; then
    warn "reverted homelab-apps $tip -> $previous; the reverted commit serves"
    page_revert "$previous" "$tip" \
      "reverted homelab-apps $tip -> $previous; the reverted commit serves"
  else
    warn "reverted homelab-apps $tip -> $previous; the reverted commit is also not serving"
    page_revert "$previous" "$tip" \
      "reverted homelab-apps $tip -> $previous; the reverted commit is also not serving"
  fi
  return 1
}

sync() {
  local tip reverted_from reverted_to
  take_lock
  sweep_work
  tip=$(apps_tip) || {
    warn "cannot resolve the tenant tip from $tip_url"
    return 1
  }

  reverted_from=$(read_state "$reverted_from_file")
  reverted_to=$(read_state "$reverted_to_file")
  if [[ -n $reverted_from && $reverted_from == "$tip" ]]; then
    # The tip is one this host already reverted away from. Converging it again
    # would flap; keep serving the reverted commit until main moves.
    say "homelab-apps $tip was reverted to ${reverted_to:-unknown}; not retrying it"
    tenant_podman auto-update || warn "podman auto-update did not complete"
    if probe_plan "$plan_file"; then
      reset_failures
      return 0
    fi
    page_revert "${reverted_to:-unknown}" "$tip" "the reverted commit is still not serving"
    return 1
  fi
  if [[ -n $reverted_from && $reverted_from != "$tip" ]]; then
    # A human pushed a new tip: it is a fresh attempt, not the reverted one.
    say "homelab-apps $tip moved past the reverted $reverted_from; trying it"
    clear_revert
  fi

  if [[ -f $marker ]] && [[ $(<"$marker") == "$tip" ]] && installed_has_plan; then
    say "homelab-apps $tip is already applied"
    # A no-op still moves images and probes: the tick that would otherwise go
    # quiet is exactly the one that has to notice an app went down.
    tenant_podman auto-update || warn "podman auto-update did not complete"
    if probe_plan "$plan_file"; then
      reset_failures
      ping_check
      return 0
    fi
    handle_probe_failure "$tip"
    return
  fi

  apply_commit "$tip" || return 1
  # Health is observed, never recorded: the marker above says the tree landed,
  # and a probe failure is the counter's and the page's, not the marker's.
  if probe_plan "$plan_file"; then
    reset_failures
    ping_check
    return 0
  fi
  handle_probe_failure "$tip"
}

# A marker without the units it describes is a restored or wiped tenant home,
# and the no-op path would report health over nothing.
installed_has_plan() {
  local name
  [[ -f $plan_file ]] || return 1
  while IFS= read -r name; do
    [[ -n $name ]] || continue
    [[ -f $unit_dir/$name.container ]] || return 1
  done < <(jq -r '.apps | keys[]' "$plan_file" 2>/dev/null)
}

status() {
  local commit name
  commit=$(cat -- "$marker" 2>/dev/null || true)
  say "homelab-apps ${commit:-none}"
  [[ -f $plan_file ]] || {
    say "no plan is installed"
    return 0
  }
  while IFS= read -r name; do
    [[ -n $name ]] && say "app $name"
  done < <(jq -r '.apps | keys[]' "$plan_file")
  probe_plan "$plan_file"
}

(($# == 1)) || usage
case $1 in
  sync) sync ;;
  status) status ;;
  *) usage ;;
esac
