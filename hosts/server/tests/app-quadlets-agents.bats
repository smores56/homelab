#!/usr/bin/env bats
# bats file_tags=core
# The personal assistant deployment: a sealed local model, its media sidecar,
# the search-key proxy and the config the seed writes.
#
# The general deployment was retired with its hosted-model proxy and egress
# sandbox; this suite holds the remaining surface and refuses the retired files
# coming back.
#
#   bats hosts/server/tests/app-quadlets-agents.bats
load ../../../tests/helpers
load ./app-quadlets-lib

load ./app-quadlets-paths-lib
load ./app-quadlets-agents-lib
setup_file() { aq_setup_file; }
setup() { aq_setup; }

readonly agent_local=apps/materia/components/agent/agent-local.container
readonly agent_model=apps/materia/components/agent/agent-model.container
readonly agent_egress=apps/materia/components/agent/agent-egress.network
readonly tinyfish_proxy=apps/materia/components/agent/tinyfish-proxy.container
readonly agent_media=apps/materia/components/agent/agent-media.container
readonly assistant_config=hosts/server/rootfs/usr/share/homelab/agent/opencode.json
readonly assistant_instructions=hosts/server/rootfs/usr/share/homelab/agent/AGENTS.md

# --- the sealed personal network -------------------------------------------

@test "the personal network has no default route" {
  grep -qxF 'Options=no_default_route=true' apps/materia/components/agent/agent-local.network
  ! grep -qxF 'Internal=true' apps/materia/components/agent/agent-local.network
}

@test "the personal network is recreated from this file at every boot" {
  grep -qxF 'NetworkDeleteOnStop=true' apps/materia/components/agent/agent-local.network
}

# --- the assistant server ---------------------------------------------------

@test "the assistant migration script is executable" {
  test -x hosts/server/scripts/migrate-agent-home-isolation.sh
}

@test "the assistant runs as its own principal" {
  grep -qxF 'User=967:967' "$agent_local"
  grep -qF 'u assistant 967:967' hosts/server/rootfs/etc/sysusers.d/assistant.conf
  grep -qF 'd /var/home/assistant 0750 assistant smores -' \
    hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
}

@test "the assistant is on the sealed network only" {
  assert_equal "$(grep -c '^Network=' "$agent_local")" 1
  grep -qxF 'Network=agent-local.network' "$agent_local"
}

@test "the assistant mounts a read-only root with writable todos and notes" {
  grep -qxF 'Volume=/srv/files:/srv/files:ro' "$agent_local"
  grep -qxF 'Volume=/srv/files/todos:/srv/files/todos:rw' "$agent_local"
  grep -qxF 'Volume=/srv/files/notes:/srv/files/notes:rw' "$agent_local"
  grep -qxF 'Volume=/srv/files/vault:/srv/files/vault:ro' "$agent_local"
  grep -F 'zfs-ready@raw-files.service' "$agent_local"
}

@test "the assistant mounts the libraries and the feeds read-only" {
  grep -qxF 'Volume=/var/lib/state/agent/local:/opt/data:z' "$agent_local"
  grep -qxF 'Volume=/srv/photos:/srv/photos:ro' "$agent_local"
  grep -qxF 'Volume=/srv/music:/srv/music:ro' "$agent_local"
  grep -qxF 'Volume=/var/lib/state/agent/feeds:/opt/data/feeds:ro' "$agent_local"
  grep -F 'zfs-ready@raw-photos.service' "$agent_local"
  grep -F 'zfs-ready@raw-music.service' "$agent_local"
  grep -F 'zfs-ready@state.service' "$agent_local"
}

@test "the assistant mounts the book library read-only" {
  grep -qxF 'Volume=/srv/books:/srv/books:ro' "$agent_local"
  grep -F 'zfs-ready@raw-books.service' "$agent_local"
}

@test "every personal-plane mount but todos and notes is read-only" {
  local line
  while IFS= read -r line; do
    case $line in
      /srv/files/todos:* | /srv/files/notes:*) continue ;;
    esac
    [[ $line == *:ro ]] || {
      printf '%s mounts %s writable\n' "$agent_local" "$line" >&2
      return 1
    }
  done < <(sed -n 's/^Volume=//p' "$agent_local" |
    grep -E '^/srv/(files|photos|music|books)|^/var/lib/state/agent/feeds')
}

@test "the assistant serves OpenCode on the Serve route's port" {
  grep -qxF 'Image=ghcr.io/smores56/homelab/assistant:latest' "$agent_local"
  grep -qxF 'Exec=serve --service --hostname 0.0.0.0' "$agent_local"
  grep -qxF 'PublishPort=127.0.0.1:49376:49376' "$agent_local"
  ! grep -q '18008' "$agent_local"
}

# --- the local model --------------------------------------------------------

@test "the model server is on the sealed network only" {
  assert_equal "$(grep -c '^Network=' "$agent_model")" 1
  grep -qxF 'Network=agent-local.network' "$agent_model"
}

@test "the model server has a read-only root filesystem" {
  grep -qxF 'ReadOnly=true' "$agent_model"
}

@test "the model server addresses the GPU through the CDI device and its label" {
  grep -qxF 'AddDevice=nvidia.com/gpu=all' "$agent_model"
  grep -qxF 'SecurityLabelType=nvidia_container_t' "$agent_model"
}

@test "the CDI spec and its SELinux map are ordered before the model server" {
  grep -qE '^Requires=.*nvidia-cdi\.service' "$agent_model"
  grep -qE '^After=.*nvidia-cdi\.service' "$agent_model"
  grep -qE '^After=.*selinux-nvidia-map\.service' "$agent_model"
}

@test "the model server runs flash attention with a quantized cache" {
  grep -q -- '-fa on -ctk q8_0 -ctv q8_0' "$agent_model"
  grep -q -- '--alias local-agent' "$agent_model"
}

@test "the model server loads Qwen4 with the Engram off the GPU" {
  grep -qF -- '-c 196608 --parallel 3 --kv-unified' "$agent_model"
  grep -qF -- '--load-mode mmap --lazy-mode on -ot per_layer_token_embd=CPU' "$agent_model"
  grep -qF -- '/models/Qwen4-35B-A3B-abliterated-UD-IQ4_XS-00001-of-00002.gguf' "$agent_model"
}

# --- the search-key proxy and its egress bridge ----------------------------

@test "the tinyfish proxy joins the personal and egress bridges" {
  grep -qxF 'Network=agent-egress.network' "$tinyfish_proxy"
  grep -qxF 'Network=agent-local.network' "$tinyfish_proxy"
  grep -qxF 'Description=Smortress agent egress network' "$agent_egress"
}

@test "the tinyfish proxy runs unprivileged with a read-only root" {
  grep -q '^User=1000:1000$' "$tinyfish_proxy"
  grep -q '^ReadOnly=true$' "$tinyfish_proxy"
  grep -q '^DropCapability=ALL$' "$tinyfish_proxy"
}

@test "the tinyfish proxy mounts the search key and publishes loopback only" {
  grep -q '^Secret=materia-tinyfish-api-key,type=mount,target=/run/secrets/tinyfish-api-key,uid=1000,gid=1000,mode=0400$' "$tinyfish_proxy"
  grep -qxF 'PublishPort=127.0.0.1:18009:18009' "$tinyfish_proxy"
}

@test "only the tinyfish proxy names the search key" {
  local key_mentioning
  key_mentioning=$(grep -l 'tinyfish-api-key' hosts/server/units/quadlet/*.container apps/materia/components/*/*.container "${agent_templates[@]}" 2>/dev/null |
    sort | paste -sd' ')
  assert_equal "$key_mentioning" "$tinyfish_proxy"
}

@test "the tinyfish image ships the proxy as its entrypoint" {
  grep -qF 'apps/tinyfish_proxy/proxy.py /app/apps/tinyfish_proxy/proxy.py' \
    apps/tinyfish_proxy/image/Containerfile
  grep -qxF 'ENTRYPOINT ["python3", "/app/apps/tinyfish_proxy/proxy.py"]' \
    apps/tinyfish_proxy/image/Containerfile
}

# --- the media sidecar ------------------------------------------------------

@test "the agent-media sidecar is off the assistant network" {
  run grep -qxF 'Network=agent-local.network' "$agent_media"
  assert_failure
  grep -qxF 'Network=immich.network' "$agent_media"
  grep -qxF 'Network=agent-collect.network' "$agent_media"
  ! grep -qxF 'Network=agent-egress.network' "$agent_media"
}

@test "the agent-media sidecar runs unprivileged with a read-only root" {
  grep -q '^User=1000:1000$' "$agent_media"
  grep -q '^ReadOnly=true$' "$agent_media"
  grep -q '^NoNewPrivileges=true$' "$agent_media"
  grep -q '^DropCapability=ALL$' "$agent_media"
}

@test "the agent-media sidecar publishes no port" {
  ! grep -q '^PublishPort=' "$agent_media"
}

@test "the agent-media sidecar mounts the two credentials read-only" {
  local secret
  for secret in agent-immich-api-key agent-thundermail-app-password; do
    grep -qxF "Secret=materia-$secret,type=mount,target=/run/secrets/$secret,uid=1000,gid=1000,mode=0400" \
      "$agent_media"
  done
  ! grep -q '^Secret=' "$agent_local"
}

# --- the config and its seed -----------------------------------------------

@test "the image ships only the assistant config template" {
  test -s "$assistant_config"
  test -s "$assistant_instructions"
  test ! -e hosts/server/rootfs/usr/share/homelab/agent/general-config.json
  jq -e '[.providers[]?.settings.apiKey // "none"] | all(. == "none")' "$assistant_config"
}

@test "the assistant config points at the local model and the TinyFish sidecar" {
  assert_equal "$(jq -r .model "$assistant_config")" local/local-agent
  assert_equal "$(jq -r '.providers.local.settings.baseURL' "$assistant_config")" http://agent-model:8080/v1
  assert_equal "$(jq -r '.providers.local.models["local-agent"].limit.context' "$assistant_config")" 196608
  assert_equal "$(jq -r '.compaction.background' "$assistant_config")" false
  assert_equal "$(jq -r '.compaction.buffer' "$assistant_config")" 15%
  assert_equal "$(jq -r '.agents.title.model' "$assistant_config")" local/local-agent
  assert_equal "$(jq -r '.agents.summary.model' "$assistant_config")" local/local-agent
  assert_equal "$(jq -r '.agents.compaction.model' "$assistant_config")" local/local-agent
  assert_equal "$(jq -r '.mcp.servers.tinyfish.url' "$assistant_config")" http://tinyfish-proxy:18009/mcp
  assert_equal "$(jq -r '.mcp.servers | length' "$assistant_config")" 1
}

@test "the assistant hard-limits providers, MCP, skills and tools" {
  jq -e '
    (.policies | any(.action == "provider.use" and .resource == "*" and .effect == "deny")) and
    (.policies | any(.action == "provider.use" and .resource == "local" and .effect == "allow")) and
    (.policies | any(.action == "mcp.use" and .resource == "*" and .effect == "deny")) and
    (.policies | any(.action == "mcp.use" and .resource == "tinyfish" and .effect == "allow")) and
    (.policies | any(.action == "skill.use" and .resource == "*" and .effect == "deny")) and
    (.policies | any(.action == "tool.use" and .resource == "browser:*" and .effect == "deny")) and
    (.policies | any(.action == "tool.use" and .resource == "rune:*" and .effect == "deny")) and
    (.policies | any(.action == "tool.use" and .resource == "subagent:*" and .effect == "deny")) and
    (.policies | any(.action == "tool.use" and .resource == "tinyfish_fetch_content" and .effect == "deny")) and
    (.policies | any(.action == "tool.use" and .resource == "webfetch:*" and .effect == "deny")) and
    (.policies | any(.action == "tool.use" and .resource == "websearch:*" and .effect == "deny"))
  ' "$assistant_config"
}

@test "the assistant disables the built-in coding agents" {
  jq -e '[.agents.build.disabled, .agents.plan.disabled, .agents.general.disabled, .agents.explore.disabled] | all(. == true)' "$assistant_config"
}

@test "the MCP sidecar is a direct remote tool, not OAuth or Code Mode" {
  jq -e --arg name tinyfish '
    .mcp.servers[$name] |
    .type == "remote" and .oauth == false and .codemode == false
  ' "$assistant_config"
  refute jq -e '.mcp.servers["agent-media"]' "$assistant_config"
}

@test "the seed writes one deployment and refreshes only its service file" {
  grep -qF 'state=local' "$seed_script"
  grep -qF 'render_service "$service" "$password"' "$seed_script"
  grep -qF 'agent-ui-assistant-password' "$seed_script"
  grep -qF 'password=$secrets_dir/agent-ui-assistant-password' "$seed_script"
  ! grep -q 'general' "$seed_script"
}

@test "the seed quadlet orders the state before the gateway and mounts no repo" {
  grep -qxF 'Before=agent-local.service' "$seed_quadlet"
  grep -qxF 'Volume=/var/lib/state/agent/local:/var/lib/state/agent/local:rw' "$seed_quadlet"
  refute grep -q 'Volume=/srv/git' "$seed_quadlet"
  refute grep -q 'zfs-ready@raw-git' "$seed_quadlet"
}

@test "the seed quadlet keeps only the capabilities its chowns need" {
  grep -qxF 'AddCapability=CHOWN' "$seed_quadlet"
  grep -qxF 'AddCapability=DAC_OVERRIDE' "$seed_quadlet"
  grep -qxF 'AddCapability=FOWNER' "$seed_quadlet"
  assert_equal "$(grep -c '^AddCapability=' "$seed_quadlet")" 3
}

@test "the seed installs the templates read-only and keeps the service password owner-only" {
  grep -qF 'install -m 0444 -o root -g root "$template_dir/opencode.json" "$config_dir/opencode.json"' "$seed_script"
  grep -qF 'install -m 0444 -o root -g root "$template_dir/AGENTS.md" "$config_dir/AGENTS.md"' "$seed_script"
  grep -qF 'chmod 0600 "$service"' "$seed_script"
}

@test "the seed creates the workspace, the OpenCode state and the collector index" {
  grep -qF '"$home/.local/state/opencode"' "$seed_script"
  grep -qF '"$home/workspace"' "$seed_script"
  grep -qF '"$home/opencode/bin"' "$seed_script"
  grep -qF 'install -d -o 967 -g 967 -m 0750 "$config_dir"' "$seed_script"
  grep -qF 'chown 967:967 "$service"' "$seed_script"
  grep -qF 'chown -R 967:967 "$dir"' "$seed_script"
  grep -qF 'install -d -o 1000 -g 1000 -m 0755 "$home/index" "$home/index/hledger"' "$seed_script"
  grep -qF 'install -d -o 1000 -g 1000 -m 0700 "$home/quarantine/firefox-sync"' "$seed_script"
}

# --- the retired deployment -------------------------------------------------

@test "the retired general deployment leaves no unit, network, config or proxy" {
  for path in \
    hosts/server/units/quadlet/agent-general.container \
    hosts/server/units/quadlet/agent-general.network \
    hosts/server/units/quadlet/agent-proxy.container \
    apps/agent_proxy \
    hosts/server/rootfs/usr/share/homelab/agent/general-config.json \
    hosts/server/scripts/agent-general-egress.sh \
    hosts/server/check/agent-op.sh; do
    test ! -e "$path"
  done
}

@test "the retired general secrets have no manifest output" {
  for name in agent-hosted-key.yaml agent-machine-github-token.yaml \
    agent-1password-service-account.yaml agent-ui-general-password.yaml; do
    refute grep -qF "$name" hosts/server/rootfs/usr/share/homelab/secrets.manifest
  done
}
