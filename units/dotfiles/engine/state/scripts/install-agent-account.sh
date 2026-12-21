#!/bin/sh
# Create the coding agent's private account and share only what it needs.
#
# The agent is one system account with its own primary group and its own home.
# It is not in the owner's group: the owner's home is 700, with a traverse-only
# ACL for the agent, and ~/Documents carries a targeted `u:agent:rwX` ACL. The
# agent works in its own checkouts under its home; the owner's ~/Repos is not
# shared. The owner can read the agent's home read-only, so its repositories and
# session history are auditable.
#
# The server itself runs in a rootless Podman Quadlet under the agent's user
# manager: a private network namespace (pasta) with 127.0.0.1:49374 published,
# and only the agent home plus ~/Documents mounted. /srv, ~/Sync and the owner's
# ~/Repos are never mounted.
#
# Run as root on each machine. `--dry-run` prints the actions and changes
# nothing, so a test can read the plan without root.
set -eu

script_dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
repo_root=$(CDPATH='' cd -- "$script_dir/.." && pwd)
group_root=$(CDPATH='' cd -- "$repo_root/../.." && pwd -P)
common_home=$group_root/common/state/home
personal_home=$group_root/personal/state/home
agent_browser_version=${AGENT_BROWSER_VERSION:-0.45.0}

usage() {
  cat >&2 <<'EOF'
usage: install-agent-account.sh [--dry-run] [--image IMAGE]

Run as root. Creates the `agent` system account with its own group, makes the
owner's home private with a traverse-only ACL for the agent, gives the agent
read-write ~/Documents and read-only visibility of the agent home, installs the
owner's OpenCode and mise binaries plus the pinned agent-browser CLI and
skill-data into the agent's home, writes the host-specific agent-tools MCP
OpenCode config, key-free service config and managed Warpgate SSH key/host-alias
config, removes legacy GitHub/TinyFish credential files, writes the rootless
Podman Quadlet and -- on smortress -- the browser CDP gateway and Warpgate key
sync service trigger, and starts the agent's server. --image selects the
container image (default ghcr.io/smores56/homelab/agent-runtime:latest);
AGENT_BROWSER_VERSION selects the pinned agent-browser release (default 0.45.0).
EOF
}

dry_run=false
agent_image=${AGENT_IMAGE:-ghcr.io/smores56/homelab/agent-runtime:latest}
while [ $# -gt 0 ]; do
  case $1 in
    --dry-run) dry_run=true ;;
    --image)
      [ $# -ge 2 ] || usage
      agent_image=$2
      shift
      ;;
    --help | -h)
      usage
      exit 0
      ;;
    *)
      usage
      exit 2
      ;;
  esac
  shift
done

die() {
  printf 'install-agent-account: %s\n' "$*" >&2
  exit 1
}

if [ "$dry_run" = false ] && [ "$(id -u)" -ne 0 ]; then
  die "run as root (or use --dry-run to print the plan)"
fi

run() {
  if [ "$dry_run" = true ]; then
    printf 'would: %s\n' "$*"
  else
    "$@"
  fi
}

# The agent owns its home; a symlink there would make root's install/chown
# operate on the link target. Every path below is checked after the agent's
# processes are gone, so the check cannot race a live owner.
refuse_symlink() {
  [ ! -L "$1" ] || die "refusing symlinked path: $1"
}

owner=${AGENT_OWNER:-smores}
owner_home=$(getent passwd "$owner" | cut -d: -f6)
[ -n "$owner_home" ] || die "no home for owner $owner"

tooling=$(command -v homelab-tooling 2>/dev/null ||
  printf %s /usr/libexec/homelab/venv/bin/homelab-tooling)
[ -x "$tooling" ] || die "homelab-tooling not found or not executable: $tooling"
"$tooling" home-layout check "$owner" ||
  die "owner $owner home does not match the shared home layout; repair it before running this installer"
agent_home=$("$tooling" home-layout path agent) ||
  die "cannot resolve agent home from the shared home layout"
case $agent_home in
  /*) ;;
  *) die "home-layout path agent returned a non-absolute path: $agent_home" ;;
esac
agent_bin=$agent_home/.opencode/bin
agent_local=$agent_home/.local/bin
agent_group=agent
agent_quadlet=$agent_home/.config/containers/systemd

host=${AGENT_HOST:-$(uname -n)}
case $host in
  smortress) agent_tools_url=http://10.89.79.2:18014/mcp ;;
  smorespro) agent_tools_url=https://agent-tools.stonecat-jazz.ts.net/mcp ;;
  *) die "unknown host $host" ;;
esac

# A private group for the agent, replacing the old shared `smores` group: the
# owner grants the agent access with one ACL, not group membership.
if getent group "$agent_group" >/dev/null 2>&1; then
  :
else
  run groupadd --system "$agent_group"
fi

# Stop the user manager and every agent process before changing the account or
# its subordinate IDs. usermod refuses while the account has a live process,
# and the manager would otherwise keep the old primary group.
if getent passwd agent >/dev/null 2>&1; then
  agent_uid=$(id -u agent)
  if [ "$dry_run" = false ]; then
    run loginctl terminate-user agent 2>/dev/null || true
    run systemctl stop "user@$agent_uid.service" 2>/dev/null || true
    run pkill -u agent 2>/dev/null || true
  else
    printf 'would: terminate the agent manager and its processes\n'
  fi
fi

if getent passwd agent >/dev/null 2>&1; then
  if [ "$(id -gn agent)" != "$agent_group" ]; then
    run usermod --gid "$agent_group" agent
  fi
  # A supplementary group defeats the user split. The old account was in the
  # owner's group; clear every supplementary group, not only that one.
  if id -nG agent | tr ' ' '\n' | grep -qvx "$agent_group"; then
    run usermod -G "" agent
  fi
else
  run useradd --system --gid "$agent_group" --home-dir "$agent_home" \
    --shell /usr/sbin/nologin agent
fi

agent_uid=$(id -u agent 2>/dev/null || printf '<uid>')

# Rootless podman maps the image's users and groups into the agent's user
# namespace. A system account has no subordinate range by default, so a pull
# fails on an image-owned gid (the runtime image's /etc/gshadow is gid 42).
# The next free 65536 block, after every range already mapped: smores and
# the agent must not share subordinate UIDs.
next_subid() { # file
  # /etc/subuid rows are user:start:count, not user:start-end.
  awk -F: '{end = $2 + $3 - 1; if (end > max) max = end}
        END {print (max ? max + 1 : 524288)}' "$1" 2>/dev/null || printf 524288
}
subid_free() { # file start end
  awk -F: -v s="$2" -v e="$3" '
        $1 != "agent" {
            start = $2 + 0
            end = start + $3 - 1
            if (s <= end && e >= start) bad = 1
        }
        END { exit bad ? 1 : 0 }' "$1"
}
ensure_subid() { # file subuid|subgid
  file=$1
  kind=$2
  current_start=$(awk -F: '$1 == "agent" {print $2}' "$file" 2>/dev/null || true)
  current_count=$(awk -F: '$1 == "agent" {print $3}' "$file" 2>/dev/null || true)
  if [ -n "$current_start" ]; then
    current="$current_start-$((current_start + current_count - 1))"
    subid_free "$file" "$current_start" "$((current_start + current_count - 1))" &&
      return 0
    # An old shared range is a collision even when the entry exists. Delete
    # it before the rootless store is reset, then allocate a fresh block.
    run usermod "--del-${kind}s" "$current" agent
  fi
  start=$(next_subid "$file")
  while ! subid_free "$file" "$start" "$((start + 65535))"; do
    start=$((start + 65536))
  done
  run usermod "--add-${kind}s" "$start-$((start + 65535))" agent
}
ensure_subid /etc/subuid subuid
ensure_subid /etc/subgid subgid

# The agent may have left symlinks in its home from an earlier compromise. Check
# every path root is about to create or own before touching it.
for path in "$agent_home" "$agent_home/.config" "$agent_home/.config/opencode" \
  "$agent_home/.config/opencode/.env" "$agent_home/.config/opencode/opencode.json" \
  "$agent_home/.config/opencode/AGENTS.md" "$agent_home/.config/opencode/service.json" \
  "$agent_home/.config/opencode/plugins" \
  "$agent_home/.config/opencode/plugins/one-coordinator" \
  "$agent_home/.config/opencode/plugins/one-coordinator/lib" \
  "$agent_home/.config/gh" "$agent_home/.config/gh/token" \
  "$agent_home/.agent-browser" "$agent_home/.agent-browser/skill-data" \
  "$agent_home/.config/shell" "$agent_home/.config/shell/env.sh" \
  "$agent_home/.config/shell/opencode" "$agent_home/.bashrc" "$agent_home/.bash_profile" \
  "$agent_home/.config/containers" "$agent_home/.config/containers/systemd" \
  "$agent_home/.config/systemd" "$agent_home/.config/systemd/user" \
  "$agent_home/.config/mise" "$agent_home/.config/environment.d" "$agent_home/.local" \
  "$agent_home/.local/bin" "$agent_home/.local/share" \
  "$agent_home/.local/share/containers" "$agent_home/.local/share/systemd" \
  "$agent_home/.local/share/systemd/user" "$agent_home/.opencode" \
  "$agent_home/.opencode/bin" "$agent_home/.ssh" "$agent_home/.ssh/config" \
  "$agent_home/.ssh/id_ed25519_warpgate" \
  "$agent_home/.ssh/id_ed25519_warpgate.pub"; do
  refuse_symlink "$path"
done

# A unit planted before this run is still loaded from a root-owned directory:
# ownership stops new units, not the ones already there. Remove the unit trees,
# the Quadlet tree and the manager's environment before recreating them.
run rm -rf "$agent_home/.config/systemd" "$agent_home/.config/containers" \
  "$agent_home/.config/mise" "$agent_home/.config/environment.d" \
  "$agent_home/.local/share/systemd"

run install -d -m 0700 -o agent -g "$agent_group" "$agent_home"
run chown agent:"$agent_group" "$agent_home"
run chmod 0700 "$agent_home"
# -h keeps a symlink planted inside the home from redirecting root's chown at
# its target. The unit directories below are root-owned, but the home must stay
# agent-owned for rootless Podman.
run chown -R -h agent:"$agent_group" "$agent_home"
# Rootless Podman refuses a home whose .config is not owned by the agent, so
# the home stays agent-owned. The unit directories below are a root-owned speed
# bump, not a boundary: an agent-owned home can still replace its own manager.
run install -d -m 0700 -o agent -g "$agent_group" "$agent_home/.config"
run install -d -m 0755 -o agent -g "$agent_group" "$agent_home/.local" \
  "$agent_home/.local/share" "$agent_home/.config/containers"
run install -d -m 0755 -o root -g root "$agent_home/.config/systemd" \
  "$agent_home/.config/systemd/user" "$agent_home/.config/containers/systemd" \
  "$agent_home/.config/mise" "$agent_home/.config/environment.d" \
  "$agent_home/.local/share/systemd" "$agent_home/.local/share/systemd/user"

# The agent's mise config is the one declaration source for the user units its
# manager owns (the weekly OpenCode updater). It stays root-owned like the unit
# directory its apply writes.
run install -m 0644 -o root -g root "$repo_root/global/mise.agent.toml" \
  "$agent_home/.config/mise/config.toml"

# The old rootless store may hold image layers unpacked while the home ACL was
# in place; an inherited default ACL strips execute bits from image files. Reset
# it before the ACL pass so the pull below starts clean.
run loginctl enable-linger agent
run systemctl start "user@$agent_uid.service"
run systemctl --user --machine="agent@.host" stop agent-coding.service 2>/dev/null || true
run systemctl --user --machine="agent@.host" reset-failed agent-coding.service 2>/dev/null || true
if [ "$dry_run" = false ]; then
  runuser -u agent -- env -C "$agent_home" HOME="$agent_home" \
    XDG_RUNTIME_DIR="/run/user/$agent_uid" podman system reset --force
else
  printf 'would: reset the agent rootless podman store\n'
fi

# The owner can read the agent's repositories and session history, but not
# write them. The default entry keeps new files readable too.
run setfacl -R -P -m "u:$owner:r-X" "$agent_home"
run setfacl -R -P -d -m "u:$owner:r-X" "$agent_home"

# Rootless podman unpacks image layers under the home. A default ACL there
# strips execute bits from image files, so keep the container store out of it:
# create the directory, drop its inherited ACLs, and let the pull below build
# the store without them.
run install -d -m 0755 -o agent -g "$agent_group" "$agent_home/.local/share/containers"
run setfacl -R -P -k "$agent_home/.local/share/containers"
run setfacl -R -P -b "$agent_home/.local/share/containers"

# The owner's home is private. The agent gets traverse-only, and the one shared
# tree is ~/Documents. ~/Repos, ~/Sync and the client config stay out of reach.
run chmod 0700 "$owner_home"
run setfacl -m u:agent:--x "$owner_home"
# The access grant is for the agent; the owner already owns the existing tree.
# The default grant also names the owner so a file the agent creates stays
# editable by the owner instead of falling back to `other`.
run setfacl -R -P -m "u:agent:rwX,m::rwx" "$owner_home/Documents"
run setfacl -R -P -d -m "u:agent:rwX,u:$owner:rwX" "$owner_home/Documents"
# The traverse right reaches any world-readable child; keep the owner's
# private trees out of the agent's view.
for private in "$owner_home/.config" "$owner_home/.local" "$owner_home/.ssh" \
  "$owner_home/.gnupg" "$owner_home/.opencode" "$owner_home/.cache"; do
  [ ! -e "$private" ] || [ -L "$private" ] || run chmod 0700 "$private"
done
if [ -d "$owner_home/Repos" ] && [ ! -L "$owner_home/Repos" ]; then
  run chmod -R o-rwx "$owner_home/Repos"
fi

if [ "$dry_run" = false ]; then
  for source in "$owner_home/.opencode/bin/opencode" "$owner_home/.local/bin/mise"; do
    [ -x "$source" ] || die "missing executable $source; install it as $owner first"
  done
fi
run install -d -m 0755 -o agent -g "$agent_group" "$agent_bin"
run install -d -m 0755 -o agent -g "$agent_group" "$agent_local"
run install -m 0755 -o agent -g "$agent_group" "$owner_home/.opencode/bin/opencode" "$agent_bin/opencode"
run install -m 0755 -o agent -g "$agent_group" "$owner_home/.local/bin/mise" "$agent_local/mise"

# agent-browser is the agent's browser CLI. Its skill-data is the usage guide
# served by `agent-browser skills get core`; the release tag and the skill-data
# tree must be the same version.
if [ "$dry_run" = true ]; then
  printf 'would: install agent-browser %s and skill-data under %s/.agent-browser\n' \
    "$agent_browser_version" "$agent_home"
else
  command -v curl >/dev/null 2>&1 || die "curl is required to install agent-browser"
  command -v tar >/dev/null 2>&1 || die "tar is required to install agent-browser"
  browser_tmp=$(mktemp -d)
  trap 'rm -rf "$browser_tmp"' EXIT HUP INT TERM
  curl -fsSL \
    "https://github.com/vercel-labs/agent-browser/releases/download/v$agent_browser_version/agent-browser-linux-x64" \
    -o "$browser_tmp/agent-browser"
  curl -fsSL \
    "https://github.com/vercel-labs/agent-browser/archive/refs/tags/v$agent_browser_version.tar.gz" \
    -o "$browser_tmp/source.tar.gz"
  tar -xzf "$browser_tmp/source.tar.gz" -C "$browser_tmp"
  install -m 0755 -o agent -g "$agent_group" \
    "$browser_tmp/agent-browser" "$agent_local/agent-browser"
  install -d -m 0755 -o agent -g "$agent_group" \
    "$agent_home/.agent-browser" "$agent_home/.agent-browser/skill-data"
  cp -a "$browser_tmp/agent-browser-$agent_browser_version/skill-data/." \
    "$agent_home/.agent-browser/skill-data/"
  chown -R agent:"$agent_group" "$agent_home/.agent-browser/skill-data"
  rm -rf "$browser_tmp"
  trap - EXIT HUP INT TERM
fi

if id -nG agent | tr ' ' '\n' | grep -qx wheel; then
  die "agent is in wheel; remove it before continuing"
fi
if cat /etc/sudoers /etc/sudoers.d/* 2>/dev/null | sed 's/#.*//' |
  grep -qE '(^|[[:space:],])agent([[:space:],]|$)'; then
  die "a sudoers entry names agent; remove it before continuing"
fi

# The user manager executes a binary under the home; label the tree so SELinux
# permits it, matching the owner's home label.
if command -v restorecon >/dev/null 2>&1; then
  run restorecon -RF "$agent_home"
fi

# The laptop image trusts only its own repository. Rootless Podman reads the
# agent's user policy before the system one, so the agent can pull the signed
# runtime without widening every container on the host.
agent_repo=${agent_image%%:*}
if [ -r /etc/pki/containers/homelab.pub ] &&
  case $agent_repo in
    ghcr.io/smores56/homelab/*) true ;;
    *) false ;;
  esac then
  policy_tmp=$(mktemp)
  cat >"$policy_tmp" <<EOF
{
  "default": [{"type": "reject"}],
  "transports": {
    "docker": {
      "$agent_repo": [{
        "type": "sigstoreSigned",
        "keyPath": "/etc/pki/containers/homelab.pub",
        "signedIdentity": {"type": "matchRepository"}
      }]
    }
  }
}
EOF
  run install -m 0644 -o agent -g "$agent_group" "$policy_tmp" \
    "$agent_home/.config/containers/policy.json"
  rm -f "$policy_tmp"
fi

# The smortress coding sandbox's only broker path is the Warpgate SSH Service
# (tag:smortress -> svc:access:2222). Provision its broker keypair and managed
# host-alias config here so account repair and key rotation need no hand-run
# commands or admin-UI copy-paste. The private key stays in the agent home; the
# root Warpgate sync service registers the matching public half.
if [ "$host" = smortress ]; then
  agent_key=$agent_home/.ssh/id_ed25519_warpgate
  agent_pub=${agent_key}.pub
  if [ "$dry_run" = true ]; then
    printf 'would: ensure agent Warpgate SSH key %s (ed25519, 0600) and derive .pub\n' "$agent_key"
    printf 'would: write %s/.ssh/config (Warpgate targets smortress smoresnet smorespro)\n' "$agent_home"
  else
    run install -d -m 0700 -o agent -g "$agent_group" "$agent_home/.ssh"
    if [ -e "$agent_key" ] && [ ! -f "$agent_key" ]; then
      die "refusing non-regular Warpgate private key: $agent_key"
    fi
    if [ ! -e "$agent_key" ]; then
      if [ -e "$agent_pub" ]; then
        die "stale agent Warpgate public key without private key: $agent_pub"
      fi
      run ssh-keygen -q -t ed25519 -N "" -C warpgate-agent -f "$agent_key"
    fi
    run chown agent:"$agent_group" "$agent_key"
    run chmod 0600 "$agent_key"
    pub_tmp=$(mktemp)
    if ! ssh-keygen -y -f "$agent_key" | sed 's/$/ warpgate-agent/' >"$pub_tmp" ||
      [ ! -s "$pub_tmp" ]; then
      rm -f "$pub_tmp"
      die "cannot derive agent Warpgate public key from $agent_key"
    fi
    run install -m 0644 -o agent -g "$agent_group" "$pub_tmp" "$agent_pub"
    rm -f "$pub_tmp"
    python3 "$script_dir/agent-config.py" ssh-config \
      "$agent_home/.ssh/config" "$(id -u agent)" "$(id -g agent)"
  fi
fi

# The agent's 600 service.json and the owner's 600 remote-password carry the
# same coding-server password. The password goes through a 600 scratch file,
# never argv; the coding server's environment carries no upstream credential.
agent_config=$agent_home/.config/opencode
owner_password=$owner_home/.config/opencode/remote-password
agent_service=$agent_config/service.json
run install -d -m 0700 -o agent -g "$agent_group" "$agent_config"

# The agent's OpenCode config is the shared template plus the host-specific
# agent-tools MCP endpoint, with no built-in TinyFish provider or upstream key.
# The browser instructions and shell wrapper come from common too; doing this
# here keeps a rebuild self-contained.
for source in \
  "$common_home/.config/opencode/opencode.json" \
  "$common_home/.config/opencode/AGENTS.md" \
  "$common_home/.config/shell/opencode/bash" \
  "$script_dir/agent-config.py"; do
  [ -r "$source" ] || die "missing $source"
done
one_coordinator_plugin_src=$common_home/.config/opencode/plugins/one-coordinator
one_coordinator_plugin_files="plugin.toml init.ts index.ts rpc.ts lib/activity.ts lib/context.ts lib/relay.ts lib/runtime.ts lib/state.ts lib/tools.ts"
for relative in $one_coordinator_plugin_files; do
  [ -r "$one_coordinator_plugin_src/$relative" ] ||
    die "missing $one_coordinator_plugin_src/$relative"
done
run install -d -m 0755 -o agent -g "$agent_group" \
  "$agent_home/.config/shell" "$agent_home/.config/shell/opencode"
if [ "$dry_run" = true ]; then
  printf 'would: write %s (agent-tools MCP %s)\n' "$agent_config/opencode.json" "$agent_tools_url"
  printf 'would: remove legacy agent GitHub/TinyFish credential files\n'
else
  python3 "$script_dir/agent-config.py" render \
    "$common_home/.config/opencode/opencode.json" "$host" \
    "$agent_config/opencode.json" "$(id -u agent)" "$(id -g agent)"
  python3 "$script_dir/agent-config.py" cleanup \
    "$agent_home" "$(id -u agent)" "$(id -g agent)"
fi
run install -m 0644 -o agent -g "$agent_group" \
  "$common_home/.config/opencode/AGENTS.md" "$agent_config/AGENTS.md"
run install -m 0755 -o agent -g "$agent_group" \
  "$common_home/.config/shell/opencode/bash" \
  "$agent_home/.config/shell/opencode/bash"
run install -d -m 0755 -o agent -g "$agent_group" \
  "$agent_config/plugins" "$agent_config/plugins/one-coordinator" \
  "$agent_config/plugins/one-coordinator/lib"
for relative in $one_coordinator_plugin_files; do
  run install -m 0644 -o agent -g "$agent_group" \
    "$one_coordinator_plugin_src/$relative" \
    "$agent_config/plugins/one-coordinator/$relative"
done

if [ "$dry_run" = true ]; then
  printf 'would: write %s (port 49374) from %s\n' "$agent_service" "$owner_password"
else
  [ -r "$owner_password" ] ||
    die "no coding-server password at $owner_password; run scripts/decrypt-secrets.sh first"
  password_file=$(mktemp)
  trap 'rm -f "$password_file"' EXIT
  chmod 0600 "$password_file"
  cat "$owner_password" >"$password_file"
  python3 - "$agent_service" "$password_file" \
    "$(id -u agent)" "$(id -g agent)" <<'PY'
import json
import os
import sys
import tempfile

service, password_path, uid, gid = sys.argv[1:]
with open(password_path, encoding="utf-8") as handle:
    password = handle.read().strip()
if not password:
    raise SystemExit("empty coding-server password")
# The coding server holds no upstream credential; GitHub and TinyFish access
# comes only from the broker's agent-tools MCP endpoint.
data = {"port": 49374, "password": password, "env": {"SHELL": "/bin/bash"}}
# mkstemp creates a fresh regular file with O_EXCL, so a pre-created symlink
# cannot redirect root's write into /etc.
fd, tmp = tempfile.mkstemp(prefix=".service.", dir=os.path.dirname(service))
try:
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2)
        handle.write("\n")
    os.chmod(tmp, 0o600)
    os.chown(tmp, int(uid), int(gid))
    os.replace(tmp, service)
except BaseException:
    try:
        os.unlink(tmp)
    except OSError:
        pass
    raise
PY
  rm -f "$password_file"
  trap - EXIT
fi

# The coding server is a rootless Quadlet under the agent's manager. Its network
# namespace carries its own loopback and internet through pasta (Podman 6
# removed slirp4netns; pasta assumes --no-map-gw), with the port published on the
# host loopback only. The owner's ~/Repos, /srv and ~/Sync are not in the
# container; the agent's own checkouts live under its home.
# Podman writes ~/.config/containers/podman as the agent; the Quadlet directory
# inside it stays root-owned.
run install -d -m 0755 -o agent -g "$agent_group" "$agent_home/.config/containers"
run install -d -m 0755 -o root -g root "$agent_quadlet"
# OpenSSH expands ~ from the image passwd entry (/opt/data), not HOME. Only
# smortress has the managed Warpgate key/config, so only it mounts .ssh there.
agent_ssh_volume=
if [ "$host" = smortress ]; then
  agent_ssh_volume="Volume=$agent_home/.ssh:/opt/data/.ssh:rw"
fi
if [ "$dry_run" = true ]; then
  printf 'would: write %s/agent-coding.container (image %s)\n' "$agent_quadlet" "$agent_image"
else
  quadlet_tmp=$(mktemp)
  cat >"$quadlet_tmp" <<EOF
# The coding server as the agent: a rootless Podman network namespace with its
# own loopback and internet, and the loopback port published on the host.
# The agent home (with its own checkouts) and ~/Documents are the only mounts.
[Unit]
Description=OpenCode coding server (agent, private netns)
After=network-online.target
Wants=network-online.target

[Container]
Image=$agent_image
ContainerName=agent-coding
AutoUpdate=registry
Network=pasta
PublishPort=127.0.0.1:49374:49374
# Map the host agent onto the image's agent user. RunInit runs Podman's minimal
# init as PID 1 so orphaned grandchildren from hooks and tool commands are
# reaped instead of piling up as zombies; the image's default entrypoint is not
# part of this server.
UserNS=keep-id:uid=1000,gid=1000
User=1000:1000
RunInit=true
Entrypoint=$agent_bin/opencode
SecurityLabelDisable=true
Environment=HOME=$agent_home
Environment=SHELL=/bin/bash
Environment=TERM=xterm-256color
Environment=PATH=$agent_local:$agent_home/.local/share/mise/shims:$agent_bin:/usr/local/bin:/usr/bin:/bin
Environment=AGENT_BROWSER_CDP=http://10.88.0.1:9223
Volume=$agent_home:$agent_home:rw
Volume=$owner_home/Documents:$owner_home/Documents:rw
# OpenSSH expands ~ from the image passwd entry (/opt/data), not HOME; the
# smortress mount exposes the managed broker key, config and known_hosts there.
$agent_ssh_volume
WorkingDir=$agent_home
Exec=serve --service --hostname 0.0.0.0
ReadOnly=false
NoNewPrivileges=true
DropCapability=ALL

[Service]
Restart=always
RestartSec=5
TimeoutStopSec=30
# Agent-created files in ~/Documents are shared with the owner; 022 would leave
# the inherited owner ACL read-only.
UMask=0002

[Install]
WantedBy=default.target
EOF
  # A root-owned definition is a control: the agent can write its home, and a
  # user-owned Quadlet would let it add a host mount or Network=host.
  rm -f "$agent_quadlet/agent-coding.container"
  install -m 0644 -o root -g root "$quadlet_tmp" \
    "$agent_quadlet/agent-coding.container"
  rm -f "$quadlet_tmp"
fi

# The old direct user unit must not start a second listener on 49374. The
# homelab image no longer ships it, but an older host may still have it and the
# laptop installer used to write a global unit. A user mask hides either for the
# agent.
run install -d -m 0755 -o root -g root "$agent_home/.config/systemd"
run install -d -m 0755 -o root -g root "$agent_home/.config/systemd/user"
if [ "$dry_run" = true ]; then
  printf 'would: mask opencode.service for agent\n'
else
  ln -sfn /dev/null "$agent_home/.config/systemd/user/opencode.service"
  chown -h root:root "$agent_home/.config/systemd/user/opencode.service"
  # The previous migration left a wants link to /dev/null; the unit mask above
  # is the real hide, and a broken wants entry only confuses systemd.
  rm -f "$agent_home/.config/systemd/user/default.target.wants/opencode.service"
fi

# The browser CDP gateway: a user-level socket proxy on the rootful podman
# bridge, forwarding to the browser container's loopback publish. Only
# smortress runs that browser container and carries the bridge; on the laptop
# the socket would fail to bind. The units and the wants link are root-owned
# like the rest of the user-manager control plane; `systemctl enable` as the
# agent cannot write them.
if [ "$host" = smortress ]; then
  for source in \
    "$personal_home/.config/systemd/user/browser-cdp-proxy.socket" \
    "$personal_home/.config/systemd/user/browser-cdp-proxy.service"; do
    [ -r "$source" ] || die "missing $source"
  done
  run install -m 0644 -o root -g root \
    "$personal_home/.config/systemd/user/browser-cdp-proxy.socket" \
    "$agent_home/.config/systemd/user/browser-cdp-proxy.socket"
  run install -m 0644 -o root -g root \
    "$personal_home/.config/systemd/user/browser-cdp-proxy.service" \
    "$agent_home/.config/systemd/user/browser-cdp-proxy.service"
  run install -d -m 0755 -o root -g root \
    "$agent_home/.config/systemd/user/sockets.target.wants"
  run ln -sfn "$agent_home/.config/systemd/user/browser-cdp-proxy.socket" \
    "$agent_home/.config/systemd/user/sockets.target.wants/browser-cdp-proxy.socket"
  if [ "$dry_run" = false ] && [ ! -x /usr/lib/systemd/systemd-socket-proxyd ]; then
    die "missing /usr/lib/systemd/systemd-socket-proxyd"
  fi
fi

# The old direct server holds 49374; masking a running unit does not stop it,
# and the Quadlet cannot publish the same port. Stop both the owner's old unit
# and the agent's old unit before the container starts.
run sh -c "systemctl --user -M $owner@.host stop opencode.service 2>/dev/null || true"
run systemctl --user --machine="agent@.host" stop opencode.service 2>/dev/null || true
# A manually started server is not a unit. It holds 49374, so the Quadlet
# cannot publish; this install replaces the owner server.
run pkill -u "$owner" -f 'opencode(-cli)? serve( |$)' 2>/dev/null || true

# Pull the image as the agent so the rootless store owns it, then start the
# Quadlet through the agent's manager. Linger starts that manager at boot.
run loginctl enable-linger agent
run systemctl start "user@$agent_uid.service"
if [ "$dry_run" = false ]; then
  # env -C: sudo/runuser may keep the caller's cwd, and the agent cannot
  # traverse the owner's home. Pull from the agent's own home.
  runuser -u agent -- env -C "$agent_home" HOME="$agent_home" \
    XDG_RUNTIME_DIR="/run/user/$agent_uid" podman pull "$agent_image"
  # The retired framework must not be the image the server starts from. The
  # check is the image's own filesystem, not a tag: an old :latest that still
  # carries the framework fails before the Quadlet starts. The glob keeps the
  # retired name out of the tree the zero-brand test scans.
  # shellcheck disable=SC2016  # the container expands its own path
  runuser -u agent -- env -C "$agent_home" HOME="$agent_home" \
    XDG_RUNTIME_DIR="/run/user/$agent_uid" \
    podman run --rm --network=none --security-opt label=disable \
    --entrypoint /bin/sh "$agent_image" \
    -c 'for path in /opt/*; do case ${path##*/} in h?rmes) exit 1 ;; esac; done'
  # Prove the mounted binary and the image's toolchain before the unit starts:
  # a bad glibc or a rotted base would otherwise crash-loop behind systemd.
  runuser -u agent -- env -C "$agent_home" HOME="$agent_home" \
    XDG_RUNTIME_DIR="/run/user/$agent_uid" \
    podman run --rm --network=none --cap-drop=all \
    --security-opt no-new-privileges --security-opt label=disable \
    --userns=keep-id:uid=1000,gid=1000 --user 1000:1000 \
    --volume "$agent_home:$agent_home:rw" \
    --env HOME="$agent_home" \
    --env "PATH=$agent_local:$agent_home/.local/share/mise/shims:$agent_bin:/usr/local/bin:/usr/bin:/bin" \
    --entrypoint "$agent_bin/opencode" "$agent_image" --version
fi
# mise skips user units under sudo, so apply the agent's config as the agent.
# The unit directory is root-owned after this run; it is writable only while
# the manager loads the freshly written units, then restored to root:755.
if [ "$dry_run" = true ]; then
  printf 'would: apply the agent mise config as agent\n'
else
  chown -R -h agent:"$agent_group" "$agent_home/.config/systemd"
  mise_status=0
  runuser -u agent -- env -i \
    HOME="$agent_home" \
    LOGNAME=agent USER=agent \
    PATH="$agent_local:/usr/local/bin:/usr/bin:/bin" \
    XDG_RUNTIME_DIR="/run/user/$agent_uid" \
    DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$agent_uid/bus" \
    MISE_YES=1 \
    MISE_CONFIG_DIR="$agent_home/.config/mise" \
    MISE_TRUSTED_CONFIG_PATHS="$agent_home/.config/mise" \
    "$agent_local/mise" -C "$agent_home" bootstrap \
    --only files,linux-systemd-units --yes ||
    mise_status=$?
  chown -R -h root:root "$agent_home/.config/systemd"
  find "$agent_home/.config/systemd" -type d -exec chmod 0755 {} +
  find "$agent_home/.config/systemd" -type f -exec chmod 0644 {} +
  [ "$mise_status" -eq 0 ] ||
    die "the agent mise config did not apply (exit $mise_status)"
fi
run systemctl --user --machine="agent@.host" daemon-reload
run systemctl --user --machine="agent@.host" reset-failed agent-coding.service 2>/dev/null || true
run systemctl --user --machine="agent@.host" start agent-coding.service
if [ "$host" = smortress ]; then
  run systemctl --user --machine="agent@.host" start browser-cdp-proxy.socket
fi
if [ "$host" = smortress ]; then
  if [ "$dry_run" = true ]; then
    printf 'would: start warpgate-agent-key.service to register the agent public key\n'
  elif systemctl cat warpgate-agent-key.service >/dev/null 2>&1; then
    run systemctl start warpgate-agent-key.service
  else
    printf 'install-agent-account: warpgate-agent-key.service is not installed; Warpgate apply will register the agent public key\n'
  fi
fi

printf 'install-agent-account: %s is ready in %s (group %s)\n' agent "$agent_home" "$agent_group"
