# shellcheck shell=bash
# shellcheck disable=SC2016,SC2034,SC2154  # helpers and globals come from the entrypoint
# The personal assistant's deployment (design #1267). It is one Quadlet on the
# sealed agent-local network, its image, the seeded OpenCode config and the
# service file that carries the password. The host coding server is
# agent-opencode.sh's; this file holds what the container owns.

assistant_quadlet=apps/materia/components/agent/agent-local.container
assistant_seed=hosts/server/scripts/agent-config-seed.sh
assistant_seed_quadlet=apps/materia/components/agent/agent-config.container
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
  grep -qxF 'User=967:967' "$assistant_quadlet"
check "the assistant keeps no new privileges and drops every capability" \
  bash -c "grep -qxF 'NoNewPrivileges=true' '$assistant_quadlet' && grep -qxF 'DropCapability=ALL' '$assistant_quadlet'"
check "the assistant config allows the mounted data plane" \
  grep -qF '"/srv/**"' "$assistant_config"
check "the assistant mounts the book library read-only" \
  grep -qxF 'Volume=/srv/books:/srv/books:ro' "$assistant_quadlet"
check "the assistant keeps the dataset writable at the assistant uid" \
  grep -qxF 'Volume=/var/lib/state/agent/local:/opt/data:z' "$assistant_quadlet"
check "the assistant's only writes are todos, notes and its own home" \
  test "$(sed -n 's/^Volume=//p' "$assistant_quadlet" |
    grep -E '^/srv/(files|photos|music|books)' | grep -vc ':ro$')" -eq 2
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

check "the seed reads the assistant password from the mounted Podman secret" \
  grep -qF 'password=$secrets_dir/agent-ui-assistant-password' "$assistant_seed"
check "the seed reads the assistant password on a file descriptor" \
  grep -qF 'render_service "$service" "$password"' "$assistant_seed"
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
check "the seed unit mounts the state and template trees" \
  grep -qxF 'Volume=/var/lib/state/agent/local:/var/lib/state/agent/local:rw' "$assistant_seed_quadlet" &&
  grep -qxF 'Volume=/usr/share/homelab/agent:/usr/share/homelab/agent:ro' "$assistant_seed_quadlet"
check "the seed unit mounts the password as a Materia Podman secret" \
  grep -qxF 'Secret=materia-agent-ui-assistant-password,type=mount,target=/run/secrets/agent-ui-assistant-password,uid=0,gid=0,mode=0400' "$assistant_seed_quadlet"
check "the seed unit provides the /run/secrets tmpfs" \
  grep -qxF 'Tmpfs=/run/secrets:rw,nosuid,nodev,mode=0755' "$assistant_seed_quadlet"
check "the seed unit no longer mounts the boot decrypt directory" \
  lacks '/run/homelab/secrets' "$assistant_seed_quadlet"

updater_script=apps/materia/components/agent/assistant-opencode-update.sh
check "the updater verifies the release digest before it swaps" \
  grep -qF 'sha256sum -c -' "$updater_script"
check "the updater keeps the previous tree as last-good" \
  grep -qF 'last_good' "$updater_script"
check "the updater never executes the dataset tree as root" \
  lacks '"$current/opencode"' "$updater_script"
check "the updater proves the candidate inside the container" \
  grep -qF 'podman exec agent-local' "$updater_script"
check "the updater's lock and scratch live outside the dataset" \
  grep -qF 'work=/var/lib/homelab/assistant-update' "$updater_script"
check "the updater rides the agent component with its timer" \
  grep -qF 'Service = "assistant-opencode-update.timer"' apps/materia/components/agent/MANIFEST.toml &&
  grep -qF 'Service = "assistant-opencode-update.service"' apps/materia/components/agent/MANIFEST.toml
check "the updater timer is enabled by its component unit declaration" \
  awk '/Service = "assistant-opencode-update.timer"/{f=1} f && /Type = "unit"/{ok=1} END{exit !ok}' apps/materia/components/agent/MANIFEST.toml
check "the updater service runs the installed component script" \
  grep -qxF 'ExecStart=/var/lib/materia/scripts/assistant-opencode-update.sh' apps/materia/components/agent/assistant-opencode-update.service
