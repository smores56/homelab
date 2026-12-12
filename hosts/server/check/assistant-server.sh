# shellcheck shell=bash
# shellcheck disable=SC2016,SC2034,SC2154  # helpers and globals come from the entrypoint
# The personal assistant's deployment (design #1267). It is one Quadlet on the
# sealed agent-local network, its image, the seeded OpenCode config and the
# service file that carries the password. The host coding server is
# agent-opencode.sh's; this file holds what the container owns.

assistant_quadlet=hosts/server/units/quadlet/agent-local.container
assistant_seed=hosts/server/scripts/agent-config-seed.sh
assistant_seed_quadlet=hosts/server/units/quadlet/agent-config.container
assistant_config=hosts/server/rootfs/usr/share/homelab/agent/opencode.json
assistant_instructions=hosts/server/rootfs/usr/share/homelab/agent/AGENTS.md

check "the assistant runs the assistant image" \
  grep -qxF 'Image=ghcr.io/smores56/homelab/assistant:latest' "$assistant_quadlet"
check "the assistant serves OpenCode from the entrypoint" \
  grep -qxF 'Exec=serve --service --hostname 0.0.0.0' "$assistant_quadlet"
check "the assistant publishes the Serve route's port" \
  grep -qxF 'PublishPort=127.0.0.1:49376:49376' "$assistant_quadlet"
check "the assistant is on the sealed network only" \
  test "$(grep -c '^Network=' "$assistant_quadlet")" -eq 1
check "the assistant runs unprivileged with every capability dropped" \
  grep -qxF 'User=1000:1000' "$assistant_quadlet"
check "the assistant keeps no new privileges and drops every capability" \
  bash -c "grep -qxF 'NoNewPrivileges=true' '$assistant_quadlet' && grep -qxF 'DropCapability=ALL' '$assistant_quadlet'"
check "the assistant config allows the mounted data plane" \
  grep -qF '"/srv/**"' "$assistant_config"
check "the assistant mounts the remaining /srv datasets read-only" \
  bash -c "grep -qxF 'Volume=/srv/books:/srv/books:ro' '$assistant_quadlet' &&
    grep -qxF 'Volume=/srv/github:/srv/github:ro' '$assistant_quadlet' &&
    grep -qxF 'Volume=/srv/wallpapers:/srv/wallpapers:ro' '$assistant_quadlet'"
check "the assistant keeps the dataset writable at the shared uid" \
  grep -qxF 'Volume=/var/lib/state/agent/local:/opt/data:z' "$assistant_quadlet"
check "the assistant's only writes are todos, notes and its own home" \
  test "$(sed -n 's/^Volume=//p' "$assistant_quadlet" |
    grep -E '^/srv/(files|photos|music|books|github|wallpapers)' | grep -vc ':ro$')" -eq 2
check "the assistant no longer publishes the retired WebUI" \
  lacks '18008' "$assistant_quadlet"

check "the config names the local model" \
  grep -qF '"model": "local/local-agent"' "$assistant_config"
check "the config points the local provider at the model container" \
  grep -qF '"baseURL": "http://agent-model:8080/v1"' "$assistant_config"
check "the config gives the local model tools and text limits" \
  grep -qF '"context": 196608' "$assistant_config"
check "the assistant compacts synchronously inside the shared context pool" \
  grep -qF '"background": false' "$assistant_config"
check "the assistant keeps 15% of the window free for the summary" \
  grep -qF '"buffer": "15%"' "$assistant_config"
check "the assistant hard-limits providers, MCP servers and skills" \
  jq -e '
    (.policies | any(.action == "provider.use" and .resource == "*" and .effect == "deny")) and
    (.policies | any(.action == "provider.use" and .resource == "local" and .effect == "allow")) and
    (.policies | any(.action == "mcp.use" and .resource == "*" and .effect == "deny")) and
    (.policies | any(.action == "mcp.use" and .resource == "tinyfish" and .effect == "allow")) and
    (.policies | any(.action == "skill.use" and .resource == "*" and .effect == "deny"))
  ' "$assistant_config"
check "the assistant hard-denies browser, rune, subagent, media fetch and direct web tools" \
  jq -e '
    (.policies | any(.action == "tool.use" and .resource == "browser:*" and .effect == "deny")) and
    (.policies | any(.action == "tool.use" and .resource == "rune:*" and .effect == "deny")) and
    (.policies | any(.action == "tool.use" and .resource == "subagent:*" and .effect == "deny")) and
    (.policies | any(.action == "tool.use" and .resource == "tinyfish_fetch_content" and .effect == "deny")) and
    (.policies | any(.action == "tool.use" and .resource == "webfetch:*" and .effect == "deny")) and
    (.policies | any(.action == "tool.use" and .resource == "websearch:*" and .effect == "deny"))
  ' "$assistant_config"
check "the assistant disables the built-in coding agents" \
  jq -e '[.agents.build.disabled, .agents.plan.disabled, .agents.general.disabled, .agents.explore.disabled] | all(. == true)' "$assistant_config"
check "the config mounts only the TinyFish sidecar as a remote server" \
  test "$(grep -c '"type": "remote"' "$assistant_config")" -eq 1
check "the config names no media sidecar" \
  lacks 'agent-media' "$assistant_config"
check "the config never carries a provider key" \
  lacks 'apiKey' "$assistant_config"
check "the assistant instructions name the workspace and the read-only plane" \
  grep -qF '/opt/data/workspace' "$assistant_instructions"

check "the seed reads the assistant password on a file descriptor" \
  grep -qF 'agent-ui-assistant-password.yaml' "$assistant_seed"
check "the seed renders the server port and SHELL into service.json" \
  grep -qF 'port = 49376' "$assistant_seed"
check "the seed gives the server's shell tools a shell" \
  grep -qF '"SHELL": "/bin/bash"' "$assistant_seed"
check "the seed keeps the service file owner-only" \
  grep -qF 'chmod 0600 "$service"' "$assistant_seed"
check "the seed installs the templates read-only" \
  grep -qF 'install -m 0444 -o root -g root "$template_dir/opencode.json"' "$assistant_seed"
check "the seed creates the workspace and the OpenCode state" \
  grep -qF '"$home/workspace"' "$assistant_seed"
check "the seed unit orders the assistant server behind it" \
  grep -qxF 'Before=agent-local.service' "$assistant_seed_quadlet"
check "the seed unit still mounts the state, secrets and template trees" \
  grep -qxF 'Volume=/run/homelab/secrets:/run/homelab/secrets:ro' "$assistant_seed_quadlet"

check "the updater verifies the release digest before it swaps" \
  grep -qF 'sha256sum -c -' hosts/server/scripts/assistant-opencode-update.sh
check "the updater keeps the previous tree as last-good" \
  grep -qF 'last_good' hosts/server/scripts/assistant-opencode-update.sh
check "the updater never executes the dataset tree as root" \
  lacks '"$current/opencode"' hosts/server/scripts/assistant-opencode-update.sh
check "the updater proves the candidate inside the container" \
  grep -qF 'podman exec agent-local' hosts/server/scripts/assistant-opencode-update.sh
check "the updater's lock and scratch live outside the dataset" \
  grep -qF 'work=/var/lib/homelab/assistant-update' hosts/server/scripts/assistant-opencode-update.sh
check "the updater rides the extension with its timer" \
  grep -qF 'hosts/server/units/systemd/assistant-opencode-update.timer' hosts/server/sysext/payload.tsv
check "the updater timer is enabled from tmpfiles" \
  grep -qF 'timers.target.wants/assistant-opencode-update.timer' hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
