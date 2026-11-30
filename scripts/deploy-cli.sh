#!/usr/bin/env bash
# smortress-deploy: the operator's view of the deploy state, and the one write an
# operator needs by hand.
#
#   smortress-deploy status
#   smortress-deploy bootstrap <repo> <commit>
#
# The image installs this as /usr/libexec/smortress-deploy, so the commands are
# the ones the runbook names.
#
# `status` is read-only and takes no lock: every record it reads is written by
# temp file and rename, so a reader sees a whole document or the previous one,
# and an operator inspecting a wedged host must not queue behind the wedge. It
# reports what bootc says the host booted and staged, plus the apps apply record
# when one is in flight.
#
# `bootstrap` records the commit a restored or rebuilt host is running, once:
# nothing on the host may guess it, and the apps role refuses a tenant tip that is
# not a descendant of the recorded `homelab-apps` commit. It refuses to overwrite
# a record, so a mistaken bootstrap cannot silently move it forward.
#
# Exit codes: 0 done, 1 refused (not root, a record already present), 2 usage,
# 4 the state could not be read or written.
#
# shellcheck disable=SC2154  # deploy-state.sh assigns these at source time
set -euo pipefail
# shellcheck source=/dev/null
_smolib=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)/lib/log.sh
[[ -r $_smolib ]] || _smolib=/usr/libexec/lib/log.sh
# shellcheck source=/dev/null
source "$_smolib"

self_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
state_lib=${DEPLOY_STATE_LIB:-}
if [[ -z $state_lib ]]; then
  # Sibling first: in the image both files land in /usr/libexec, and in a
  # checkout both are in scripts/. Preferring the fixed path made a checkout run
  # the installed copy from the running image -- the suites silently tested the
  # old library on the host that had one.
  if [[ -r $self_dir/deploy-state.sh ]]; then
    state_lib=$self_dir/deploy-state.sh
  elif [[ -r $self_dir/deploy-state ]]; then
    state_lib=$self_dir/deploy-state
  else
    state_lib=/usr/libexec/deploy-state
  fi
fi
[[ -r $state_lib ]] || {
  printf 'smortress-deploy: no state library at %s\n' "$state_lib" >&2
  exit 1
}
# shellcheck source=/dev/null
source "$state_lib"

bootc_bin=${BOOTC_BIN:-bootc}

usage() {
  cat >&2 <<'EOF'
usage: smortress-deploy status
       smortress-deploy bootstrap <repo> <commit>

  status           the booted and staged deployments, and the apps apply record
  bootstrap        record the running commit of a restored host, once (root)
EOF
}

# bootc_field <dotted.jq.path>: the field of `bootc status --json`, or null when
# bootc is absent or answers something unreadable. A missing bootc is a host mid-
# bootstrap, which is a state to report rather than an error to raise.
bootc_field() { # <path>
  local doc
  doc=$(timeout --signal=TERM --kill-after=10 30 "$bootc_bin" status --json 2>/dev/null) || return 0
  jq -c --arg path "$1" 'getpath($path | split(".")) // null' <<<"$doc" 2>/dev/null || true
}

cmd_status() {
  local booted staged apps
  booted=$(bootc_field status.booted)
  staged=$(bootc_field status.staged)
  apps=$(apply_read 2>/dev/null) || apps=''
  apps=$(jq -c . <<<"${apps:-null}" 2>/dev/null) || apps=null
  jq -n --argjson booted "${booted:-null}" --argjson staged "${staged:-null}" \
    --argjson apps "$apps" \
    '{booted: $booted, staged: $staged, apps: $apps}'
}

cmd_bootstrap() {
  local repo=${1-} commit=${2-} operator uid existing
  (($# == 2)) || {
    usage
    exit 2
  }
  case $repo in
    homelab-platform | homelab-apps) ;;
    *)
      warn "bootstrap takes homelab-platform or homelab-apps, not $repo"
      exit 2
      ;;
  esac
  if [[ ! $commit =~ ^[0-9a-f]{40}$ ]]; then
    warn "bootstrap takes the 40-character commit the host is running, not $commit"
    exit 2
  fi
  uid=$(id -u)
  if [[ $uid != 0 ]]; then
    warn "bootstrap must be run as root (uid $uid)"
    exit 1
  fi
  operator=${SUDO_USER:-$uid}

  if ! deploy_lock_acquire; then
    warn "another deploy holds $deploy_lock_file; nothing was recorded"
    exit 1
  fi
  trap deploy_lock_release EXIT

  existing=$(deployed_commit "$repo" 2>/dev/null) || existing=""
  if [[ -n $existing ]]; then
    # The recorded ancestor is what every later apps apply compares against, so a
    # second bootstrap is a request to move it by hand.
    warn "$repo already records $existing; bootstrap never overwrites a record"
    exit 1
  fi
  journal_append bootstrap-recorded "$(jq -nc --arg repo "$repo" --arg commit "$commit" \
    --arg by "$operator" '{repo:$repo,commit:$commit,operator:$by}')" || {
    warn "cannot journal the bootstrap; the state is unchanged"
    exit 4
  }
  # Commit only: the digest forms belong to the image the registry serves today,
  # and the boot that lands a deploy is when they are recorded.
  state_record_verified "$repo" "$commit" || {
    warn "cannot record $repo at $commit"
    exit 4
  }
  say "recorded $repo at $commit for $operator; bootstrap never overwrites a record"
  return 0
}

cmd=${1-}
case $cmd in
  status)
    shift
    cmd_status
    ;;
  bootstrap)
    shift
    cmd_bootstrap "$@"
    ;;
  -h | --help)
    usage
    exit 0
    ;;
  *)
    usage
    exit 2
    ;;
esac
