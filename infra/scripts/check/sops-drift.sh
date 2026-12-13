#!/usr/bin/env bash
# Fail when this repository's SOPS configuration drifts from its own policy.
#
#   infra/scripts/check/sops-drift.sh
#
# `infra/scripts/sops-policy.py` is canonical here (SDLC #1058). It is not vendored
# from another repository and this check never fetches one. Dotfiles keeps a
# byte-identical copy and compares toward this repository in its own test, so
# the dependency runs one way: a human environment may audit the machine, never
# the reverse.
#
# Two rules, both offline and keyless:
#
#   1. `.sops.yaml` is exactly what the canonical policy renders for the
#      platform profile, so a hand-edited recipient or creation rule fails here
#      instead of at the next `sops` run.
#   2. every tracked ciphertext passes `sops-policy.py check --repo .`: its age
#      recipients are the canonical set, every encrypted file is matched by a
#      creation rule, and every path the policy says must be encrypted is.
#
# Exit 0 when both hold; otherwise one `FAIL <what>: <why>` line per problem and
# `N checks, N problems`, in the style of infra/scripts/check/lib-drift.sh.
set -uo pipefail

repo=$(CDPATH='' cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd -P)
policy=$repo/infra/scripts/sops-policy.py
config=$repo/.sops.yaml
profile=platform

# shellcheck source=infra/scripts/check/lib.sh
. "$repo/infra/scripts/check/lib.sh"

tmp=$(mktemp -d) || exit 1
trap 'rm -rf -- "$tmp"' EXIT

if [[ ! -f $policy ]]; then
  fail 'the canonical policy exists' "no $policy; the policy is this repository's own"
else
  # --- 1. the committed config is the canonical render ----------------------

  if [[ ! -f $config ]]; then
    fail "the committed config is the canonical render" \
      '.sops.yaml is missing; every secrets/ ciphertext is keyed by it'
  elif python3 "$policy" render --profile "$profile" >"$tmp/rendered" 2>"$tmp/render.err"; then
    if cmp -s "$config" "$tmp/rendered"; then
      ok "the committed config is the canonical render"
    else
      fail "the committed config is the canonical render" \
        '.sops.yaml differs from infra/scripts/sops-policy.py; render it rather than editing a recipient'
      diff -u "$config" "$tmp/rendered" | sed -n '3,14p' | sed 's/^/     /'
    fi
  else
    fail "the canonical policy renders profile $profile" \
      "$(head -n1 "$tmp/render.err")"
  fi

  # --- 2. the ciphertext and config pass the keyless policy check -----------

  if out=$(python3 "$policy" check --repo "$repo" 2>&1); then
    ok "the policy check accepts the ciphertext and config ($out)"
  else
    fail 'the policy check accepts the ciphertext and config' "$out"
  fi
fi

summary
