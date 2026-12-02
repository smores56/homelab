# shellcheck shell=bash
# shellcheck disable=SC2016,SC2034,SC2154  # the driver's globals, and the single-quoted literals these greps match
#
# signing: the shared key, the policy it renders and the registry that carries it.

# The key, the policy and the sudoers gate are the ones lib/ holds for every
# host: this tree carries no copy, so what is asserted is the file the image
# copies and, for the policy, the document the renderer produces from the shared
# contract and this host's registry table (SDLC #1024).
if grep -q 'BEGIN PUBLIC KEY' "$repo/lib/containers/cosign.pub" 2>/dev/null; then
  ok "cosign.pub is a PEM public key"
else
  bad "cosign.pub is a PEM public key" "$repo/lib/containers/cosign.pub is missing or not PEM"
fi
policy=$(mktemp)
"$repo/lib/containers/render-policy.sh" smorespro >"$policy" 2>/dev/null

if [[ -s $policy ]]; then
  if jq -e '.default[0].type == "reject"' "$policy" >/dev/null 2>&1; then
    ok "policy.json rejects by default"
  else
    bad "policy.json rejects by default"
  fi
  if jq -e '.transports.docker["ghcr.io/smores56/homelab-platform/laptop"][0].signedIdentity.type == "matchRepository"' \
    "$policy" >/dev/null 2>&1; then
    ok "policy.json scopes the signing key to this repository"
  else
    bad "policy.json scopes the signing key to this repository"
  fi
  if jq -e '.transports | to_entries | all(.value | type == "object")' \
    "$policy" >/dev/null 2>&1; then
    ok "policy.json transport values are objects"
  else
    bad "policy.json transport values are objects" "each transport maps a repository name to requirements"
  fi
  if jq -e '.transports.docker["ghcr.io/smores56/homelab-platform/laptop"][0].keyPath == "/etc/pki/containers/smorespro.pub"' \
    "$policy" >/dev/null 2>&1; then
    ok "policy.json points at the shipped public key"
  else
    bad "policy.json points at the shipped public key"
  fi
else
  bad "lib/containers renders this host's policy.json" \
    "$repo/lib/containers/render-policy.sh smorespro produced nothing"
fi
rm -f "$policy"

if grep -q 'use-sigstore-attachments: true' \
  "$repo/lib/containers/registries.d/ghcr.io-smortress.yaml" 2>/dev/null; then
  ok "registries.d enables sigstore attachments for the image repository"
else
  bad "registries.d enables sigstore attachments for the image repository"
fi
