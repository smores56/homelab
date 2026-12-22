#!/usr/bin/env bash
# Seed the coding agent's root-managed home config, tools and rootless Quadlet
# after the principals component has created the account. Root installs are
# checked for symlinks first; the user manager is stopped while the home is
# changed and started again after the managed files are in place.
set -euo pipefail
umask 022

component_dir=${AGENT_COMPONENT_DIR:-/var/lib/materia/components/agent}
agent_home=${AGENT_HOME:-/var/home/agent}
mise_version=2026.12.14
mise_sha256=84f22ab67d913ff12e98d6275c0a5aa4d11bcfa6cd2e55deda364982575c336a
opencode_version=2.6.6
agent_browser_version=0.45.0
agent_browser_sha256=5eff2baaabb337ec728e4571ccfb228ad1fb6babce529fcaf7a6062fcdec6087
agent_user=agent
agent_group=agent
secret_name=materia-agent-coding-password
image=ghcr.io/smores56/homelab/agent-runtime:latest

die() {
  printf 'agent-home-seed: %s\n' "$*" >&2
  exit 1
}

[[ $EUID -eq 0 ]] || die "must run as root"
[[ $(uname -m) == x86_64 ]] || die "unsupported architecture $(uname -m)"
[[ -d $component_dir ]] || die "component directory $component_dir is missing"

account=$(getent passwd "$agent_user" 2>/dev/null || true)
[[ -n $account ]] || die "$agent_user account is missing; principals component did not run"
IFS=: read -r _ _ agent_uid _ _ account_home _ <<<"$account"
[[ $account_home == "$agent_home" ]] ||
  die "$agent_user home is $account_home, expected $agent_home"

scratch=$(mktemp -d /tmp/agent-home-seed.XXXXXX)
service_tmp=
cleanup() {
  rm -rf -- "$scratch"
  if [[ -n $service_tmp ]]; then
    rm -f -- "$service_tmp"
  fi
}
trap cleanup EXIT HUP INT TERM

refuse_symlink() { # path
  [[ ! -L $1 ]] || die "refusing symlinked path: $1"
}

refuse_chain() { # relative path under the agent home, including the leaf
  local relative=$1 current=$agent_home part
  [[ -n $relative ]] || return 0
  local -a parts=()
  IFS=/ read -r -a parts <<<"$relative"
  for part in "${parts[@]}"; do
    [[ -n $part ]] || continue
    current="$current/$part"
    refuse_symlink "$current"
  done
}

refuse_parent_chain() { # relative path under the agent home, excluding the leaf
  local relative=$1 parent
  parent=$(dirname -- "$relative")
  [[ $parent == . ]] || refuse_chain "$parent"
}

remove_regular() { # relative path
  local relative=$1 path=$agent_home/$1
  refuse_chain "$relative"
  [[ -e $path ]] || return 0
  [[ -f $path ]] || die "refusing non-regular legacy path: $path"
  rm -f -- "$path"
}

remove_tree() { # relative path
  local relative=$1 path=$agent_home/$1
  refuse_chain "$relative"
  [[ -e $path ]] || return 0
  [[ -d $path ]] || die "refusing non-directory legacy path: $path"
  rm -rf -- "$path"
}

remove_symlink_or_file() { # relative path
  local relative=$1 path=$agent_home/$1
  refuse_parent_chain "$relative"
  if [[ -L $path ]]; then
    rm -f -- "$path"
  elif [[ -e $path ]]; then
    [[ -f $path ]] || die "refusing non-file legacy path: $path"
    rm -f -- "$path"
  fi
}

reset_dir() { # relative path mode owner group
  local relative=$1 mode=$2 owner=$3 group=$4 path
  refuse_chain "$relative"
  path=$agent_home/$relative
  if [[ -e $path ]]; then
    [[ -d $path ]] || die "refusing non-directory path: $path"
    rm -rf -- "$path"
  fi
  install -d -m "$mode" -o "$owner" -g "$group" -- "$path"
}

ensure_dir() { # relative path mode owner group
  local relative=$1 mode=$2 owner=$3 group=$4 path
  refuse_chain "$relative"
  path=$agent_home/$relative
  install -d -m "$mode" -o "$owner" -g "$group" -- "$path"
  chmod "$mode" -- "$path"
  chown "$owner:$group" -- "$path"
}

install_file() { # source relative-dest mode owner group
  local source=$1 relative=$2 mode=$3 owner=$4 group=$5 path
  refuse_chain "$relative"
  path=$agent_home/$relative
  [[ -f $path || ! -e $path ]] || die "refusing non-file destination: $path"
  install -m "$mode" -o "$owner" -g "$group" -- "$source" "$path"
}

strip_gh_token_loader() { # relative path
  local relative=$1 path=$agent_home/$1 mode tmp
  refuse_chain "$relative"
  [[ -e $path ]] || return 0
  [[ -f $path ]] || die "refusing non-regular shell file: $path"
  mode=$(stat -c '%a' -- "$path")
  tmp=$(mktemp "$scratch/bashrc.XXXXXX")
  awk '
    /^[[:space:]]*# (Load the agent.s GitHub token|The token is a fine-grained PAT)/ {
      skipping = 1; saw_if = 0; depth = 0; next
    }
    skipping {
      if ($0 ~ /^[[:space:]]*if([[:space:]]|$)/) { saw_if = 1; depth++ }
      else if (saw_if && $0 ~ /^[[:space:]]*fi([[:space:]]|$)/) {
        depth--
        if (depth <= 0) skipping = 0
      } else if (!saw_if && $0 ~ /^[[:space:]]*unset _gh_token_file/) skipping = 0
      next
    }
    /_gh_token_file|GH_TOKEN/ { next }
    { print }
  ' "$path" >"$tmp"
  if cmp -s -- "$path" "$tmp"; then
    rm -f -- "$tmp"
    return 0
  fi
  if [[ ! -s $tmp ]]; then
    rm -f -- "$tmp"
    rm -f -- "$path"
    return 0
  fi
  chmod "$mode" -- "$tmp"
  chown "$agent_user:$agent_group" -- "$tmp"
  mv -f -- "$tmp" "$path"
}

# Stop the user manager and any agent process before root edits unit-owned
# paths under the agent-writable home.
systemctl stop "user@${agent_uid}.service" >/dev/null 2>&1 || true
loginctl terminate-user "$agent_user" >/dev/null 2>&1 || true
pkill -u "$agent_uid" >/dev/null 2>&1 || true

refuse_symlink "$agent_home"
[[ -d $agent_home ]] || die "$agent_home is missing; principals component did not run"

# Legacy credentials and home tool paths must not survive the move to the
# component-managed mise profile.
remove_regular ".config/gh/token"
remove_regular ".config/opencode/.env"
remove_regular ".config/shell/env.sh"
remove_tree ".local/share/mise/installs/gh"
remove_tree ".local/share/mise/downloads/gh"
remove_symlink_or_file ".local/share/mise/shims/gh"
remove_symlink_or_file ".local/bin/opencode"
remove_symlink_or_file ".local/bin/agent-browser"
remove_regular ".opencode/bin/opencode"
remove_regular ".opencode/bin/opencode.last-good"
strip_gh_token_loader ".bashrc"
strip_gh_token_loader ".bash_profile"

# Reset root-owned user manager/Quadlet/config directories on every seed so an
# agent-owned file cannot persist a unit across a component update.
remove_tree ".config/environment.d"
remove_tree ".local/share/systemd"
reset_dir ".config/systemd" 0755 root root
ensure_dir ".config/systemd/user" 0755 root root
reset_dir ".config/containers/systemd" 0755 root root
reset_dir ".config/mise" 0755 root root

ensure_dir ".config" 0700 "$agent_user" "$agent_group"
ensure_dir ".config/opencode" 0700 "$agent_user" "$agent_group"
ensure_dir ".config/shell" 0755 "$agent_user" "$agent_group"
ensure_dir ".config/shell/opencode" 0755 "$agent_user" "$agent_group"
ensure_dir ".config/containers" 0755 "$agent_user" "$agent_group"
ensure_dir ".local" 0755 "$agent_user" "$agent_group"
ensure_dir ".local/bin" 0755 "$agent_user" "$agent_group"
ensure_dir ".local/share" 0755 "$agent_user" "$agent_group"
ensure_dir ".local/state" 0755 "$agent_user" "$agent_group"
ensure_dir ".cache" 0755 "$agent_user" "$agent_group"
ensure_dir ".local/share/mise" 0755 "$agent_user" "$agent_group"
ensure_dir ".local/share/containers" 0755 "$agent_user" "$agent_group"
ensure_dir ".agent-browser" 0755 "$agent_user" "$agent_group"
ensure_dir ".ssh" 0700 "$agent_user" "$agent_group"

# Install the pinned mise binary once, verified by digest.
mise_bin=$agent_home/.local/bin/mise
install_mise() {
  local downloaded
  if [[ -f $mise_bin && ! -L $mise_bin && -x $mise_bin ]] &&
    [[ $(sha256sum -- "$mise_bin" | awk '{print $1}') == "$mise_sha256" ]]; then
    return 0
  fi
  refuse_symlink "$mise_bin"
  downloaded=$(mktemp "$scratch/mise.XXXXXX")
  curl -fsSL --proto '=https' --tlsv1.2 \
    "https://github.com/jdx/mise/releases/download/v${mise_version}/mise-v${mise_version}-linux-x64" \
    -o "$downloaded"
  printf '%s  %s\n' "$mise_sha256" "$downloaded" | sha256sum -c - >/dev/null ||
    die "downloaded mise did not match its pinned digest"
  install -m 0755 -o "$agent_user" -g "$agent_group" -- "$downloaded" "$mise_bin"
}
install_mise

install_file "$component_dir/templates/coding/mise-agent.toml" ".config/mise/config.toml" 0644 root root
install_file "$component_dir/templates/coding/opencode.json" ".config/opencode/opencode.json" 0644 "$agent_user" "$agent_group"
install_file "$component_dir/templates/coding/AGENTS.md" ".config/opencode/AGENTS.md" 0644 "$agent_user" "$agent_group"
install_file "$component_dir/templates/coding/shell/opencode/bash" ".config/shell/opencode/bash" 0755 "$agent_user" "$agent_group"

plugin_source=$component_dir/templates/coding/plugins/one-coordinator
[[ -d $plugin_source ]] || die "missing managed one-coordinator plugin source"
if find "$plugin_source" -type l | grep -q .; then
  die "managed one-coordinator plugin contains a symlink"
fi
reset_dir ".config/opencode/plugins" 0755 "$agent_user" "$agent_group"
ensure_dir ".config/opencode/plugins/one-coordinator" 0755 "$agent_user" "$agent_group"
ensure_dir ".config/opencode/plugins/one-coordinator/lib" 0755 "$agent_user" "$agent_group"
while IFS= read -r relative; do
  [[ -n $relative ]] || continue
  install_file "$plugin_source/$relative" ".config/opencode/plugins/one-coordinator/$relative" \
    0644 "$agent_user" "$agent_group"
done < <(cd "$plugin_source" && find . -type f -printf '%P\n' | sort)

# The coding server password comes from the component's Podman secret. The
# value goes through a 0600 temporary file and the shell variable only, never
# into argv or a log line.
password=$(podman secret inspect --showsecret --format '{{.SecretData}}' "$secret_name" 2>/dev/null) ||
  die "Podman secret $secret_name is missing or unreadable"
[[ -n $password ]] || die "Podman secret $secret_name is empty"
escaped=${password//\\/\\\\}
escaped=${escaped//\"/\\\"}
escaped=${escaped//$'\n'/\\n}
escaped=${escaped//$'\r'/\\r}
escaped=${escaped//$'\t'/\\t}
service_tmp=$(mktemp "$agent_home/.config/opencode/.service.XXXXXX")
printf '{\n  "port": 49374,\n  "password": "%s",\n  "env": {\n    "SHELL": "/bin/bash"\n  }\n}\n' \
  "$escaped" >"$service_tmp"
chmod 0600 -- "$service_tmp"
chown "$agent_user:$agent_group" -- "$service_tmp"
mv -f -- "$service_tmp" "$agent_home/.config/opencode/service.json"
service_tmp=
unset password escaped

# Rootless Podman does not need an agent edit to the host policy; this user
# policy accepts only this repository's signed runtime image.
if [[ -r /etc/pki/containers/homelab.pub ]]; then
  policy_tmp=$(mktemp "$scratch/policy.XXXXXX")
  cat >"$policy_tmp" <<'JSON'
{
  "default": [{"type": "reject"}],
  "transports": {
    "docker": {
      "ghcr.io/smores56/homelab/agent-runtime": [{
        "type": "sigstoreSigned",
        "keyPath": "/etc/pki/containers/homelab.pub",
        "signedIdentity": {"type": "matchRepository"}
      }]
    }
  }
}
JSON
  install_file "$policy_tmp" ".config/containers/policy.json" 0644 "$agent_user" "$agent_group"
fi

# The Warpgate broker key and host-alias config live only on smortress; the key
# is generated once and the public half is derived from the private key.
agent_key=$agent_home/.ssh/id_ed25519_warpgate
agent_pub=${agent_key}.pub
refuse_chain ".ssh/id_ed25519_warpgate"
refuse_chain ".ssh/id_ed25519_warpgate.pub"
if [[ -e $agent_key && ! -f $agent_key ]]; then
  die "refusing non-regular Warpgate private key: $agent_key"
fi
if [[ ! -e $agent_key ]]; then
  [[ ! -e $agent_pub ]] || die "stale Warpgate public key without private key: $agent_pub"
  ssh-keygen -q -t ed25519 -N "" -C warpgate-agent -f "$agent_key" >/dev/null
fi
chown "$agent_user:$agent_group" -- "$agent_key"
chmod 0600 -- "$agent_key"
pub_tmp=$(mktemp "$scratch/warpgate-pub.XXXXXX")
ssh-keygen -y -f "$agent_key" | sed 's/$/ warpgate-agent/' >"$pub_tmp"
[[ -s $pub_tmp ]] || die "cannot derive Warpgate public key from $agent_key"
install -m 0644 -o "$agent_user" -g "$agent_group" -- "$pub_tmp" "$agent_pub"
install_file "$component_dir/templates/coding/ssh-config.txt" ".ssh/config" 0600 "$agent_user" "$agent_group"

# mise installs OpenCode and agent-browser into the agent's own data tree.
# If both pinned paths are already present the command is a no-op offline.
opencode_bin=$agent_home/.local/share/mise/installs/github-sst-opencode/$opencode_version/opencode
browser_bin=$agent_home/.local/share/mise/installs/github-vercel-labs-agent-browser/$agent_browser_version/agent-browser
if [[ ! -x $opencode_bin || ! -x $browser_bin ]]; then
  runuser -u "$agent_user" -- env -i \
    HOME="$agent_home" LOGNAME="$agent_user" USER="$agent_user" \
    PATH="$agent_home/.local/bin:/usr/local/bin:/usr/bin:/bin" \
    MISE_CONFIG_DIR="$agent_home/.config/mise" \
    MISE_DATA_DIR="$agent_home/.local/share/mise" \
    MISE_CACHE_DIR="$agent_home/.cache/mise" \
    MISE_STATE_DIR="$agent_home/.local/state/mise" \
    MISE_TRUSTED_CONFIG_PATHS="$agent_home/.config/mise" \
    MISE_YES=1 \
    "$mise_bin" -C "$agent_home" install --yes
fi
[[ -x $opencode_bin ]] || die "mise did not install OpenCode $opencode_version at $opencode_bin"
[[ -x $browser_bin ]] || die "mise did not install agent-browser $agent_browser_version at $browser_bin"
printf '%s  %s\n' "$agent_browser_sha256" "$browser_bin" | sha256sum -c - >/dev/null ||
  die "mise installed an unexpected agent-browser binary"
ln -sfn "../share/mise/installs/github-sst-opencode/$opencode_version/opencode" \
  "$agent_home/.local/bin/opencode"
chown -h "$agent_user:$agent_group" -- "$agent_home/.local/bin/opencode"
ln -sfn "../share/mise/installs/github-vercel-labs-agent-browser/$agent_browser_version/agent-browser" \
  "$agent_home/.local/bin/agent-browser"
chown -h "$agent_user:$agent_group" -- "$agent_home/.local/bin/agent-browser"

skill_root=$agent_home/.agent-browser
skill_data=$skill_root/skill-data
skill_version=
[[ -f $skill_root/version ]] && skill_version=$(<"$skill_root/version")
if [[ $skill_version != "$agent_browser_version" || ! -d $skill_data ]]; then
  keep_skill=$(mktemp "$scratch/source.XXXXXX")
  curl -fsSL --proto '=https' --tlsv1.2 \
    "https://github.com/vercel-labs/agent-browser/archive/refs/tags/v${agent_browser_version}.tar.gz" \
    -o "$keep_skill"
  extract=$scratch/agent-browser-source
  mkdir -p "$extract"
  tar -xzf "$keep_skill" -C "$extract"
  source_data=$extract/agent-browser-$agent_browser_version/skill-data
  [[ -d $source_data ]] || die "agent-browser source archive lacks skill-data"
  refuse_chain ".agent-browser/skill-data"
  if [[ -e $skill_data ]]; then
    [[ -d $skill_data ]] || die "refusing non-directory skill-data path"
    rm -rf -- "$skill_data"
  fi
  install -d -m 0755 -o "$agent_user" -g "$agent_group" -- "$skill_data"
  cp -R --preserve=mode "$source_data/." "$skill_data/"
  chown -R "$agent_user:$agent_group" -- "$skill_data"
  printf '%s\n' "$agent_browser_version" >"$scratch/skill-version"
  install -m 0644 -o "$agent_user" -g "$agent_group" -- "$scratch/skill-version" "$skill_root/version"
fi

# Rootless Quadlet, root-owned so the agent cannot widen its own mounts.
install_file "$component_dir/templates/coding/agent-coding.container.txt" \
  ".config/containers/systemd/agent-coding.container" 0644 root root
ln -sfn /dev/null "$agent_home/.config/systemd/user/opencode.service"
chown -h root:root -- "$agent_home/.config/systemd/user/opencode.service"

# Strip any ACL inherited by the rootless store before the pull unpack writes
# there; the principals script is the single owner of that cleanup.
PRINCIPALS_CONTAINER_STORE="$agent_home/.local/share/containers" \
  /var/lib/materia/scripts/principals-acl.sh

# Restore SELinux labels on the managed config/tool trees only; the rootless
# container store keeps its container_file_t labels.
if command -v restorecon >/dev/null 2>&1; then
  restorecon -RF \
    "$agent_home/.config/mise" "$agent_home/.config/systemd" \
    "$agent_home/.config/containers/systemd" "$agent_home/.config/opencode" \
    "$agent_home/.config/shell" "$agent_home/.local/bin/mise" \
    "$agent_home/.local/share/mise" "$agent_home/.agent-browser" \
    "$agent_home/.ssh" >/dev/null 2>&1 || true
fi

systemctl start "user@${agent_uid}.service"
ready=0
for _ in {1..40}; do
  if systemctl --user --machine="${agent_user}@.host" daemon-reload >/dev/null 2>&1; then
    ready=1
    break
  fi
  sleep 0.25
done
[[ $ready -eq 1 ]] || die "the $agent_user user manager did not become ready"
if ! runuser -u "$agent_user" -- env -i HOME="$agent_home" \
  XDG_RUNTIME_DIR="/run/user/$agent_uid" \
  PATH="$agent_home/.local/bin:/usr/bin:/bin" \
  podman image exists "$image" >/dev/null 2>&1; then
  runuser -u "$agent_user" -- env -i HOME="$agent_home" \
    XDG_RUNTIME_DIR="/run/user/$agent_uid" \
    PATH="$agent_home/.local/bin:/usr/bin:/bin" \
    podman pull "$image"
fi
systemctl --user --machine="${agent_user}@.host" reset-failed agent-coding.service >/dev/null 2>&1 || true
systemctl --user --machine="${agent_user}@.host" restart agent-coding.service

if systemctl cat warpgate-agent-key.service >/dev/null 2>&1; then
  systemctl --no-block start warpgate-agent-key.service >/dev/null 2>&1 || true
fi

printf 'agent-home-seed: agent home is configured under %s\n' "$agent_home"
