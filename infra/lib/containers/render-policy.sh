#!/usr/bin/env bash
# Render one role's containers signature policy from the shared contract and
# that role's own registry table.
#
#   infra/lib/containers/render-policy.sh server   # the server image, and the edge's
#   infra/lib/containers/render-policy.sh laptop   # the laptop image
#   infra/lib/containers/render-policy.sh tang     # the tang image
#
# The table is named by role, not by the machine: the token that says nothing
# inside a single-host image is not a name, and the server and the edge ship the
# same one because they trust the same registries under the same key
# (decision:names-are-nominal-only-outside-the-fleet).
#
# The policy is one contract with one role difference, and the difference is
# which registries this host trusts and under which key. So the file splits in
# two: policy.json is the half no host may vary (reject by default, and the
# transports that never reach a registry at all), and policy.d/<role>.json is the
# docker repository map that is that role's.
#
# Nothing carries a rendered copy: each Containerfile renders at build time,
# infra/scripts/render-ignition.sh renders the document the installer writes, the
# publish job renders the one entry it pulls with, and infra/scripts/check/lib-drift.sh
# renders every role to prove the halves still compose. A second copy of the
# finished document is the thing this file exists to make impossible.
#
# jq is the renderer because every consumer already has it: each image runs it at
# build time and the publish runner ships it.
set -euo pipefail

here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)

if (($# != 1)); then
  printf 'usage: %s <role>\n' "${0##*/}" >&2
  printf '  roles: %s\n' "$(cd -- "$here/policy.d" && printf '%s ' *.json | sed 's/\.json//g')" >&2
  exit 2
fi

role=$1
table=$here/policy.d/$role.json
if [[ -s $table ]]; then
  jq --indent 4 --slurpfile table "$table" '.transports = ({docker: $table[0]} + .transports)' "$here/policy.json"
  exit 0
fi
# A role with no table would render a policy that trusts nothing but its base,
# which the image pulls with, so it would only fail at the first signed pull.
printf '%s: no registry table for %q (%s)\n' "${0##*/}" "$role" "${table#"$here"/}" >&2
exit 2
