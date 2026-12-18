#!/usr/bin/env bash
# Run Pants with bounded NativeLink remote execution when the GitHub identity
# allows it, and fall back locally otherwise.
#
# usage: infra/scripts/remote-pants.sh <pants args...>
#
# The caller passes the Pants goals and flags (for example `test ::` or
# `--changed-since=<sha> --changed-dependents=transitive list`). Same-repository
# pull requests run in NativeLink's `pr` instance and pushes to `refs/heads/main`
# run in `main`; forks, dispatches, scheduled runs and every other event stay
# local without requesting a credential. The job's `id-token: write` lets this
# helper exchange its GitHub OIDC token at `builder.sammohr.dev/ca/<tier>` for a
# one-hour mTLS client certificate. It checks the builder and its execution
# capabilities before enabling remote execution; any auth, health or remote
# Pants failure retries the same command locally with remote execution disabled.
# Remote execution is never required for a build to succeed, and the Pants
# remote deadline bounds a queued or wedged action before that retry.
set -euo pipefail
umask 077

builder_url=https://builder.sammohr.dev
builder_host=builder.sammohr.dev

# Tier selection: only a same-repository pull request and a direct push to main
# receive a credential. A fork PR has no `PR_HEAD_REPO` match and stays local;
# a missing head repository (for example a deleted fork) fails closed to local.
tier=''
case ${GITHUB_EVENT_NAME:-} in
  pull_request)
    if [[ -n ${PR_HEAD_REPO:-} && ${PR_HEAD_REPO:-} == "${GITHUB_REPOSITORY:-}" ]]; then
      tier="pr"
    fi
    ;;
  push)
    if [[ ${GITHUB_REF:-} == refs/heads/main ]]; then
      tier="main"
    fi
    ;;
esac

run_local() {
  pants --remote-execution=false --remote-cache-read=false --remote-cache-write=false "$@"
}

if [[ -z $tier ]]; then
  exec pants --remote-execution=false --remote-cache-read=false --remote-cache-write=false "$@"
fi

work=''
cleanup() {
  if [[ -n $work ]]; then
    rm -rf -- "$work"
  fi
}
trap cleanup EXIT HUP INT TERM

work=$(mktemp -d) || {
  printf 'remote-pants: cannot create a temporary directory; running locally with remote execution disabled\n' >&2
  run_local "$@"
  exit $?
}

request_oidc() {
  local url=${ACTIONS_ID_TOKEN_REQUEST_URL:-}
  local request_token=${ACTIONS_ID_TOKEN_REQUEST_TOKEN:-}
  local separator='?' token
  [[ -n $url && -n $request_token ]] || return 1
  if [[ $url == *\?* ]]; then
    separator='&'
  fi
  if ! curl -fsS --connect-timeout 15 --max-time 30 \
    -H "Authorization: bearer $request_token" \
    "${url}${separator}audience=nativelink-${tier}" \
    -o "$work/oidc.json"; then
    return 1
  fi
  chmod 0600 "$work/oidc.json" || return 1
  token=$(jq -r '.value // empty' "$work/oidc.json") || return 1
  [[ -n $token && $token != null ]] || return 1
  printf '%s' "$token" >"$work/oidc.token" || return 1
  chmod 0600 "$work/oidc.token" || return 1
}

fetch_trust_roots() {
  if ! curl -fsS --connect-timeout 15 --max-time 30 \
    "$builder_url/ca/$tier/roots.pem" -o "$work/tier-root.crt"; then
    return 1
  fi
  {
    if [[ -r /etc/ssl/certs/ca-certificates.crt ]]; then
      cat /etc/ssl/certs/ca-certificates.crt
    fi
    cat "$work/tier-root.crt"
  } >"$work/builder-roots.pem" || return 1
  [[ -s $work/builder-roots.pem ]]
}

mint_client_certificate() {
  local token
  token=$(cat "$work/oidc.token") || return 1
  # `step ca certificate` writes an unencrypted 0600 key without prompting, so
  # it takes no password flag. `--root` carries the public roots for the
  # edge's ACME certificate and the tier root the CA publishes.
  if ! step ca certificate "$builder_host" "$work/client.crt" "$work/client.key" \
    --ca-url "$builder_url/ca/$tier" \
    --root "$work/builder-roots.pem" \
    --token "$token" \
    --force >"$work/step.log" 2>&1; then
    rm -f -- "$work/oidc.token" "$work/oidc.json"
    return 1
  fi
  rm -f -- "$work/oidc.token" "$work/oidc.json"
  chmod 0600 "$work/client.key" || return 1
}

ca_health() {
  curl -fsS --connect-timeout 10 --max-time 20 \
    "$builder_url/ca/$tier/health" >/dev/null
}

health_check() {
  local frame="$work/get-capabilities.frame"
  local body="$work/get-capabilities.body"
  local status=''
  # GetCapabilitiesRequest{instance_name: tier}: field 1, length-delimited.
  case $tier in
    pr) printf '\000\000\000\000\004\012\002pr' >"$frame" || return 1 ;;
    main) printf '\000\000\000\000\006\012\004main' >"$frame" || return 1 ;;
    *) return 1 ;;
  esac
  status=$(curl -sS --http2 --connect-timeout 10 --max-time 20 \
    --cacert "$work/builder-roots.pem" \
    --cert "$work/client.crt" \
    --key "$work/client.key" \
    -o "$body" -w '%{http_code}' \
    -H 'content-type: application/grpc' \
    -H 'te: trailers' \
    --data-binary "@$frame" \
    "$builder_url/build.bazel.remote.execution.v2.Capabilities/GetCapabilities") || return 1
  [[ $status == 200 ]] || return 1
  [[ -f $body ]] || return 1
  # The response must be one uncompressed gRPC frame carrying ServerCapabilities
  # with ExecutionCapabilities.exec_enabled true for this instance. An unknown
  # instance_name still returns a 200 with cache capabilities only, so a body
  # length check alone would enable remote execution without execution support.
  python3 - "$body" <<'PY'
import sys

data = open(sys.argv[1], "rb").read()
if len(data) < 5 or data[0] != 0:
    sys.exit(1)
size = int.from_bytes(data[1:5], "big")
payload = data[5 : 5 + size]
if len(payload) != size:
    sys.exit(1)


def fields(buf):
    i = 0
    while i < len(buf):
        key = buf[i]
        i += 1
        field, wire = key >> 3, key & 7
        if wire == 0:
            value = 0
            shift = 0
            while True:
                if i >= len(buf):
                    raise ValueError("truncated varint")
                byte = buf[i]
                i += 1
                value |= (byte & 0x7F) << shift
                if not byte & 0x80:
                    break
                shift += 7
            yield field, wire, value
        elif wire == 2:
            length = 0
            shift = 0
            while True:
                if i >= len(buf):
                    raise ValueError("truncated length")
                byte = buf[i]
                i += 1
                length |= (byte & 0x7F) << shift
                if not byte & 0x80:
                    break
                shift += 7
            if i + length > len(buf):
                raise ValueError("truncated field")
            yield field, wire, buf[i : i + length]
            i += length
        elif wire == 1:
            if i + 8 > len(buf):
                raise ValueError("truncated fixed64")
            yield field, wire, buf[i : i + 8]
            i += 8
        elif wire == 5:
            if i + 4 > len(buf):
                raise ValueError("truncated fixed32")
            yield field, wire, buf[i : i + 4]
            i += 4
        else:
            raise ValueError("unsupported wire type")


try:
    execution = [value for field, wire, value in fields(payload) if field == 2 and wire == 2]
    if len(execution) != 1:
        sys.exit(1)
    enabled = [value for field, wire, value in fields(execution[0]) if field == 2 and wire == 0]
except ValueError:
    sys.exit(1)
sys.exit(0 if enabled == [1] else 1)
PY
}

prepare_remote() {
  ca_health || return 1
  request_oidc || return 1
  fetch_trust_roots || return 1
  mint_client_certificate || return 1
  health_check || return 1
}

if ! prepare_remote; then
  printf 'remote-pants: remote execution unavailable; running locally with remote execution disabled\n' >&2
  run_local "$@"
  exit $?
fi

cache_write=false
if [[ $tier == main ]]; then
  cache_write=true
fi

remote_flags=(
  --remote-provider=reapi
  --remote-execution=true
  --remote-cache-read=true
  "--remote-cache-write=$cache_write"
  "--remote-store-address=grpcs://$builder_host"
  "--remote-execution-address=grpcs://$builder_host"
  "--remote-instance-name=$tier"
  --remote-execution-overall-deadline-secs=300
  "--remote-ca-certs-path=$work/builder-roots.pem"
  "--remote-client-certs-path=$work/client.crt"
  "--remote-client-key-path=$work/client.key"
)

if pants "${remote_flags[@]}" "$@"; then
  exit 0
fi

printf 'remote-pants: remote Pants failed; retrying locally with remote execution disabled\n' >&2
run_local "$@"
