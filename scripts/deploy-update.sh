#!/usr/bin/env bash
# Daily update: one role, one deploy lock, one pre-switch hook pass.
#
#   deploy-update <platform|apps|edge>
#
# The platform and edge roles run `bootc switch --enforce-container-sigpolicy
# --apply` to their published reference; greenboot judges the boot afterwards.
# The apps role resolves the tenant `main` once and runs `deploy-apps apply` when
# that commit is not the applied one. The switch roles run the pre-switch hooks
# first, so a hook that refuses the update leaves the host on its current
# deployment.
#
# The lock is the deploy lock the old drain used: one update at a time, and an
# exiting process releases it even after a kill -9.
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
  printf 'usage: deploy-update <platform|apps|edge>\n' >&2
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
apps_tip_timeout=${DEPLOY_APPS_TIP_TIMEOUT:-30}

# apps_tip: the 40-hex commit `homelab-apps` main points at, or non-zero.
#
# curl and jq are in the image and git is not: a nightly clone would be a mutable
# working copy this host has no use for, and the apply needs only the commit. The
# answer is validated here so a 200 that is not the API's answer -- a rate-limit
# body, a captive portal -- fails closed instead of resolving to an empty commit.
apps_tip() {
  local curl_bin=${deploy_curl_bin:-curl} doc tip
  doc=$("$curl_bin" --fail --silent --show-error --max-time "$apps_tip_timeout" \
    -H 'Accept: application/vnd.github+json' "$apps_tip_url") || return 1
  tip=$(jq -r '.sha // ""' <<<"$doc" 2>/dev/null) || return 1
  [[ $tip =~ ^[0-9a-f]{40}$ ]] || return 1
  printf '%s\n' "$tip"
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
  local tip applied apps_bin rc
  if ! tip=$(apps_tip); then
    warn "deploy-update: cannot resolve homelab-apps main from $apps_tip_url"
    journal_append apps-tip-unresolved "$(jq -nc --arg url "$apps_tip_url" '{url:$url}')" ||
      warn "deploy-update: cannot journal the unresolved apps tip"
    return 1
  fi
  applied=$(apps_applied)
  # An apply record that is still here is a crash, not a revision: the run goes
  # ahead so the apply's first step is the revert.
  if [[ $tip == "$applied" ]] && ! record_exists apply; then
    say "homelab-apps $tip is already applied"
    journal_append apps-update-skipped "$(jq -nc --arg commit "$tip" '{commit:$commit}')" ||
      warn "deploy-update: cannot journal the skipped apps update"
    return 0
  fi
  apps_bin=$(deploy_resolve "${DEPLOY_APPS_BIN:-}" deploy-apps "$self_dir/deploy-apps.sh")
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

role_edge() {
  warn "deploy-update: the edge role lands in T4"
  return 3
}

(($# == 1)) || usage
role=$1
case $role in
  platform | apps | edge) ;;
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
  edge) role_edge ;;
esac
