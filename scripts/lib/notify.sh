#!/usr/bin/env bash
# One sender for every pinger in this repository.
#
# The document holds one URL per check, keyed by what the check watches, so a
# host can carry a key document and still be unable to page a check it does not
# own. The URL is a capability: it reaches curl through a config file on stdin
# and never through argv.
#
#   notify_url <key>              print the key's URL; non-zero if absent
#   notify_ping <key> <success|fail|start> [--body FILE] [--require]
#
# Sourced, not executed: the callers already source lib/log.sh, and the install
# keeps every helper under /usr/libexec/lib.
#
# Files are read with sed, not a YAML parser: the document is one flat map of
# scalars, and the image carries no yq.

if ! declare -F warn >/dev/null; then
  _notify_log=${BASH_SOURCE[0]%/*}/log.sh
  [[ -r $_notify_log ]] || _notify_log=/usr/libexec/lib/log.sh
  # shellcheck source=/dev/null
  source "$_notify_log"
fi

# Resolved at call time, never at source time: a caller that exports its
# document path after sourcing must still be honoured.
notify_document() {
  printf '%s\n' "${DEPLOY_PING_SECRET:-/run/homelab/secrets/notifications.yaml}"
}

# The document is a flat `key: url` map. A key that is absent, or present with an
# empty value, is not a url: the caller must say so rather than post to nothing.
notify_url() { # <key> [file]
  local key=${1:?key required} file=${2:-$(notify_document)} url
  [[ -r $file ]] || return 1
  # The edge stages this file by hand, so a trailing comment is a likely typo
  # and not a url: strip it before the value is trusted.
  url=$(sed -n "s/^[[:space:]]*${key}[[:space:]]*:[[:space:]]*//p" "$file" 2>/dev/null |
    head -n 1 | sed -e 's/[[:space:]]#.*$//' -e 's/[[:space:]]*$//' \
      -e 's/^["'\'']//' -e 's/["'\'']$//')
  [[ -n $url ]] || return 1
  printf '%s\n' "$url"
}

notify_ping() { # <key> <success|fail|start> [--body FILE] [--require]
  local key=${1:?key required} action=${2:?action required} url body='' require=0
  shift 2
  while (($#)); do
    case $1 in
      --body)
        body=${2:-}
        shift 2
        ;;
      --require)
        require=1
        shift
        ;;
      *) shift ;;
    esac
  done

  if ! url=$(notify_url "$key"); then
    warn "no '$key' url in $(notify_document); not pinging"
    return "$require"
  fi
  case $action in
    success) ;;
    fail | start) url=${url%/}/$action ;;
    *)
      warn "unknown notify action: $action"
      return 0
      ;;
  esac
  url=${url//\\/\\\\}
  url=${url//\"/\\\"}

  local args=(--fail --silent --show-error --max-time "${NOTIFY_TIMEOUT:-10}" --config -)
  if [[ -n $body ]]; then
    if [[ -r $body ]]; then
      args+=(--data-binary "@$body")
    else
      warn "cannot read the body at $body; pinging without it"
    fi
  fi

  # A failed ping is a lost page, not a failed job: turning it into an exit
  # status would make every caller's failure path a retry loop.
  printf 'url = "%s"\n' "$url" |
    "${DEPLOY_CURL_BIN:-curl}" "${args[@]}" >/dev/null || {
      warn "could not notify '$key' ($action)"
      return "$require"
    }
  return 0
}
