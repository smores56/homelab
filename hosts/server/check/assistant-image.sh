# shellcheck shell=bash
# shellcheck disable=SC2016,SC2034,SC2154  # helpers and globals come from the entrypoint
# The personal assistant's runtime image. It is the agent-runtime toolchain plus
# a pinned OpenCode bootstrap; the live server prefers the volume-resident
# current/last-good tree, so this image is the offline fallback, not the only
# path.

assistant_image=apps/images/assistant/Containerfile
assistant_entrypoint=apps/images/assistant/entrypoint.sh
assistant_pins=units/platform/state/pins.env

check "the assistant image exists" test -f "$assistant_image"
check "the assistant image starts from the agent-runtime toolchain" \
  grep -qF 'FROM ghcr.io/smores56/homelab/agent-runtime:latest' "$assistant_image"
check "the assistant image pins the OpenCode release" \
  grep -qE '^ARG OPENCODE_VERSION=' "$assistant_image"
check "the assistant image verifies the release checksum" \
  grep -qF 'OPENCODE_SHA256' "$assistant_image"
check "the assistant image ships the entrypoint" \
  grep -qF 'COPY apps/images/assistant/entrypoint.sh /usr/libexec/assistant-entrypoint' "$assistant_image"
check "the assistant entrypoint prefers the current tree" \
  grep -qF 'bin/current/opencode' "$assistant_entrypoint"
check "the assistant entrypoint keeps a last-good fallback" \
  grep -qF 'bin/last-good/opencode' "$assistant_entrypoint"
check "the assistant entrypoint falls back to the image bootstrap" \
  grep -qF '/opt/opencode/bootstrap/opencode' "$assistant_entrypoint"
check "the assistant image is in the publish plan" \
  grep -qF "'assistant|apps/images/assistant/Containerfile'" infra/scripts/publish-plan.sh
check "the assistant image derives from the agent-runtime tag" \
  grep -qF 'derives_from["apps/images/assistant/Containerfile"]=apps/images/agent-runtime/Containerfile' infra/scripts/publish-plan.sh
