#!/usr/bin/env bash
# The page program: report a unit's outcome to the check that watches it.
#
#   deploy-page <unit>        the unit failed: post it with the tail of its status
#   deploy-page --ok <unit>   the unit did what it should: post a success
#
# The unit names the key it reports to through DEPLOY_PING_KEY, so a host carries
# one document of check urls and still cannot page a check it does not own. The
# url is a capability: scripts/lib/notify.sh hands it to curl on stdin, never in
# argv, and the body goes through a 0600 file for the same reason.
set -euo pipefail

self_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
_smolib=$self_dir/lib/log.sh
[[ -r $_smolib ]] || _smolib=/usr/libexec/lib/log.sh
# shellcheck source=/dev/null
source "$_smolib"
_notify_lib=$self_dir/lib/notify.sh
[[ -r $_notify_lib ]] || _notify_lib=/usr/libexec/lib/notify.sh
# shellcheck source=/dev/null
source "$_notify_lib"

mode=fail
case ${1:-} in
  --ok)
    mode=ok
    shift
    ;;
  --fail)
    mode=fail
    shift
    ;;
esac

(($# == 1)) || {
  printf 'usage: deploy-page [--ok|--fail] <unit>\n' >&2
  exit 2
}
unit=$1
# No default: a unit that names no key would page whatever the default happened
# to be, and a page into the wrong check is worse than a warning.
key=${DEPLOY_PING_KEY:-}
if [[ -z $key ]]; then
  warn "no DEPLOY_PING_KEY; not paging $unit"
  exit 0
fi
systemctl_bin=${DEPLOY_SYSTEMCTL_BIN:-systemctl}
# The check key names the host to the dashboard; the body names it for a reader
# who has only the notification. Bash sets HOSTNAME from the kernel's host name.
host=${HOSTNAME:-unknown}

# Without a url there is nowhere to page, and a failed page is not a reason to
# fail the OnFailure job into a loop.
if ! notify_url "$key" >/dev/null; then
  warn "no '$key' url in $(notify_document); not paging $unit"
  exit 0
fi

body=$(mktemp)
trap 'rm -f -- "$body"' EXIT
chmod 0600 "$body"

case $mode in
  ok)
    printf '%s %s ok\n' "$host" "$unit" >"$body"
    notify_ping "$key" success --body "$body"
    ;;
  fail)
    {
      printf '%s %s failed\n\n' "$host" "$unit"
      "$systemctl_bin" status --no-pager --lines=20 "$unit" 2>&1 || true
    } >"$body"
    notify_ping "$key" fail --body "$body"
    ;;
esac
