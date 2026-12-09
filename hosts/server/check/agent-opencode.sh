# shellcheck shell=bash
# shellcheck disable=SC2016,SC2034,SC2154  # helpers and globals come from the entrypoint
# The code agent's slice of the sandbox (SDLC: agent sandbox, agent-opencode-live).
#
# What this proves is the difference between the phone app on the host and the
# same app behind the container boundary: the image is the signed runtime plus a
# pinned OpenCode release, the Quadlet joins the general bridge with only the
# two live data trees and a detached session volume writable, the config and
# skills are read-only, the server password is a Podman secret, and the only
# Serve route for `svc:opencode` is the container's loopback publish. The host
# user service may stay until the retire task; the port and the session store
# are what keep it from being the process the app reaches.

agent_opencode_quadlet=hosts/server/units/quadlet/agent-opencode.container
agent_opencode_containerfile=images/agent-opencode/Containerfile
agent_opencode_entrypoint=images/agent-opencode/entrypoint.sh
agent_opencode_config=hosts/server/sysext/opencode/opencode.json
agent_opencode_serve=hosts/server/scripts/tailscale-serve.sh
host_opencode_service=hosts/server/rootfs/usr/lib/systemd/user/opencode.service

# The directives, not the comments: the unit explains the retired port and the
# things it must never mount, so a whole-file grep would fail on its own prose.
agent_opencode_directives() {
  grep -E '^(Image|AutoUpdate|Network|User|Environment|Volume|Secret|Tmpfs|PublishPort|ReadOnly|NoNewPrivileges|DropCapability|WorkingDir|Exec|Entrypoint)=' \
    "$agent_opencode_quadlet"
}
lacks_directive() { ! agent_opencode_directives | grep -qF -- "$1"; }
json_ok() { jq -e . "$1" >/dev/null; }
no_literal_password() {
  ! grep -qE 'OPENCODE_SERVER_PASSWORD=[^$]' "$agent_opencode_entrypoint"
}

# --- the image ---------------------------------------------------------------

check "agent-opencode builds from the signed runtime image" \
  grep -qxF 'FROM ghcr.io/smores56/homelab-platform/agent-runtime:latest' \
  "$agent_opencode_containerfile"
check "agent-opencode is a built image row" \
  grep -qF "'agent-opencode|built:images/agent-opencode/Containerfile'" scripts/quadlet-images.sh
check "agent-opencode is in the image ownership table" \
  grep -qF "'agent-opencode|standalone|images/agent-opencode/Containerfile'" scripts/check/app-images.sh
check "agent-opencode is in the publish plan" \
  grep -qF "'agent-opencode|images/agent-opencode/Containerfile'" scripts/publish-plan.sh
check "the publish workflow watches the image tree" \
  has '"images/agent-opencode/**"' .github/workflows/publish-images.yml
check "the image declares the OpenCode version pin" \
  grep -qE '^ARG OPENCODE_VERSION=v[0-9]+\.[0-9]+\.[0-9]+$' "$agent_opencode_containerfile"
check "the image declares the OpenCode checksum pin" \
  grep -qE '^ARG OPENCODE_SHA256=[0-9a-f]{64}$' "$agent_opencode_containerfile"
check "the image version pin is lib/pins.env" \
  test "$(sed -n 's/^ARG OPENCODE_VERSION=//p' "$agent_opencode_containerfile")" = \
  "$(sed -n 's/^OPENCODE_VERSION=//p' lib/pins.env)"
check "the image checksum pin is lib/pins.env" \
  test "$(sed -n 's/^ARG OPENCODE_SHA256=//p' "$agent_opencode_containerfile")" = \
  "$(sed -n 's/^OPENCODE_SHA256=//p' lib/pins.env)"
check "the image downloads the pinned release" \
  has 'releases/download/${OPENCODE_VERSION}/opencode-linux-x64.tar.gz' "$agent_opencode_containerfile"
check "the image verifies the release checksum" \
  has 'echo "${OPENCODE_SHA256}  /tmp/opencode.tar.gz" | sha256sum -c -' "$agent_opencode_containerfile"
check "the image proves the binary version at build time" \
  has 'test "$(HOME=/tmp opencode --version)" = "opencode ${OPENCODE_VERSION}"' \
  "$agent_opencode_containerfile"
check "the image installs the binary where the entrypoint execs it" \
  has 'install -m 0755 /tmp/opencode /usr/local/bin/opencode' "$agent_opencode_containerfile"
check "the image's default user is the platform uid" \
  grep -qxF 'USER 1000:1000' "$agent_opencode_containerfile"
check "the image ships the machine gh wrapper" \
  has 'images/nanobot/bin/gh' "$agent_opencode_containerfile"
check "the image ships the sdlc wrapper" \
  has 'images/nanobot/bin/sdlc' "$agent_opencode_containerfile"
check "the image ships the git credential helper" \
  has 'images/nanobot/bin/agent-git-credential' "$agent_opencode_containerfile"
check "the image sets the machine git identity" \
  has "git config --system user.name 'smores56-agent'" "$agent_opencode_containerfile"
check "the image installs the git credential helper" \
  has "credential.https://github.com.helper '!/usr/local/bin/agent-git-credential'" \
  "$agent_opencode_containerfile"
check "the image trusts the mounted repositories" \
  has "git config --system --add safe.directory '*'" "$agent_opencode_containerfile"
check "the image entrypoint reads the password secret" \
  has 'OPENCODE_SERVER_PASSWORD=$(cat "$password_file")' "$agent_opencode_entrypoint"
check "the image entrypoint never bakes the password" no_literal_password
check "the image is not built from the host home" \
  lacks '/home/' "$agent_opencode_containerfile"

# --- the Quadlet -------------------------------------------------------------

check "agent-opencode runs the signed mirror at :latest" \
  grep -qxF "Image=$(app_image_ref agent-opencode)" "$agent_opencode_quadlet"
check "agent-opencode re-resolves its tag" \
  grep -qxF 'AutoUpdate=registry' "$agent_opencode_quadlet"
check "agent-opencode joins the general network, not the host" \
  grep -qxF 'Network=agent-general.network' "$agent_opencode_quadlet"
check "agent-opencode runs as uid 1000" \
  grep -qxF 'User=1000:1000' "$agent_opencode_quadlet"
check "agent-opencode drops every capability" \
  grep -qxF 'DropCapability=ALL' "$agent_opencode_quadlet"
check "agent-opencode adds no privilege" \
  grep -qxF 'NoNewPrivileges=true' "$agent_opencode_quadlet"
check "agent-opencode has a read-only root" \
  grep -qxF 'ReadOnly=true' "$agent_opencode_quadlet"
check "agent-opencode replaces the runtime's anonymous /opt/data volume" \
  grep -qxF 'Tmpfs=/opt/data' "$agent_opencode_quadlet"
check "agent-opencode treats a SIGTERM stop as success" \
  grep -qxF 'SuccessExitStatus=143' "$agent_opencode_quadlet"
check "agent-opencode publishes only on loopback" \
  grep -qxF 'PublishPort=127.0.0.1:49375:49375' "$agent_opencode_quadlet"
check "agent-opencode serves the published port on the container address" \
  grep -qxF 'Exec=serve --hostname 0.0.0.0 --port 49375' "$agent_opencode_quadlet"
check "agent-opencode does not publish the host service port" \
  lacks_directive '49374'
check "agent-opencode mounts /srv/git read-write" \
  grep -qxF 'Volume=/srv/git:/srv/git' "$agent_opencode_quadlet"
check "agent-opencode mounts /srv/books read-write" \
  grep -qxF 'Volume=/srv/books:/srv/books' "$agent_opencode_quadlet"
check "agent-opencode mounts the general session volume" \
  grep -qxF 'Volume=/var/lib/state/agent/general/opencode:/var/lib/opencode:rw,z' \
  "$agent_opencode_quadlet"
check "agent-opencode mounts the estate config read-only" \
  grep -qxF 'Volume=/usr/share/homelab/agent/opencode:/opt/opencode-config:ro' \
  "$agent_opencode_quadlet"
check "agent-opencode mounts the sdlc skills read-only" \
  grep -qxF 'Volume=/srv/git/github.com/smores56/ai-sdlc/skills:/opt/opencode-skills:ro' \
  "$agent_opencode_quadlet"
check "agent-opencode's session dir is created by the config seed" \
  has 'install -d -o 1000 -g 1000 -m 0750 "$home/opencode"' \
  hosts/server/scripts/agent-config-seed.sh
check "agent-config starts before the OpenCode server" \
  has 'Before=agent-local.service agent-general.service agent-opencode.service' \
  hosts/server/units/quadlet/agent-config.container
check "agent-opencode requires the session dataset" \
  grep -qE '^Requires=.*zfs-ready@state\.service' "$agent_opencode_quadlet"
check "agent-opencode requires the repo dataset" \
  grep -qE '^Requires=.*zfs-ready@raw-git\.service' "$agent_opencode_quadlet"
check "agent-opencode requires the book dataset" \
  grep -qE '^Requires=.*zfs-ready@raw-books\.service' "$agent_opencode_quadlet"
check "agent-opencode requires the secret decrypt" \
  grep -qE '^Requires=.*sops-decrypt\.service' "$agent_opencode_quadlet"
check "agent-opencode requires the secret creator" \
  grep -qE '^Requires=.*quadlet-secrets\.service' "$agent_opencode_quadlet"

# The provider keys are the proxy's, not this container's: the model and search
# traffic go through the loopback proxies by container name. The host user
# service's session store and home are never mounted.
check "agent-opencode mounts the server password as a secret" \
  grep -qF 'Secret=agent-ui-general-password,type=mount,target=/run/secrets/opencode-server-password,uid=1000,gid=1000,mode=0400' \
  "$agent_opencode_quadlet"
check "agent-opencode mounts the machine GitHub token" \
  grep -qF 'Secret=agent-machine-github-token,type=mount,target=/run/secrets/agent-machine-github-token,uid=1000,gid=1000,mode=0400' \
  "$agent_opencode_quadlet"
check "agent-opencode does not mount the hosted provider key" \
  lacks_directive 'agent-hosted-key'
check "agent-opencode does not mount the TinyFish key" \
  lacks_directive 'tinyfish-api-key'
check "agent-opencode does not mount a host home" \
  lacks_directive '/home/'
check "agent-opencode does not mount /run/user" \
  lacks_directive '/run/user'
check "agent-opencode mounts no 1Password socket" lacks_directive '1password'
check "agent-opencode mounts no container runtime socket" \
  lacks_directive 'docker.sock'
check "agent-opencode mounts no Podman socket" lacks_directive 'podman.sock'

# --- the config --------------------------------------------------------------

check "the config is estate content" test -s "$agent_opencode_config"
check "the config is valid JSON" json_ok "$agent_opencode_config"
check "the config names the model proxy, not the provider" \
  jq -e '.providers["agent-proxy"].settings.baseURL == "http://agent-proxy:18003/v1"' \
  "$agent_opencode_config"
check "the config carries no real provider key" \
  jq -e '.providers["agent-proxy"].settings.apiKey == "none"' "$agent_opencode_config"
check "the config names the TinyFish proxy" \
  jq -e '.mcp.servers.tinyfish.url == "http://tinyfish-proxy:18009/mcp"' \
  "$agent_opencode_config"
check "the config discovers the sdlc skills mount" \
  jq -e '.skills | index("/opt/opencode-skills")' "$agent_opencode_config"
check "the config carries no browser sidecar yet" \
  lacks 'browse' "$agent_opencode_config"
check "the config carries no 1Password integration" \
  lacks '1password' "$agent_opencode_config"

# --- the delivery and the route ---------------------------------------------

check "the extension ships agent-opencode.container" \
  payload_ships "$sysext_manifest" '/usr/share/containers/systemd/agent-opencode.container'
check "the extension ships the OpenCode config with the unit" \
  payload_ships "$sysext_manifest" '/usr/share/homelab/agent/opencode/opencode.json'
check "svc:opencode points at the container's loopback publish" \
  has '--service=svc:opencode --https=443 http://127.0.0.1:49375' "$agent_opencode_serve"
check "no Serve route points at the host service port" lacks '127.0.0.1:49374' "$agent_opencode_serve"
check "the Serve prune list names svc:opencode" \
  grep -qE '^declared_services=\(.*[[:space:]]svc:opencode[[:space:]]' "$agent_opencode_serve"
check "the host service stays until the retire task" test -s "$host_opencode_service"
check "the host service keeps its own session store" \
  grep -q "serve --service" "$host_opencode_service"
check "the host service does not mount the container store" \
  lacks '/var/lib/state/agent/general/opencode' "$host_opencode_service"
check "the host service does not name the container port" lacks '49375' "$host_opencode_service"
check "the sdlc wrapper prefers the current CLI module" \
  has 'for module in sdlc_commands.py sdlc_issues.py; do' images/nanobot/bin/sdlc
check "the sdlc wrapper names the state checkout" \
  has 'sdlc_state=${SDLC_STATE_DIR:-/srv/git/github.com/smores56/ai-sdlc-state}' \
  images/nanobot/bin/sdlc
