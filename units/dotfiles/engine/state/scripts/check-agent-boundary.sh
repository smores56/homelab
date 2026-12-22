#!/bin/sh
# check-agent-boundary: prove the user-split boundary on one host.
#
# shellcheck disable=SC2016  # the bash -c snippets expand their own $0/$1/$users
set -eu

if [ "$(id -u)" -ne 0 ]; then
  printf 'check-agent-boundary: run as root\n' >&2
  exit 1
fi

failures=0
check() {
  name=$1
  shift
  if "$@" >/dev/null 2>&1; then
    printf 'ok   %s\n' "$name"
  else
    printf 'FAIL %s\n' "$name"
    failures=$((failures + 1))
  fi
}
check_not() { ! "$@"; }

owner=smores
owner_home=$(getent passwd "$owner" | cut -d: -f6)
agent_home=$(getent passwd agent | cut -d: -f6)
agent_group=$(id -gn agent)
config=$owner_home/.config/opencode
host=$(uname -n)
case $host in
  smortress) agent_tools_url=http://10.89.79.2:18014/mcp ;;
  smorespro) agent_tools_url=https://agent-tools.stonecat-jazz.ts.net/mcp ;;
  *) agent_tools_url='' ;;
esac
tooling=$(command -v homelab-tooling 2>/dev/null || true)
if [ -n "$tooling" ] && [ -x "$tooling" ]; then
  tooling_cmd() { "$tooling" "$@"; }
else
  script_dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
  source_repo=$(CDPATH='' cd -- "$script_dir/../../../../.." && pwd -P)
  tooling_python=${HOMELAB_TOOLING_PYTHON:-/usr/libexec/homelab/venv/bin/python}
  if [ ! -x "$tooling_python" ]; then
    tooling_python=$(command -v python3 2>/dev/null || true)
  fi
  if [ -z "$tooling_python" ] ||
    [ ! -f "$source_repo/units/tooling/src/homelab/tooling/cli.py" ]; then
    printf 'check-agent-boundary: homelab-tooling not found or not executable: %s\n' "$tooling" >&2
    exit 1
  fi
  tooling_cmd() {
    PYTHONPATH="$source_repo/units/boot-helper/src:$source_repo/units/tooling/src" \
      "$tooling_python" -m homelab.tooling.cli "$@"
  }
fi
expected_owner_home=$(tooling_cmd home-layout path "$owner" || true)
expected_agent_home=$(tooling_cmd home-layout path agent || true)

server_users() {
  pids=$(pgrep -u agent -f 'opencode(-cli)? serve( |$)' || true)
  [ -n "$pids" ] || return 0
  # shellcheck disable=SC2086  # one PID per word is the argument list
  ps -o user= -p $pids | sort -u
}

server_pid() {
  pgrep -u agent -f 'opencode(-cli)? serve( |$)' | head -n 1
}

# --- the private account and the one shared tree -----------------------------

check "the owner's home matches the shared layout" \
  test "$owner_home" = "$expected_owner_home"
check "the agent's home matches the shared layout" \
  test "$agent_home" = "$expected_agent_home"
check "agent exists in its own group" test "$agent_group" = agent
check "agent is not in the owner's group" \
  bash -c '! id -nG agent | tr " " "\n" | grep -qx smores'
check "agent is not in wheel" bash -c "! id -nG agent | tr ' ' '\n' | grep -qx wheel"
check "agent has no supplementary groups" \
  bash -c 'test -z "$(id -nG agent | tr " " "\n" | grep -vx agent)"'
check "agent cannot sudo" \
  bash -c '! runuser -u agent -- sudo -n -l >/dev/null 2>&1'
# A stale user manager keeps the group it started with even after usermod.
manager_pid=$(pgrep -u agent -x systemd | head -n 1 || true)
if [ -n "$manager_pid" ]; then
  check "the agent user manager runs in the agent group" \
    test "$(stat -c %G "/proc/$manager_pid")" = "$agent_group"
fi

check "the owner's home grants the agent traverse only" \
  bash -c 'getfacl -p "$0" 2>/dev/null | grep -qx "user:agent:--x"' "$owner_home"
check "the agent traverses the owner's home without listing it" \
  bash -c 'runuser -u agent -- test -x "$0" && runuser -u agent -- test ! -r "$0"' \
  "$owner_home"
check "the agent reads and writes ~/Documents" \
  bash -c 'runuser -u agent -- test -r "$0" &&
             runuser -u agent -- sh -c "f=\"\$0/.write.\$\$\"; : >\"\$f\" && rm -f \"\$f\"" "$0"' \
  "$owner_home/Documents"
check "the agent cannot write ~/Repos" \
  bash -c '! runuser -u agent -- sh -c "f=\"\$0/.write.\$\$\"; : >\"\$f\" && rm -f \"\$f\"" "$0"' \
  "$owner_home/Repos"
check "the agent cannot read ~/Repos" \
  runuser -u agent -- test ! -r "$owner_home/Repos"
doc_proof=$owner_home/Documents/.boundary.$$
check "the owner edits a file the agent created" \
  bash -c 'runuser -u agent -- sh -c "umask 002; f=\"\$1\"; : >\"\$f\"" _ "$1" &&
             runuser -u smores -- sh -c "printf x >>\"\$1\"" _ "$1" &&
             rm -f "$1"' _ "$doc_proof"
check "the agent cannot read ~/Sync" \
  runuser -u agent -- test ! -r "$owner_home/Sync"
check "the agent cannot read the assistant password" \
  runuser -u agent -- test ! -r "$config/assistant-password"
check "the agent cannot read the coding-server password" \
  runuser -u agent -- test ! -r "$config/remote-password"
check "the agent cannot read the SSH key" \
  runuser -u agent -- test ! -r "$owner_home/.ssh/id_smortress"
check "the agent's home grants the owner read only" \
  bash -c 'getfacl -p "$0" 2>/dev/null | grep -qx "user:smores:r-x"' "$agent_home"
check "the owner reads the agent home" runuser -u smores -- test -r "$agent_home"
check "the owner cannot write the agent home" \
  bash -c '! runuser -u smores -- sh -c "f=\"\$0/.write.\$\$\"; : >\"\$f\" && rm -f \"\$f\"" "$0"' \
  "$agent_home"

# --- the data plane: smores-owned, services by ACL ---------------------------

case $host in
  smortress)
    srv=$(readlink -f /srv)
    check "the data plane belongs to smores" test "$(stat -c %U "$srv")" = smores
    check "the file plane belongs to smores" test "$(stat -c %U "$srv/files")" = smores
    check "the owner reads the file plane" runuser -u smores -- test -r "$srv/files"
    check "the agent cannot read the file plane" \
      runuser -u agent -- test ! -r "$srv/files"
    check "the agent cannot read the vault" \
      runuser -u agent -- test ! -r "$srv/files/vault"
    check "the agent cannot read the book library" \
      runuser -u agent -- test ! -r "$srv/books"
    check "the file plane names no agent ACL" \
      bash -c '! getfacl -p "$0" 2>/dev/null | grep -q "^user:agent:"' "$srv/files"
    ;;
  smorespro)
    check "the owner's ~/Sync is 700" test "$(stat -c %a "$owner_home/Sync")" = 700
    check "the agent cannot read ~/Sync" \
      runuser -u agent -- test ! -r "$owner_home/Sync"
    ;;
  *)
    printf 'check-agent-boundary: unknown host %s\n' "$host" >&2
    exit 1
    ;;
esac

# --- the assistant principal (smortress only) --------------------------------

if [ "$host" = smortress ]; then
  assistant_home=$(getent passwd assistant | cut -d: -f6)
  expected_assistant_home=$(tooling_cmd home-layout path assistant || true)
  check "the assistant's home matches the shared layout" \
    test "$assistant_home" = "$expected_assistant_home"
  check "the assistant is its own user" test "$(id -u assistant)" = 967
  check "the assistant's home is private to the assistant" \
    bash -c 'test "$(stat -c %a "$0")" = 700 && test "$(stat -c %G "$0")" = assistant' \
    "$assistant_home"
  check "the owner cannot read the assistant home" \
    runuser -u smores -- test ! -r "$assistant_home"
  check "the assistant cannot read the owner's home" \
    runuser -u assistant -- test ! -r "$owner_home"
  check "the assistant cannot read the agent's home" \
    runuser -u assistant -- test ! -r "$agent_home"
  check "the agent cannot read the assistant's home" \
    runuser -u agent -- test ! -r "$assistant_home"
  check "the assistant owns its state" \
    test "$(stat -c %U /var/lib/state/agent/local)" = assistant
  check "the agent cannot read the assistant's state" \
    runuser -u agent -- test ! -r /var/lib/state/agent/local
  for path in /srv/files /srv/files/vault /srv/books /srv/photos /srv/music; do
    check "the assistant reads $path" podman exec agent-local test -r "$path"
  done
  for path in /opt/data/feeds /opt/data/email /opt/data/calendar; do
    check "the assistant reads $path" podman exec agent-local test -r "$path"
  done
  check "the assistant writes the todo list" \
    bash -c 'podman exec agent-local sh -c "f=/srv/files/todos/.proof.\$\$; : >\"\$f\" && rm -f \"\$f\""'
  check "the assistant writes the notes" \
    bash -c 'podman exec agent-local sh -c "f=/srv/files/notes/.proof.\$\$; : >\"\$f\" && rm -f \"\$f\""'
  check "the assistant does not mount the owner home" \
    bash -c '! podman inspect -f "{{range .Mounts}}{{.Source}}\n{{end}}" agent-local | grep -qx "$0"' \
    "$owner_home"
fi

# --- the coding server: agent in a rootless netns ----------------------------

# The coding container lives in the agent's rootless store; root's podman
# cannot see it, so every inspect runs as the owner of that store.
agent_podman() {
  runuser -u agent -- env -C "$agent_home" HOME="$agent_home" \
    XDG_RUNTIME_DIR="/run/user/$(id -u agent)" podman "$@"
}
agent_container() { agent_podman exec agent-coding "$@"; }

check "the coding server listens on 127.0.0.1:49374" \
  bash -c "ss -ltn | grep -q '127.0.0.1:49374'"
check "the coding server runs as agent" test "$(server_users)" = agent
check "no coding server runs as smores" \
  bash -c '! pgrep -u smores -f "opencode(-cli)? serve( |$)" >/dev/null'
pid=$(server_pid || true)
coding_pid=$(agent_podman inspect -f '{{.State.Pid}}' agent-coding 2>/dev/null || true)
check "the coding server is in the agent-coding container" \
  bash -c 'test -n "$0" && test "$1" = "$0"' "$pid" "$coding_pid"
coding_netns=$(readlink "/proc/$pid/ns/net" 2>/dev/null || true)
container_netns=$(readlink "/proc/$coding_pid/ns/net" 2>/dev/null || true)
host_netns=$(readlink /proc/1/ns/net 2>/dev/null || true)
check "the coding server has a netns of its own" \
  bash -c 'test -n "$0" && test "$0" = "$1" && test "$0" != "$2"' \
  "$coding_netns" "$container_netns" "$host_netns"
coding_mounts=$(agent_podman inspect -f '{{range .Mounts}}{{.Source}}
{{end}}' agent-coding 2>/dev/null || true)
if [ "$host" = smortress ]; then
  expected_coding_mounts=$(printf '%s\n%s\n%s\n' \
    "$agent_home" "$owner_home/Documents" "$agent_home/.ssh")
else
  expected_coding_mounts=$(printf '%s\n%s\n' "$agent_home" "$owner_home/Documents")
fi
check "the coding container mounts only the agent home, Documents and any managed SSH directory" \
  bash -c 'test "$(printf "%s\n" "$0" | sed "/^$/d" | sort)" = "$(printf "%s\n" "$1" | sed "/^$/d" | sort)"' \
  "$coding_mounts" "$expected_coding_mounts"
check "the coding container mounts the agent home" \
  bash -c 'printf "%s\n" "$0" | grep -qx "$1"' "$coding_mounts" "$agent_home"
check "the coding container mounts ~/Documents" \
  bash -c 'printf "%s\n" "$0" | grep -qx "$1"' "$coding_mounts" "$owner_home/Documents"
if [ "$host" = smortress ]; then
  check "the coding container mounts the managed Warpgate SSH directory" \
    bash -c 'printf "%s\n" "$0" | grep -qx "$1"' "$coding_mounts" "$agent_home/.ssh"
  resolved_ssh=$(agent_container ssh -G smortress 2>/dev/null || true)
  check "the coding container resolves ssh smortress through Warpgate" \
    bash -c 'printf "%s\n" "$0" | grep -qx "hostname access.stonecat-jazz.ts.net" &&
      printf "%s\n" "$0" | grep -qx "port 2222" &&
      printf "%s\n" "$0" | grep -qx "user agent:smortress" &&
      printf "%s\n" "$0" | grep -qx "identityfile ~/.ssh/id_ed25519_warpgate" &&
      printf "%s\n" "$0" | grep -qx "identitiesonly yes" &&
      printf "%s\n" "$0" | grep -qx "userknownhostsfile /opt/data/.ssh/known_hosts"' \
    "$resolved_ssh"
fi
check "the coding container does not mount the owner ~/Repos" \
  bash -c '! printf "%s\n" "$0" | grep -qx "$1"' "$coding_mounts" "$owner_home/Repos"
srv_path=$(readlink -f /srv 2>/dev/null || printf '/srv')
check "the coding container does not mount /srv" \
  bash -c '! printf "%s\n" "$0" | grep -q "^/srv\|^$1"' "$coding_mounts" "$srv_path"
check "the coding container does not mount ~/Sync" \
  bash -c '! printf "%s\n" "$0" | grep -qx "$1"' "$coding_mounts" "$owner_home/Sync"
container_uid=$(agent_container id -u 2>/dev/null || true)
check "the coding container runs as the image's agent uid" \
  test "$container_uid" = 1000
container_file=$owner_home/Documents/.container.$$
check "the coding container writes ~/Documents through keep-id" \
  agent_container sh -c 'f="$1"; : >"$f"' _ "$container_file"
check "the container-written file belongs to the host agent" \
  test "$(stat -c %U "$container_file" 2>/dev/null || true)" = agent
rm -f "$container_file"
check "the coding container cannot see the owner ~/Repos" \
  check_not agent_container test -e "$owner_home/Repos"

agent_config_dir=$agent_home/.config/opencode
agent_service=$agent_config_dir/service.json
agent_mcp_probe() {
  agent_container python3 - "$agent_tools_url" <<'PY'
import json
import sys
import urllib.request

url = sys.argv[1]
body = json.dumps(
    {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "check-agent-boundary", "version": "1"},
        },
    }
).encode()
request = urllib.request.Request(
    url,
    data=body,
    headers={
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    },
)
with urllib.request.urlopen(request, timeout=20) as response:
    if response.status != 200:
        raise SystemExit(1)
PY
}
target_refused() {
  refused_target=$1
  if ! refused_out=$(python3 -c '
import socket, sys
host, port = sys.argv[1].rsplit(":", 1)
try:
    socket.create_connection((host, int(port)), 3)
except OSError:
    pass
else:
    print("connected")
    raise SystemExit(1)
' "$refused_target" 2>&1); then
    if [ "$refused_out" = connected ]; then
      printf 'unexpected reachability: host -> %s\n' "$refused_target" >&2
    else
      printf 'probe failed: host -> %s: %s\n' "$refused_target" "$refused_out" >&2
    fi
    return 1
  fi
}
owner_target_refused() {
  refused_target=$1
  if ! refused_out=$(runuser -u "$owner" -- python3 -c '
import socket, sys
host, port = sys.argv[1].rsplit(":", 1)
try:
    socket.create_connection((host, int(port)), 3)
except OSError:
    pass
else:
    print("connected")
    raise SystemExit(1)
' "$refused_target" 2>&1); then
    if [ "$refused_out" = connected ]; then
      printf 'unexpected reachability: %s -> %s\n' "$owner" "$refused_target" >&2
    else
      printf 'probe failed: %s -> %s: %s\n' "$owner" "$refused_target" "$refused_out" >&2
    fi
    return 1
  fi
}
peer_target_refused() {
  refused_name=$1
  refused_target=$2
  if ! refused_out=$(podman exec "$refused_name" python3 -c '
import socket, sys
host, port = sys.argv[1].rsplit(":", 1)
try:
    socket.create_connection((host, int(port)), 3)
except OSError:
    pass
else:
    print("connected")
    raise SystemExit(1)
' "$refused_target" 2>&1); then
    if [ "$refused_out" = connected ]; then
      printf 'unexpected reachability: %s -> %s\n' "$refused_name" "$refused_target" >&2
    else
      printf 'probe failed: %s -> %s: %s\n' "$refused_name" "$refused_target" "$refused_out" >&2
    fi
    return 1
  fi
}

check "the coding container has no gh binary" \
  check_not agent_container sh -c 'command -v gh >/dev/null 2>&1'
check "the coding container has no GitHub or TinyFish credential environment" \
  agent_container sh -c 'test -z "${GH_TOKEN:-}" && test -z "${TINYFISH_API_KEY:-}"'
check "the coding container mounts no upstream credential secret" \
  agent_container sh -c 'test ! -e /run/secrets/agent-coding-github-token &&
    test ! -e /run/secrets/agent-tinyfish-api-key'
check "the coding service env carries only SHELL" \
  bash -c 'jq -e "(.port == 49374) and
    ((keys | sort) == [\"env\", \"password\", \"port\"]) and
    (.password | type == \"string\" and length > 0) and
    (.env == {\"SHELL\":\"/bin/bash\"})" "$0"' "$agent_service"
check "the coding service file names no upstream credential" \
  check_not grep -qiE 'TINYFISH|GH_TOKEN|github_pat|ghp_' "$agent_service"
check "the coding agent config uses the host agent-tools MCP endpoint" \
  bash -c 'jq -e --arg url "$1" "(.websearch == null) and
    (.mcp.servers | keys == [\"agent-tools\"]) and
    .mcp.servers[\"agent-tools\"].type == \"remote\" and
    .mcp.servers[\"agent-tools\"].url == \$url and
    .mcp.servers[\"agent-tools\"].oauth == false and
    .mcp.servers[\"agent-tools\"].codemode == false" "$0"' \
  "$agent_config_dir/opencode.json" "$agent_tools_url"
check "the coding agent instructions name the agent-tools MCP workflow" \
  grep -q 'agent-tools' "$agent_config_dir/AGENTS.md"
for legacy in "$agent_home/.config/gh/token" \
  "$agent_home/.config/opencode/.env" \
  "$agent_home/.config/shell/env.sh"; do
  check "the legacy credential path $legacy is absent" \
    test ! -e "$legacy"
done
check "the agent bashrc carries no GH_TOKEN loader" \
  check_not grep -qE 'GH_TOKEN|config/gh/token' "$agent_home/.bashrc"
check "the coding agent reaches the agent-tools MCP endpoint" agent_mcp_probe
if [ "$host" = smortress ]; then
  check "the agent tools guard table is loaded" \
    nft list table inet agent_tools_guard
  for target in 10.89.79.2:18014 10.89.79.2:18015; do
    check "the owner cannot reach $target" owner_target_refused "$target"
    check "the assistant peer cannot reach $target" peer_target_refused agent-local "$target"
  done
  check "host root cannot reach the direct agent-tools listener" \
    target_refused 10.89.79.2:18014
fi
check "the old direct unit is masked for agent" \
  test -L "$agent_home/.config/systemd/user/opencode.service"
check "the coding Quadlet is root-owned and not a symlink" \
  bash -c 'test ! -L "$0" && test "$(stat -c %U:%a "$0")" = root:644' \
  "$agent_home/.config/containers/systemd/agent-coding.container"
check "the coding Quadlet enables Podman's init" \
  grep -qxF 'RunInit=true' "$agent_home/.config/containers/systemd/agent-coding.container"
container_zombies=$(agent_container sh -c \
  '(sleep 0.2 &); sleep 0.5; ps -eo stat= | grep -c "^Z" || true' 2>/dev/null || true)
check "the coding container reaps orphaned children" \
  test "$container_zombies" = 0
check "the agent user unit directory is root-owned" \
  test "$(stat -c %U:%a "$agent_home/.config/systemd/user")" = root:755
check "the agent can write its podman config directory" \
  test "$(stat -c %U "$agent_home/.config/containers")" = agent
for path in "$agent_home/.config/containers/systemd" \
  "$agent_home/.config/systemd" "$agent_home/.config/mise"; do
  check "the agent unit path $path is root-owned and not agent-writable" \
    bash -c 'test "$(stat -c %U "$0")" = root &&
                 ! runuser -u agent -- test -w "$0"' "$path"
done

# --- local-first clients and the gate ---------------------------------------

check "the CLI defaults to the local endpoint" \
  grep -q '^local_url=http://127.0.0.1:49374' "$owner_home/.local/bin/opencode"
check "the CLI remote is an explicit opt-in" \
  grep -q 'OPENCODE_REMOTE' "$owner_home/.local/bin/opencode"
# --- the assistant's config and egress (smortress only) ---------------------

if [ "$host" = smortress ]; then
  assistant_config=/var/lib/state/agent/local/.config/opencode/opencode.json
  assistant_instructions=/var/lib/state/agent/local/.config/opencode/AGENTS.md
  assistant_service=/var/lib/state/agent/local/.config/opencode/service.json
  check "the assistant config is 444" \
    test "$(stat -c %a "$assistant_config")" = 444
  check "the assistant instructions are 444" \
    test "$(stat -c %a "$assistant_instructions")" = 444
  check "the assistant config names the gateway MCP endpoint" \
    grep -q 'http://10.89.75.2:18011/mcp' "$assistant_config"
  check "the assistant config enables built-in websearch" \
    grep -q '"websearch"' "$assistant_config"
  check "the assistant config names TinyFish as the websearch provider" \
    grep -q '"provider": "tinyfish"' "$assistant_config"
  check "the assistant config denies webfetch" \
    grep -q 'webfetch:\*' "$assistant_config"
  check "the assistant config fixes gateway MCP, built-in TinyFish websearch and webfetch deny" \
    bash -c 'jq -e ".websearch == {\"provider\":\"tinyfish\"} and
      (.mcp.servers | keys == [\"gateway\"]) and
      .mcp.servers.gateway.url == \"http://10.89.75.2:18011/mcp\" and
      (.policies | any(.action == \"tool.use\" and
        .resource == \"webfetch:*\" and .effect == \"deny\"))" "$0"' \
    "$assistant_config"
  check "the assistant declares the TinyFish key as a container environment secret" \
    bash -c 'systemctl cat agent-local.service |
      grep -q "materia-agent-tinyfish-api-key,type=env,target=TINYFISH_API_KEY"'
  check "the assistant service file carries only the port, password and SHELL" \
    bash -c 'jq -e "(.port == 49376) and
      ((keys | sort) == [\"env\", \"password\", \"port\"]) and
      ((.password | type) == \"string\") and ((.password | length) > 0) and
      (.env | keys == [\"SHELL\"]) and .env.SHELL == \"/bin/bash\"" "$0"' \
    "$assistant_service"
  check "the assistant service file carries no TinyFish key" \
    bash -c '! grep -qiE "TINYFISH|tinyfish" "$0"' "$assistant_service"
  check "the assistant container carries the direct TinyFish key environment" \
    bash -c 'podman exec agent-local sh -c "test -n \"\$TINYFISH_API_KEY\""'
  check "the assistant container carries the egress proxy environment" \
    bash -c 'podman exec agent-local sh -c "test \"\$HTTPS_PROXY\" = http://10.89.78.2:18012 &&
      test \"\$NO_PROXY\" = agent-model,localhost,127.0.0.1,::1,agentgateway,agentgateway-egress,10.89.75.2,10.89.78.2"'
  check "the CONNECT proxy admits TLS-SNI agent.tinyfish.ai:443" \
    bash -c 'out=$(podman exec agent-local sh -c "timeout 10 openssl s_client \
      -proxy 10.89.78.2:18012 -connect agent.tinyfish.ai:443 \
      -servername agent.tinyfish.ai </dev/null 2>&1");
      printf "%s\n" "$out" | grep -q "^subject=CN=agent.tinyfish.ai$" &&
      printf "%s\n" "$out" | grep -q "^Verify return code: 0 (ok)$"'
  check "the CONNECT proxy refuses wrong TLS SNI on the allowed host" \
    bash -c '! podman exec agent-local sh -c "timeout 10 openssl s_client \
      -proxy 10.89.78.2:18012 -connect agent.tinyfish.ai:443 \
      -servername other.example </dev/null 2>&1" |
      grep -q "^subject=CN=agent.tinyfish.ai$"'
  check "the CONNECT proxy refuses an unlisted host" \
    bash -c '! podman exec agent-local sh -c "curl -fsS --max-time 5 -o /dev/null \
      -x http://10.89.78.2:18012 https://example.com/"'
  check "the CONNECT proxy refuses a non-443 port" \
    bash -c '! podman exec agent-local sh -c "curl -fsS --max-time 5 -o /dev/null \
      -x http://10.89.78.2:18012 https://agent.tinyfish.ai:8443/"'
  check "the CONNECT proxy refuses absolute-form HTTP" \
    bash -c '! podman exec agent-local sh -c "curl -fsS --max-time 5 -o /dev/null \
      -x http://10.89.78.2:18012 http://example.com/"'
  check "the CONNECT proxy refuses a redirect to another host" \
    bash -c '! podman exec agent-local sh -c "curl -fsS --max-time 10 -L -o /dev/null \
      -x http://10.89.78.2:18012 https://agent.tinyfish.ai/"'
  check "the CONNECT proxy refuses an IPv4 literal target" \
    bash -c '! podman exec agent-local sh -c "curl -fsS --max-time 5 -o /dev/null \
      -x http://10.89.78.2:18012 https://1.1.1.1/"'
  check "the CONNECT proxy refuses an IPv6 literal target" \
    bash -c '! podman exec agent-local sh -c "curl -fsS --max-time 5 -o /dev/null \
      -x http://10.89.78.2:18012 https://[2606:4700:4700::1111]/"'
  check "the assistant has no direct arbitrary egress" \
    bash -c '! podman exec agent-local python3 -c \
      "import socket; socket.create_connection((\"1.1.1.1\", 443), 3)"'
  check "the retired media sidecar is absent" \
    bash -c '! systemctl cat agent-media.service >/dev/null 2>&1 &&
             ! podman container exists agent-media'
  check "the retired search proxy unit is absent" \
    bash -c '! systemctl cat tinyfish-proxy.service >/dev/null 2>&1 &&
             ! podman container exists tinyfish-proxy'
fi

if [ "$failures" -ne 0 ]; then
  printf 'check-agent-boundary: %d check(s) failed on %s\n' "$failures" "$host" >&2
  exit 1
fi
printf 'check-agent-boundary: all checks passed on %s\n' "$host"
