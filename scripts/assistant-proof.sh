#!/usr/bin/env bash
# Prove the personal-assistant cutover from the tailnet and from inside the
# assistant's boundary. Run on smortress after the operator apply.
#
# Every leg is named, and a failed leg does not hide the next: the script
# collects the failures and exits 1 if any remain. It never prints the assistant
# password: the decrypted file is read into a 0600 curl config and removed on
# exit.
set -euo pipefail

tailnet=${SMORTRESS_TAILNET:-stonecat-jazz.ts.net}
user=smores
user_home=/var/home/$user
password_file=/run/homelab/secrets/agent-ui-assistant-password.yaml
state=/var/lib/state/agent/local
model_dir=/var/lib/cache/agent/model
curl_config=$(mktemp)
trap 'rm -f "$curl_config"' EXIT
failures=0

ok() { printf 'ok   %s\n' "$*"; }
bad() {
  printf 'FAIL %s\n' "$*" >&2
  failures=$((failures + 1))
}
leg() { # name command...
  local name=$1
  shift
  if "$@"; then ok "$name"; else bad "$name"; fi
}

[[ $(id -u) -eq 0 ]] || {
  echo "assistant-proof: run with sudo" >&2
  exit 2
}
[[ -s $password_file ]] || {
  echo "assistant-proof: $password_file is missing; sops-decrypt did not run" >&2
  exit 2
}
install -m 0600 /dev/null "$curl_config"
escaped=$(tr -d '\n' <"$password_file" | sed 's/[\\"]/\\&/g')
{
  printf 'user = "opencode:%s"\n' "$escaped"
  printf 'url = "https://assistant.%s/api/info"\n' "$tailnet"
} >"$curl_config"

leg "assistant login shell answers 200" \
  curl -fsS -o /dev/null "https://assistant.$tailnet/"
leg "assistant API authenticates" \
  bash -c "curl -fsS -K '$curl_config' | jq -e '.version' >/dev/null"
leg "agent login shell answers 200" \
  curl -fsS -o /dev/null "https://agent.$tailnet/"
leg "the retired opencode Service does not resolve" \
  bash -c "! getent hosts opencode.$tailnet >/dev/null 2>&1"

leg "the assistant offers the local model" \
  bash -c "sudo -u $user -H $user_home/.local/bin/opencode-assistant models | grep -qx 'local/local-agent'"
leg "a one-turn session runs on local/local-agent" \
  bash -c "sudo -u $user -H $user_home/.local/bin/opencode-assistant run \
    --model local/local-agent 'Reply with exactly OK' | grep -qi ok"

leg "a read-only data-plane tree is readable" \
  podman exec agent-local test -r /srv/files/vault
leg "a write to the vault is refused" \
  bash -c "! podman exec agent-local sh -c 'printf proof > /srv/files/vault/.assistant-proof'"
leg "todos accepts a write" \
  podman exec agent-local sh -c 'printf proof > /srv/files/todos/.assistant-proof && rm -f /srv/files/todos/.assistant-proof'
leg "the assistant cannot reach the public internet" \
  bash -c "! podman exec agent-local python3 -c 'import socket; socket.create_connection((\"1.1.1.1\", 443), 3)'"

leg "no nanobot container is running or stopped" \
  bash -c "! podman ps -a --format '{{.Names}} {{.Image}}' | grep -qi nanobot"
leg "no nanobot image is installed" \
  bash -c "! podman images --format '{{.Repository}}:{{.Tag}}' | grep -qi nanobot"
leg "the retired Inkling model is gone" \
  test ! -e "$model_dir/Inkling-2-Mini-Uncensored-AD-Q4_K.gguf"
leg "the retired nanobot config is gone" \
  test ! -e "$state/config.json"
leg "the retired nanobot home is gone" \
  test ! -e "$state/.nanobot"
for dir in watch quarantine index; do
  leg "the collector tree $dir survives" test -d "$state/$dir"
done

leg "the Qwen4 primary shard is installed" \
  test -s "$model_dir/Qwen4-35B-A3B-abliterated-UD-IQ4_XS-00001-of-00002.gguf"
leg "the model container is running the alias" \
  bash -c "podman exec agent-local curl -fsS http://agent-model:8080/v1/models | jq -e '.data[0].id == \"local-agent\"' >/dev/null"

printf '\nassistant-proof: %d failed\n' "$failures"
if ((failures == 0)); then
  printf 'Record the human sign-off in hosts/server/runbook.md §5.25.\n'
fi
((failures == 0))
