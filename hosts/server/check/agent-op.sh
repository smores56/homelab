# shellcheck shell=bash
# shellcheck disable=SC2016,SC2034,SC2154  # helpers and globals come from the entrypoint
# The agents' scoped 1Password CLI (SDLC: agent sandbox, agent-scoped-op).
#
# One credential, one mount: the service-account token is a Podman secret read by
# the op wrapper, never an Environment= and never argv. Both agent images carry a
# checksum-pinned binary under /usr/lib/1password and the wrapper at
# /usr/local/bin/op; only the two agent Quadlets declare the secret, so the
# personal agent and every non-agent container have no token to find.

agent_op_images=(
  images/agent-runtime/Containerfile
  images/nanobot/Containerfile
)
agent_op_units=(
  hosts/server/units/quadlet/agent-general.container
  hosts/server/units/quadlet/agent-opencode.container
)
agent_op_mount='Secret=agent-1password-service-account,type=mount,target=/run/secrets/agent-1password-service-account,uid=1000,gid=1000,mode=0400'

# The wrapper body between the here-document's markers, without them: the images
# write it in the build rather than copying a file, so the plan's trigger filter
# needs no path beside the Containerfile and the two copies are comparable text.
agent_op_wrapper_body() { # containerfile
  sed -n "/^RUN cat > \/usr\/local\/bin\/op <<'OP_WRAPPER'$/,/^OP_WRAPPER$/p" "$1" |
    sed '1d;$d'
}

for agent_op_image in "${agent_op_images[@]}"; do
  check "$agent_op_image installs the pinned op" \
    has 'op_linux_amd64_v${OP_VERSION}.zip' "$agent_op_image"
  check "$agent_op_image verifies the op checksum" \
    has '${OP_SHA256}  /tmp/op.zip' "$agent_op_image"
  check "$agent_op_image writes the op wrapper and makes it executable" \
    has "RUN cat > /usr/local/bin/op <<'OP_WRAPPER'" "$agent_op_image"
  check "$agent_op_image's op wrapper reads the service-account mount" \
    has 'token_file=${OP_SERVICE_ACCOUNT_TOKEN_FILE:-/run/secrets/agent-1password-service-account}' "$agent_op_image"
  check "$agent_op_image's op wrapper execs the library binary" \
    has 'exec /usr/lib/1password/op "$@"' "$agent_op_image"
  check "$agent_op_image's op wrapper keeps the daemon pid in its private dir" \
    has 'XDG_RUNTIME_DIR=$OP_CONFIG_DIR' "$agent_op_image"
done
check "the op wrapper is mode 0755 in both images" \
  test -z "$(grep -L '^RUN chmod 0755 /usr/local/bin/op$' "${agent_op_images[@]}")"
check "both images write the same op wrapper" \
  cmp -s <(agent_op_wrapper_body images/agent-runtime/Containerfile) \
  <(agent_op_wrapper_body images/nanobot/Containerfile)
check "the op wrapper body parses as shell" \
  sh -n <(agent_op_wrapper_body images/agent-runtime/Containerfile)
# The pin is read the way the build reads it, off the file's own line: the ARG
# default and lib/pins.env are two copies of one value, and a bump that moves one
# image is the failure this names.
check "both images pin the op release from lib/pins.env" \
  test "$(sed -n 's/^ARG OP_VERSION=//p' "${agent_op_images[@]}" | sort -u)" = \
  "$(sed -n 's/^OP_VERSION=//p' lib/pins.env)"
check "both images verify the op release against lib/pins.env" \
  test "$(sed -n 's/^ARG OP_SHA256=//p' "${agent_op_images[@]}" | sort -u)" = \
  "$(sed -n 's/^OP_SHA256=//p' lib/pins.env)"

for agent_op_unit in "${agent_op_units[@]}"; do
  check "$(basename "$agent_op_unit") mounts the service-account token at 0400" \
    has "$agent_op_mount" "$agent_op_unit"
done
check "only the two agent Quadlets declare the service-account token" \
  test "$(grep -rlF -- 'Secret=agent-1password-service-account' hosts/server/units/quadlet | wc -l)" -eq 2
check "no unit puts the token in an environment value" \
  lacks 'Environment=OP_SERVICE_ACCOUNT_TOKEN' hosts/server/units/quadlet

check "the service-account token has an index row" \
  has '"name": "agent-1password-service-account.yaml"' secrets/index.json
check "quadlet-secrets creates the service-account token" \
  has 'agent-1password-service-account' hosts/server/scripts/quadlet-secrets.sh
