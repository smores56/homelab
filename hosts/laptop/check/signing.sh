# shellcheck shell=bash
# shellcheck disable=SC2016,SC2034,SC2154  # the driver's globals, and the single-quoted literals these greps match
#
# signing: the shared key, the policy it renders and the registry that carries it.

# The key, the policy and the sudoers gate are the ones units/platform/state/ holds for every
# host: this tree carries no copy, so what is asserted is the file the image
# copies and, for the policy, the document the renderer produces from the shared
# contract and this host's registry table (SDLC #1024).
if grep -q 'BEGIN PUBLIC KEY' "$repo/units/platform/state/containers/cosign.pub" 2>/dev/null; then
  ok "cosign.pub is a PEM public key"
else
  bad "cosign.pub is a PEM public key" "$repo/units/platform/state/containers/cosign.pub is missing or not PEM"
fi
policy=$(mktemp)
"$repo/units/platform/state/containers/render-policy.sh" laptop >"$policy" 2>/dev/null

if [[ -s $policy ]]; then
  if jq -e '.default[0].type == "reject"' "$policy" >/dev/null 2>&1; then
    ok "policy.json rejects by default"
  else
    bad "policy.json rejects by default"
  fi
  if jq -e '.transports.docker["ghcr.io/smores56/homelab/laptop"][0].signedIdentity.type == "matchRepository"' \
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
  if jq -e '.transports.docker["ghcr.io/smores56/homelab/laptop"][0].keyPath == "/etc/pki/containers/homelab.pub"' \
    "$policy" >/dev/null 2>&1; then
    ok "policy.json points at the shipped public key"
  else
    bad "policy.json points at the shipped public key"
  fi
  if jq -e '.transports.docker["ghcr.io/smores56/homelab-platform/laptop"][0].keyPath == "/etc/pki/containers/homelab.pub"' \
    "$policy" >/dev/null 2>&1; then
    ok "policy.json keeps the old repository for rollback"
  else
    bad "policy.json keeps the old repository for rollback"
  fi
else
  bad "units/platform/state/containers renders this host's policy.json" \
    "$repo/units/platform/state/containers/render-policy.sh laptop produced nothing"
fi
rm -f "$policy"

registries=$repo/units/platform/state/containers/registries.d/ghcr.io-homelab.yaml
if grep -q 'use-sigstore-attachments: true' "$registries" 2>/dev/null; then
  ok "registries.d enables sigstore attachments for the image repository"
else
  bad "registries.d enables sigstore attachments for the image repository"
fi

# containers/image resolves a repository's registries.d entry by its parent
# namespaces, so the laptop's repository must live inside one of the docker
# scopes this file enables. A repo that drifts out of the namespace loses the
# .sig lookaside and every pull is rejected at the signature lookup while the
# rest of this check stays green.
laptop_repo=$(sed -n 's/^IMAGE_REPO=//p' "$repo/units/platform/state/hosts.d/laptop.env")
if awk -v repo="$laptop_repo" '
  /^  [^ ].*:$/ {
    scope = $1
    sub(/:$/, "", scope)
    if (index(repo, scope) == 1 &&
        (length(repo) == length(scope) || substr(repo, length(scope) + 1, 1) == "/")) found = 1
  }
  END { exit !found }
' "$registries"; then
  ok "registries.d covers the laptop repository"
else
  bad "registries.d covers the laptop repository" \
    "$laptop_repo is outside every docker scope in $registries"
fi
