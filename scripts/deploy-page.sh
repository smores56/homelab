#!/usr/bin/env bash
# OnFailure target: page the dead-man check with the unit that failed.
#
#   deploy-page <unit>
#
# The page carries what a person needs to start: the unit name and the tail of
# its status. The ping URL is a capability, so it travels in a curl config file
# and never in argv; the body goes through a 0600 file for the same reason.
set -euo pipefail

self_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
_smolib=$self_dir/lib/log.sh
[[ -r $_smolib ]] || _smolib=/usr/libexec/lib/log.sh
# shellcheck source=/dev/null
source "$_smolib"

(($# == 1)) || {
  printf 'usage: deploy-page <unit>\n' >&2
  exit 2
}
unit=$1
ping_secret=${DEPLOY_PING_SECRET:-/run/smortress/secrets/deploy-ping-url.yaml}
curl_bin=${DEPLOY_CURL_BIN:-curl}
systemctl_bin=${DEPLOY_SYSTEMCTL_BIN:-systemctl}

# Without the URL there is nowhere to page, and a failed page is not a reason to
# fail the OnFailure job into a loop.
if [[ ! -r $ping_secret ]]; then
  warn "no ping url at $ping_secret; not paging $unit"
  exit 0
fi
url=$(sed -n 's/^[[:space:]]*//; s/[[:space:]]*$//; /^$/d; p; q' "$ping_secret" 2>/dev/null) || url=""
if [[ -z $url ]]; then
  warn "the ping url at $ping_secret is empty; not paging $unit"
  exit 0
fi
url=${url%/}/fail
url=${url//\\/\\\\}
url=${url//\"/\\\"}

cfg=$(mktemp)
body=$(mktemp)
trap 'rm -f -- "$cfg" "$body"' EXIT
chmod 0600 "$cfg" "$body"
printf 'url = "%s"\n' "$url" >"$cfg"
{
  printf '%s failed\n\n' "$unit"
  "$systemctl_bin" status --no-pager --lines=20 "$unit" 2>&1 || true
} >"$body"

"$curl_bin" --fail --silent --show-error --max-time 10 --config "$cfg" \
  --data-binary @"$body" >/dev/null ||
  warn "could not page $unit"
