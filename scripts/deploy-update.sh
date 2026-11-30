#!/usr/bin/env bash
# Daily update: one role, one deploy lock, one pre-switch hook pass.
#
#   deploy-update <platform|apps>
#
# The platform role runs `bootc switch --enforce-container-sigpolicy --apply` to
# its published reference; greenboot judges the boot afterwards, and the switch
# reboots into it. The apps role sweeps abandoned work trees, resolves the tenant
# `main` once, refuses a tip that is not a descendant of the applied commit, and
# runs `deploy-apps apply` when that commit is not the applied one. The switch
# role runs the pre-switch hooks first, so a hook that refuses the update leaves
# the host on its current deployment.
#
# The lock is the deploy plane's one lock: one update at a time, and an exiting
# process releases it even after a kill -9.
set -euo pipefail

self_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)

_smolib=$self_dir/lib/log.sh
[[ -r $_smolib ]] || _smolib=/usr/libexec/lib/log.sh
# shellcheck source=/dev/null
source "$_smolib"

state_lib=${DEPLOY_STATE_LIB:-}
if [[ -z $state_lib ]]; then
  # Sibling first: in the image both files land in /usr/libexec, and in a
  # checkout both are in scripts/.
  if [[ -r $self_dir/deploy-state.sh ]]; then
    state_lib=$self_dir/deploy-state.sh
  elif [[ -r $self_dir/deploy-state ]]; then
    state_lib=$self_dir/deploy-state
  else
    state_lib=/usr/libexec/deploy-state
  fi
fi
[[ -r $state_lib ]] || {
  warn "deploy-update: no state library at $state_lib"
  exit 1
}
# shellcheck source=/dev/null
source "$state_lib"

usage() {
  printf 'usage: deploy-update <platform|apps>\n' >&2
  exit 2
}

# resolve_hooks: the checkout path first, then the image's. An explicit
# DEPLOY_PRE_SWITCH_DIR that does not exist is an error, never a silent skip.
resolve_hooks() {
  if [[ -n ${DEPLOY_PRE_SWITCH_DIR:-} ]]; then
    [[ -d $DEPLOY_PRE_SWITCH_DIR ]] || {
      warn "deploy-update: no pre-switch hook directory at $DEPLOY_PRE_SWITCH_DIR"
      return 1
    }
    hooks_dir=$DEPLOY_PRE_SWITCH_DIR
    return 0
  fi
  if [[ -d $self_dir/../lib/deploy/pre-switch.d ]]; then
    hooks_dir=$self_dir/../lib/deploy/pre-switch.d
  elif [[ -d /usr/libexec/deploy/pre-switch.d ]]; then
    hooks_dir=/usr/libexec/deploy/pre-switch.d
  else
    hooks_dir=
  fi
}

run_pre_switch() {
  resolve_hooks || return $?
  [[ -n $hooks_dir ]] || return 0
  local LC_ALL=C hook rc
  for hook in "$hooks_dir"/*; do
    [[ -f $hook && -x $hook ]] || continue
    "$hook" || {
      rc=$?
      warn "deploy-update: pre-switch hook $hook failed (exit $rc)"
      return "$rc"
    }
  done
}

role_platform() {
  local image_repo=${DEPLOY_IMAGE_REPO:-ghcr.io/smores56/homelab-platform/server}
  local ref=${DEPLOY_PLATFORM_REF:-${image_repo}:latest}
  local bootc_bin=${BOOTC_BIN:-bootc}
  local switch_timeout=${DEPLOY_SWITCH_TIMEOUT:-3600}
  run_pre_switch || return $?
  timeout --signal=TERM --kill-after=60 "$(clamp_timeout "$switch_timeout")" \
    "$bootc_bin" switch --enforce-container-sigpolicy --apply "$ref"
}

# --- the apps role -----------------------------------------------------------
# The tenant's `main`, resolved once a day through the API. Overridable so a
# suite resolves a URL it serves itself and no run here needs the network.
apps_tip_url=${DEPLOY_APPS_TIP_URL:-https://api.github.com/repos/smores56/homelab-apps/commits/main}
# The compare endpoint answers whether the tip is a descendant of the applied
# commit; both URLs are overridable so a suite resolves URLs it serves itself and
# no run here needs the network.
apps_compare_url=${DEPLOY_APPS_COMPARE_URL:-https://api.github.com/repos/smores56/homelab-apps/compare}
apps_tip_timeout=${DEPLOY_APPS_TIP_TIMEOUT:-30}

# api_get <url>: one authenticated read of the tenant repository's API, or
# non-zero. `--max-time` goes through clamp_timeout because curl reads a zero
# duration as "no limit", the opposite of what a knob a caller zeroed means.
api_get() {
  local curl_bin=${deploy_curl_bin:-curl}
  "$curl_bin" --fail --silent --show-error --max-time "$(clamp_timeout "$apps_tip_timeout")" \
    -H 'Accept: application/vnd.github+json' "$1"
}

# apps_tip: the 40-hex commit `homelab-apps` main points at, or non-zero.
#
# curl and jq are in the image and git is not: a nightly clone would be a mutable
# working copy this host has no use for, and the apply needs only the commit. The
# answer is validated here so a 200 that is not the API's answer -- a rate-limit
# body, a captive portal -- fails closed instead of resolving to an empty commit.
apps_tip() {
  local doc tip
  doc=$(api_get "$apps_tip_url") || return 1
  tip=$(jq -r '.sha // ""' <<<"$doc" 2>/dev/null) || return 1
  [[ $tip =~ ^[0-9a-f]{40}$ ]] || return 1
  printf '%s\n' "$tip"
}

# apps_compare_status <applied> <tip>: the compare API's verdict on
# `<applied>...<tip>`, or nothing when the answer is missing, unreadable or not
# one of GitHub's four words. `ahead` is a descendant, `identical` the same
# commit; `behind` is a tip older than what is applied and `diverged` a history
# that is neither, and applying either would move the tenant off its revision.
apps_compare_status() {
  local doc status
  doc=$(api_get "$apps_compare_url/$1...$2") || return 1
  status=$(jq -r '.status // ""' <<<"$doc" 2>/dev/null) || return 1
  case $status in
    ahead | behind | diverged | identical) ;;
    *) return 1 ;;
  esac
  printf '%s\n' "$status"
}

# apps_applied: the commit the applied record holds, or nothing.
#
# state.json's `repos.homelab-apps.commit` is the record a landed revision leaves
# behind (the apply writes it with the content hashes and clears apply.json at the
# same commit), so comparing the tip to it is what makes the 04:00 run idempotent.
# Read through the library's accessor so a hand-run `smortress-deploy bootstrap`
# and this role agree on what "applied" means.
apps_applied() { deployed_commit homelab-apps 2>/dev/null || true; }

role_apps() {
  local tip applied apps_bin rc status
  apps_bin=$(deploy_resolve "${DEPLOY_APPS_BIN:-}" deploy-apps "$self_dir/deploy-apps.sh")
  # The sweep runs before the tip is fetched, so a window the tip comparison
  # skips still reaps the work trees an abandoned apply left behind: those trees
  # hold the decrypted tenant secrets. It is cleanup, not a precondition for the
  # update, so a failure is journaled and never fails the run.
  if [[ -x $apps_bin ]]; then
    rc=0
    "$apps_bin" sweep || rc=$?
    journal_append apps-swept "$(jq -nc --argjson exit "$rc" '{exit:$exit}')" ||
      warn "deploy-update: cannot journal the work-tree sweep"
    ((rc == 0)) || warn "deploy-update: the work-tree sweep failed (exit $rc)"
  fi
  if ! tip=$(apps_tip); then
    warn "deploy-update: cannot resolve homelab-apps main from $apps_tip_url"
    journal_append apps-tip-unresolved "$(jq -nc --arg url "$apps_tip_url" '{url:$url}')" ||
      warn "deploy-update: cannot journal the unresolved apps tip"
    # A record that is still here is a crashed apply, and this run is the only
    # program that will ever revert it: returning without the revert would leave
    # the half-installed revision running and the record standing.
    if record_exists apply; then
      if [[ -x $apps_bin ]]; then
        rc=0
        "$apps_bin" revert || rc=$?
        journal_append apps-revert "$(jq -nc --arg reason tip-unresolved --argjson exit "$rc" \
          '{reason:$reason,exit:$exit}')" || warn "deploy-update: cannot journal the crash recovery revert"
        ((rc == 0)) || warn "deploy-update: the crash recovery revert failed (exit $rc)"
      else
        warn "deploy-update: an apply record is present and there is no apps apply at $apps_bin to revert it"
      fi
    fi
    return 1
  fi
  applied=$(apps_applied)
  # The tip must be the applied commit or a descendant of it. A nightly run that
  # applied whatever `main` answered would move the tenant backwards when the
  # branch is rewound or force-pushed, and nothing else compares the two.
  if [[ -n $applied && $tip != "$applied" ]]; then
    status=$(apps_compare_status "$applied" "$tip") || status=''
    case $status in
      ahead | identical) ;;
      *)
        warn "deploy-update: refusing $tip: the compare API says '${status:-no answer}' against the applied $applied"
        journal_append apps-update-refused "$(jq -nc --arg commit "$tip" --arg applied "$applied" \
          --arg status "$status" '{commit:$commit,applied:$applied,status:$status}')" ||
          warn "deploy-update: cannot journal the refused apps update"
        return 1
        ;;
    esac
  fi
  # An apply record that is still here is a crash, not a revision: the run goes
  # ahead so the apply's first step is the revert.
  if [[ $tip == "$applied" ]] && ! record_exists apply; then
    say "homelab-apps $tip is already applied"
    journal_append apps-update-skipped "$(jq -nc --arg commit "$tip" '{commit:$commit}')" ||
      warn "deploy-update: cannot journal the skipped apps update"
    return 0
  fi
  if [[ ! -x $apps_bin ]]; then
    warn "deploy-update: no apps apply at $apps_bin"
    journal_append apps-update-failed "$(jq -nc --arg commit "$tip" --arg reason "no-deploy-apps" \
      '{commit:$commit,reason:$reason}')" || warn "deploy-update: cannot journal the missing apply"
    return 1
  fi
  say "homelab-apps $tip is not applied (record: ${applied:-none}); applying"
  journal_append apps-update-started "$(jq -nc --arg commit "$tip" --arg applied "$applied" \
    '{commit:$commit,applied:$applied}')" || warn "deploy-update: cannot journal the apps update"
  rc=0
  "$apps_bin" apply --commit "$tip" || rc=$?
  if ((rc != 0)); then
    warn "deploy-update: the apps apply of $tip failed (exit $rc)"
    journal_append apps-update-failed "$(jq -nc --arg commit "$tip" --argjson exit "$rc" \
      '{commit:$commit,exit:$exit}')" || warn "deploy-update: cannot journal the failed apps update"
    return "$rc"
  fi
  journal_append apps-update-applied "$(jq -nc --arg commit "$tip" '{commit:$commit}')" ||
    warn "deploy-update: cannot journal the applied apps update"
  return 0
}

(($# == 1)) || usage
role=$1
case $role in
  platform | apps) ;;
  *) usage ;;
esac

deploy_lock_acquire || {
  warn "deploy-update: could not take the deploy lock"
  exit 1
}
trap 'deploy_lock_release' EXIT

case $role in
  platform) role_platform ;;
  apps) role_apps ;;
esac
