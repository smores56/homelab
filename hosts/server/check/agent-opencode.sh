# shellcheck shell=bash
# shellcheck disable=SC2016,SC2034,SC2154  # helpers and globals come from the entrypoint
# The code agent's slice of the sandbox (SDLC: agent sandbox, agent-opencode-live,
# agent-opencode-updates and agent-opencode-retire-host).
#
# What this proves is the phone app behind the container boundary: the image is
# the signed runtime plus a checksum-pinned bootstrap, the running tree lives in
# the mounted /opt/opencode volume, the startup updater checks the official
# release and keeps the previous tree as last-good, the Quadlet joins the general
# bridge with only the two live data trees and the state datasets writable, the
# config and skills are read-only, the server password is a Podman secret, and
# the only Serve route for `svc:opencode` is the container's loopback publish on
# 49375. The host user service, its 49374 port and its
# `~/.local/share/opencode` store are retired: no file, payload row or wants
# link installs them, and the runbook §7.4 carries the live-host cleanup.

agent_opencode_quadlet=hosts/server/units/quadlet/agent-opencode.container
agent_opencode_containerfile=images/agent-opencode/Containerfile
agent_opencode_entrypoint=images/agent-opencode/entrypoint.sh
agent_opencode_update=images/agent-opencode/update.sh
agent_opencode_wrapper=images/agent-opencode/opencode.sh
agent_opencode_seed=hosts/server/scripts/agent-config-seed.sh
agent_opencode_config=hosts/server/sysext/opencode/opencode.json
agent_opencode_serve=hosts/server/scripts/tailscale-serve.sh
# The retired host user units, kept as paths so their absence is the assertion.
host_opencode_service=hosts/server/rootfs/usr/lib/systemd/user/opencode.service
host_opencode_update=hosts/server/rootfs/usr/lib/systemd/user/opencode-update.service
host_opencode_timer=hosts/server/rootfs/usr/lib/systemd/user/opencode-update.timer
does_not_ship() { ! payload_ships "$sysext_manifest" "$1"; }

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
# ordered_before <needle> <needle> <file>: the first line comes first. The
# updater's safety is its order -- verify, then rename -- so the check reads the
# source positions instead of trusting a nearby comment.
ordered_before() {
  first=$(grep -nF -- "$1" "$3" | head -n 1 | cut -d: -f1)
  second=$(grep -nF -- "$2" "$3" | head -n 1 | cut -d: -f1)
  [ -n "$first" ] && [ -n "$second" ] && [ "$first" -lt "$second" ]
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
  has 'test "$(HOME=/tmp /usr/lib/opencode/bootstrap/bin/opencode --version)" =' \
  "$agent_opencode_containerfile"
check "the image installs the bootstrap outside the writable volume" \
  has 'install -D -m 0755 /tmp/opencode /usr/lib/opencode/bootstrap/bin/opencode' \
  "$agent_opencode_containerfile"
check "the image does not install the running tree on its read-only root" \
  lacks 'install -m 0755 /tmp/opencode /usr/local/bin/opencode' "$agent_opencode_containerfile"
check "the image ships the volume entrypoint" \
  has 'images/agent-opencode/entrypoint.sh /usr/local/bin/agent-opencode' "$agent_opencode_containerfile"
check "the image ships the volume updater" \
  has 'images/agent-opencode/update.sh /usr/local/bin/agent-opencode-update' "$agent_opencode_containerfile"
check "the image ships the opencode exec wrapper" \
  has 'images/agent-opencode/opencode.sh /usr/local/bin/opencode' "$agent_opencode_containerfile"
check "the image installs the updater and wrapper executable" \
  has '/usr/local/bin/agent-opencode-update /usr/local/bin/opencode' "$agent_opencode_containerfile"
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

# --- the volume updater ------------------------------------------------------
#
# The image is a bootstrap and an updater; the running tree is the volume. The
# update source is the official anomalyco/opencode release API and its GitHub
# release asset, and the gate below the version check is the rename order:
# every failure must happen before current becomes last-good.

check "the updater reads the official anomalyco release API" \
  has 'release_api=${OPENCODE_RELEASE_API:-https://api.github.com/repos/anomalyco/opencode/releases/latest}' \
  "$agent_opencode_update"
check "the updater downloads from the official release host" \
  has 'release_base=${OPENCODE_RELEASE_BASE:-https://github.com/anomalyco/opencode/releases/download}' \
  "$agent_opencode_update"
check "the updater names the linux-x64 release asset" \
  has 'asset_name=${OPENCODE_RELEASE_ASSET:-opencode-linux-x64.tar.gz}' \
  "$agent_opencode_update"
check "the updater stages downloads in the volume" \
  has 'scratch=$volume/scratch' "$agent_opencode_update"
check "the updater verifies the release checksum when GitHub publishes one" \
  has 'printf '\''%s  %s\n'\'' "$digest" "$asset" | sha256sum -c -' \
  "$agent_opencode_update"
check "the updater requires --version to name the release tag" \
  has 'actual=$(tree_version "$tree")' "$agent_opencode_update"
check "the updater verifies the new tree before the swap" \
  ordered_before 'actual=$(tree_version "$tree")' \
  'mv "$volume/current" "$volume/last-good"' "$agent_opencode_update"
check "the updater keeps the previous tree as last-good" \
  has 'mv "$volume/current" "$volume/last-good"' "$agent_opencode_update"
check "the updater carries the plugin cache into the new tree" \
  has 'cp -R "$volume/current/cache" "$tree/cache"' "$agent_opencode_update"
check "the updater falls back to last-good before the bootstrap" \
  has 'if tree_ok "$volume/last-good"; then' "$agent_opencode_update"
check "the updater writes no session state" lacks '/var/lib/opencode' "$agent_opencode_update"

# --- the entrypoint ----------------------------------------------------------

check "the entrypoint bounds the startup update" \
  has 'timeout --kill-after=5 "$update_timeout" "$update_bin"' "$agent_opencode_entrypoint"
check "the entrypoint treats a failed update as non-fatal" \
  has 'startup update failed or timed out; starting the last runnable tree' \
  "$agent_opencode_entrypoint"
check "the entrypoint falls back across current, last-good and bootstrap" \
  has 'for candidate in "$volume/running" "$volume/current" "$volume/last-good" "$bootstrap"' \
  "$agent_opencode_entrypoint"
check "the entrypoint execs the selected tree" \
  has 'exec "$tree/bin/opencode" "$@"' "$agent_opencode_entrypoint"
check "the entrypoint keeps plugin packages inside the selected tree" \
  has 'export XDG_CACHE_HOME="$tree/cache"' "$agent_opencode_entrypoint"
check "the entrypoint exports the selected tree on PATH" \
  has 'export PATH="$tree/bin:$PATH"' "$agent_opencode_entrypoint"
check "the opencode wrapper execs the selected tree" \
  has 'exec "$tree/bin/opencode" "$@"' "$agent_opencode_wrapper"
check "the opencode wrapper tries the selected tree first" \
  has 'for candidate in "$volume/running" "$volume/current" "$volume/last-good" "$bootstrap"' \
  "$agent_opencode_wrapper"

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
check "agent-opencode mounts the running tree volume" \
  grep -qxF 'Volume=/var/lib/state/agent/general/opencode/opt/opencode:/opt/opencode:rw,z' \
  "$agent_opencode_quadlet"
check "agent-opencode names the running tree volume" \
  grep -qxF 'Environment=OPENCODE_VOLUME=/opt/opencode' "$agent_opencode_quadlet"
check "agent-opencode leaves plugin cache selection to the entrypoint" \
  lacks_directive 'XDG_CACHE_HOME='
check "agent-opencode disables OpenCode's own autoupdate" \
  grep -qxF 'Environment=OPENCODE_DISABLE_AUTOUPDATE=true' "$agent_opencode_quadlet"
check "agent-opencode mounts the estate config read-only" \
  grep -qxF 'Volume=/usr/share/homelab/agent/opencode:/opt/opencode-config:ro' \
  "$agent_opencode_quadlet"
check "agent-opencode mounts the sdlc skills read-only" \
  grep -qxF 'Volume=/srv/git/github.com/smores56/ai-sdlc/skills:/opt/opencode-skills:ro' \
  "$agent_opencode_quadlet"
check "agent-opencode's session dir is created by the config seed" \
  has 'install -d -o 1000 -g 1000 -m 0750 "$home/opencode"' "$agent_opencode_seed"
check "agent-opencode's running tree dir is created by the config seed" \
  has 'install -d -o 1000 -g 1000 -m 0750 "$home/opencode/opt/opencode"' "$agent_opencode_seed"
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
check "agent-opencode mounts no 1Password app socket" \
  lacks_directive '1Password'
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
check "the config names no local browser MCP server" \
  lacks 'browse' "$agent_opencode_config"
check "the config carries no 1Password integration" \
  lacks '1password' "$agent_opencode_config"

# --- the delivery and the route ---------------------------------------------

check "the extension ships agent-opencode.container" \
  payload_ships "$sysext_manifest" '/usr/share/containers/systemd/agent-opencode.container'
check "the extension ships the OpenCode config with the unit" \
  payload_ships "$sysext_manifest" '/usr/share/homelab/agent/opencode/opencode.json'
check "svc:opencode points once at the container's loopback publish" \
  test "$(grep -cF -- '--service=svc:opencode --https=443 http://127.0.0.1:49375' "$agent_opencode_serve")" -eq 1
check "no Serve route points at the host service port" lacks '127.0.0.1:49374' "$agent_opencode_serve"
check "the Serve prune list names svc:opencode" \
  grep -qE '^declared_services=\(.*[[:space:]]svc:opencode[[:space:]]' "$agent_opencode_serve"
check "the retired host OpenCode service file is absent" \
  no_file_exists "$host_opencode_service"
check "the retired host OpenCode updater file is absent" \
  no_file_exists "$host_opencode_update"
check "the retired host OpenCode timer file is absent" \
  no_file_exists "$host_opencode_timer"
check "the extension ships no retired host OpenCode service" \
  does_not_ship '/usr/lib/systemd/user/opencode.service'
check "the extension ships no retired host OpenCode updater" \
  does_not_ship '/usr/lib/systemd/user/opencode-update.service'
check "the extension ships no retired host OpenCode timer" \
  does_not_ship '/usr/lib/systemd/user/opencode-update.timer'
check "the image writes no retired host OpenCode wants link" \
  lacks '/etc/systemd/user/default.target.wants/opencode.service' "$sysext_tmpfiles"
check "the image writes no retired host OpenCode timer link" \
  lacks '/etc/systemd/user/timers.target.wants/opencode-update.timer' "$sysext_tmpfiles"
check "agent-opencode keeps the retired host session store out" \
  lacks_directive '.local/share/opencode'
check "the sdlc wrapper prefers the current CLI module" \
  has 'for module in sdlc_commands.py sdlc_issues.py; do' images/nanobot/bin/sdlc
check "the sdlc wrapper names the state checkout" \
  has 'sdlc_state=${SDLC_STATE_DIR:-/srv/git/github.com/smores56/ai-sdlc-state}' \
  images/nanobot/bin/sdlc
