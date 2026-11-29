#!/usr/bin/env bash
# Daily update: one role, one deploy lock, one pre-switch hook pass.
#
#   deploy-update <platform|apps|edge>
#
# The platform and edge roles run `bootc switch --enforce-container-sigpolicy
# --apply` to their published reference; greenboot judges the boot afterwards.
# The apps role lands in T3. Every role runs the pre-switch hooks first, so a
# hook that refuses the update leaves the host on its current deployment.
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

role_apps() {
  warn "deploy-update: the apps role lands in T3"
  return 3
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
