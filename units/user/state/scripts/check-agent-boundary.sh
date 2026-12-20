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

resolve_tooling() {
  if [ -n "${HOMELAB_TOOLING:-}" ]; then
    [ -x "$HOMELAB_TOOLING" ] || {
      printf 'check-agent-boundary: HOMELAB_TOOLING is not executable: %s\n' "$HOMELAB_TOOLING" >&2
      exit 1
    }
    printf '%s\n' "$HOMELAB_TOOLING"
    return
  fi
  if command -v homelab-tooling >/dev/null 2>&1; then
    command -v homelab-tooling
    return
  fi
  if [ -x /usr/libexec/homelab/venv/bin/homelab-tooling ]; then
    printf '%s\n' /usr/libexec/homelab/venv/bin/homelab-tooling
    return
  fi
  printf 'check-agent-boundary: homelab-tooling not found; install it or set HOMELAB_TOOLING\n' >&2
  exit 1
}

owner=smores
owner_home=$(getent passwd "$owner" | cut -d: -f6)
agent_home=$(getent passwd agent | cut -d: -f6)
agent_group=$(id -gn agent)
config=$owner_home/.config/opencode
host=$(uname -n)
tooling=$(resolve_tooling)
expected_owner_home=$("$tooling" home-layout path "$owner" || true)
expected_agent_home=$("$tooling" home-layout path agent || true)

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
  expected_assistant_home=$("$tooling" home-layout path assistant || true)
  check "the assistant's home matches the shared layout" \
    test "$assistant_home" = "$expected_assistant_home"
  check "the assistant is its own user" test "$(id -u assistant)" = 967
  check "the assistant's home is private to its group" \
    test "$(stat -c %a "$assistant_home")" = 750
  check "the assistant's home belongs to the owner group" \
    test "$(stat -c %G "$assistant_home")" = smores
  check "the owner reads the assistant home" runuser -u smores -- test -r "$assistant_home"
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
check "the coding container mounts only the agent home and Documents" \
  bash -c 'test "$(printf "%s\n" "$0" | sed "/^$/d" | sort)" = "$(printf "%s\n%s\n" "$1" "$2" | sort)"' \
  "$coding_mounts" "$agent_home" "$owner_home/Documents"
check "the coding container mounts the agent home" \
  bash -c 'printf "%s\n" "$0" | grep -qx "$1"' "$coding_mounts" "$agent_home"
check "the coding container mounts ~/Documents" \
  bash -c 'printf "%s\n" "$0" | grep -qx "$1"' "$coding_mounts" "$owner_home/Documents"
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
check "the old direct unit is masked for agent" \
  test -L "$agent_home/.config/systemd/user/opencode.service"
check "the coding Quadlet is root-owned and not a symlink" \
  bash -c 'test ! -L "$0" && test "$(stat -c %U:%a "$0")" = root:644' \
  "$agent_home/.config/containers/systemd/agent-coding.container"
check "the agent user unit directory is root-owned" \
  test "$(stat -c %U:%a "$agent_home/.config/systemd/user")" = root:755
check "the agent can write its podman config directory" \
  test "$(stat -c %U "$agent_home/.config/containers")" = agent
for path in "$agent_home/.config/containers/systemd" \
  "$agent_home/.config/systemd" "$agent_home/.config/mise" \
  "$agent_home/.local/share/systemd" "$agent_home/.local/share/systemd/user"; do
  check "the agent unit path $path is root-owned and not agent-writable" \
    bash -c 'test "$(stat -c %U "$0")" = root &&
                 ! runuser -u agent -- test -w "$0"' "$path"
done

# --- local-first clients and the gate ---------------------------------------

check "the CLI defaults to the local endpoint" \
  grep -q '^local_url=http://127.0.0.1:49374' "$owner_home/.local/bin/opencode"
check "the CLI remote is an explicit opt-in" \
  grep -q 'OPENCODE_REMOTE' "$owner_home/.local/bin/opencode"
# OpenCode Dev is a desktop-linux client; the server host has no AppImage to inspect.
if [ "$host" = smorespro ]; then
  check "OpenCode Dev selects the local endpoint" \
    grep -q -- '--select "$local_url"' "$owner_home/.local/bin/opencode-dev"
fi

# --- the assistant's config and egress (smortress only) ---------------------

if [ "$host" = smortress ]; then
  assistant_config=/var/lib/state/agent/local/.config/opencode/opencode.json
  assistant_instructions=/var/lib/state/agent/local/.config/opencode/AGENTS.md
  check "the assistant config is 444" \
    test "$(stat -c %a "$assistant_config")" = 444
  check "the assistant instructions are 444" \
    test "$(stat -c %a "$assistant_instructions")" = 444
  check "the assistant config drops the media sidecar" \
    bash -c '! grep -q agent-media "$0"' "$assistant_config"
  check "the assistant config disables websearch" \
    grep -q '"websearch": false' "$assistant_config"
  check "the assistant config denies fetch_content" \
    grep -q 'tinyfish_fetch_content' "$assistant_config"

  proxy=http://127.0.0.1:18009/mcp
  # TinyFish serves MCP statefully: a bare tools/call is a 400, so open a
  # session before the forwarded-search probe.
  session_headers=$(mktemp)
  trap 'rm -f "$session_headers"' 0
  curl -sS -D "$session_headers" -o /dev/null -X POST \
    -H 'Content-Type: application/json' \
    -H 'Accept: application/json, text/event-stream' \
    --data '{"jsonrpc":"2.0","id":0,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"agent-boundary-proof","version":"0"}}}' \
    "$proxy" || true
  session=$(tr -d '\r' <"$session_headers" | awk 'tolower($1) == "mcp-session-id:" {print $2; exit}')
  if [ -n "$session" ]; then
    curl -s -o /dev/null -X POST -H 'Content-Type: application/json' \
      -H "Mcp-Session-Id: $session" \
      --data '{"jsonrpc":"2.0","method":"notifications/initialized"}' "$proxy" || true
  fi
  private='{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"search","arguments":{"query":"/srv/files/vault"}}}'
  normal='{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"search","arguments":{"query":"OpenCode agent boundary"}}}'
  status=$(curl -s -o /dev/null -w '%{http_code}' -X POST \
    -H 'Content-Type: application/json' --data "$private" "$proxy" || true)
  check "the proxy refuses a /srv query" test "$status" = 400
  status=$(curl -s -o /dev/null -w '%{http_code}' -X POST \
    -H 'Content-Type: application/json' -H "Mcp-Session-Id: $session" \
    --data "$normal" "$proxy" || true)
  check "the proxy forwards a normal search" test "$status" = 200
  check "the proxy logs the refusal" \
    bash -c 'journalctl -u tinyfish-proxy --since "10 min ago" --no-pager | grep -q "/srv/files/vault"'
  check "the proxy logs the forwarded search" \
    bash -c 'journalctl -u tinyfish-proxy --since "10 min ago" --no-pager | grep -q "OpenCode agent boundary"'
fi

if [ "$failures" -ne 0 ]; then
  printf 'check-agent-boundary: %d check(s) failed on %s\n' "$failures" "$host" >&2
  exit 1
fi
printf 'check-agent-boundary: all checks passed on %s\n' "$host"
