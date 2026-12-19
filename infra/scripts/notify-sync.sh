#!/usr/bin/env bash
# Hold the account to the declaration.
#
#   infra/scripts/notify-sync.sh --assert [--strict] [--repo DIR]
#
# units/platform/state/notify/checks.tsv is what this repository believes its checks are. Nothing
# in the tree can see the account, so a check deleted in the web UI, or one whose
# period drifted when it was recreated, is invisible until it fails to page —
# which is the worst moment to learn it. This reads the account through the
# Management API with a READ-ONLY key and compares.
#
# Read-only on purpose: the API can list integrations but not create them, and a
# tool that could delete checks would be a way to lose a dead-man switch
# silently. The only way a check changes here is a human or the dashboard.
#
# A check is compared by slug, which is the key in the `notifications` document,
# so one word identifies the declaration, the pinger and the account row. The API
# calls the period `timeout`; `period` is accepted too because the older API and
# some self-hosted builds answer with it.
#
# Extras -- checks in the account the declaration does not name -- are reported
# as `note` and pass unless --strict, because the account is shared with a human
# who may keep a check of their own; missing checks and wrong periods always fail.
#
# Exit 0 when the account matches; 1 otherwise, with one `FAIL <what>: <why>`
# per problem and `N checks, N problems`.
set -uo pipefail

self=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)/$(basename -- "${BASH_SOURCE[0]}")
repo=$(cd -- "$(dirname -- "$self")/../.." && pwd -P)
# shellcheck source=/dev/null
source "$repo/units/platform/state/shell/tsv.bash"
api=${HEALTHCHECKS_URL:-https://healthchecks.io}
curl_bin=${CURL_BIN:-curl}
strict=0

while (($#)); do
  case $1 in
    --assert) ;;
    --strict) strict=1 ;;
    --repo)
      repo=${2:?--repo needs a directory}
      shift
      ;;
    -h | --help)
      sed -n '2,9p' "$self"
      exit 0
      ;;
    *)
      printf 'usage: notify-sync.sh --assert [--strict] [--repo DIR]\n' >&2
      exit 2
      ;;
  esac
  shift
done

declaration=$repo/units/platform/state/notify/checks.tsv
problems=0
checks=0
ok() {
  checks=$((checks + 1))
  printf 'ok   %s\n' "$1"
}
fail() {
  checks=$((checks + 1))
  problems=$((problems + 1))
  printf 'FAIL %s: %s\n' "$1" "$2"
}
note() { printf 'note %s\n' "$1"; }

seconds() { # <5m|45m|1h|1d>
  local value=${1%?} unit=${1: -1}
  case $unit in
    s) printf '%d\n' "$value" ;;
    m) printf '%d\n' $((value * 60)) ;;
    h) printf '%d\n' $((value * 3600)) ;;
    d) printf '%d\n' $((value * 86400)) ;;
    *) return 1 ;;
  esac
}

if [[ -z ${HEALTHCHECKS_API_KEY:-} ]]; then
  fail "the account can be read" "HEALTHCHECKS_API_KEY is unset (a read-only project key)"
  printf '%d checks, %d problems\n' "$checks" "$problems"
  exit 1
fi

# The key is a capability, so it travels in a curl config and never in argv.
cfg=$(mktemp)
trap 'rm -f -- "$cfg"' EXIT
chmod 0600 "$cfg"
printf 'header = "X-Api-Key: %s"\n' "$HEALTHCHECKS_API_KEY" >"$cfg"

live=$("$curl_bin" --fail --silent --show-error --max-time 20 --config "$cfg" \
  "$api/api/v3/checks/" 2>/dev/null |
  jq -r '.checks[] | [.slug, .name, (.timeout // .period), .grace] | @tsv' 2>/dev/null)
if [[ -z $live ]]; then
  fail "the account can be read" "$api/api/v3/checks/ returned no checks (wrong key, or the API changed)"
  printf '%d checks, %d problems\n' "$checks" "$problems"
  exit 1
fi

declare -A live_period=() live_grace=()
while IFS=$'\t' read -r slug _name period grace; do
  live_period[$slug]=$period
  live_grace[$slug]=$grace
done <<<"$live"

declare -A declared=()
declaration_rows=$(tsv_rows "$declaration" 5 5) ||
  fail "the declaration parses" "$declaration has a row without its five columns"
while IFS=$'\t' read -r name period grace _delivery _pingers; do
  [[ -n $name ]] || continue
  declared[$name]=1
  if [[ -z ${live_period[$name]:-} ]]; then
    fail "$name is in the account" "the declaration names it and the account does not (create it, or delete the row)"
    continue
  fi
  want_period=$(seconds "$period") || want_period=$period
  want_grace=$(seconds "$grace") || want_grace=$grace
  if [[ ${live_period[$name]} != "$want_period" ]]; then
    fail "$name has its declared period" "declared $period (${want_period}s), account has ${live_period[$name]}s"
  fi
  if [[ ${live_grace[$name]} != "$want_grace" ]]; then
    fail "$name has its declared grace" "declared $grace (${want_grace}s), account has ${live_grace[$name]}s"
  fi
done <<<"$declaration_rows"

while IFS=$'\t' read -r slug name _period _grace; do
  [[ -n ${declared[$slug]:-} ]] && continue
  if ((strict)); then
    fail "the account has no undeclared check" "$slug ($name) is not in $declaration"
  else
    note "$slug ($name) is in the account and not in $declaration"
  fi
done <<<"$live"

((problems == 0)) && ok "the account matches $declaration (${#declared[@]} check(s))"
printf '%d checks, %d problems\n' "$checks" "$problems"
((problems == 0))
