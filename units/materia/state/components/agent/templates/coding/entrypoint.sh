#!/bin/sh
# Rootful coding-agent entrypoint: link the shared read-only config mounted
# from Materia, render the minimal runtime service.json from the mounted Podman
# secret, install the mise-managed toolset into this container's state volume,
# and exec OpenCode. Only state, sessions and Documents are writable.
set -eu
umask 077

state=${HOME:?HOME must name the coding state directory}
config_dir=${AGENT_CODING_CONFIG_DIR:-/opt/agent-config}
mise_version=2026.12.14
mise_sha256=84f22ab67d913ff12e98d6275c0a5aa4d11bcfa6cd2e55deda364982575c336a
opencode_version=2.6.6
agent_browser_version=0.45.0
agent_browser_sha256=5eff2baaabb337ec728e4571ccfb228ad1fb6babce529fcaf7a6062fcdec6087
secret_file=${AGENT_CODING_PASSWORD_FILE:-/run/secrets/agent-coding-password}

[ -d "$state" ] || {
  printf 'agent-coding-entrypoint: state directory is missing: %s\n' "$state" >&2
  exit 1
}
mkdir -p "$state/.local/bin" "$state/.local/share/mise" "$state/.cache/mise" \
  "$state/.local/state/mise" "$state/.config/opencode" \
  "$state/.config/shell/opencode" "$state/.config/mise" "$state/.ssh" \
  "$state/workspace"

# Shared config is mounted read-only from the Materia component. Replace any
# seed copy with a symlink so there is no writable shadow of the reviewed file.
link_readonly() {
  source=$1 destination=$2
  rm -rf -- "$destination"
  ln -s -- "$source" "$destination"
}
link_readonly "$config_dir/opencode.json" "$state/.config/opencode/opencode.json"
link_readonly "$config_dir/AGENTS.md" "$state/.config/opencode/AGENTS.md"
link_readonly "$config_dir/plugins" "$state/.config/opencode/plugins"
link_readonly "$config_dir/shell/opencode/bash" "$state/.config/shell/opencode/bash"
link_readonly "$config_dir/mise-agent.toml" "$state/.config/mise/config.toml"
link_readonly "$config_dir/ssh-config.txt" "$state/.ssh/config"

# The password stays in the mounted secret file and the service.json file;
# it is never passed to a command line or printed.
if [ ! -s "$secret_file" ]; then
  printf 'agent-coding-entrypoint: password secret is missing or empty\n' >&2
  exit 1
fi
python3 - "$secret_file" "$state/.config/opencode/service.json" <<'PY'
import json, os, sys
secret_path, output = sys.argv[1], sys.argv[2]
with open(secret_path, "rb") as handle:
    password = handle.read(1 << 20).decode("utf-8").rstrip("\n")
if not password:
    raise SystemExit("agent-coding-entrypoint: password secret is empty")
tmp = output + ".tmp"
with open(tmp, "w", encoding="utf-8") as handle:
    json.dump({"port": 49374, "password": password, "env": {"SHELL": "/bin/bash"}}, handle, indent=2)
    handle.write("\n")
os.chmod(tmp, 0o600)
os.replace(tmp, output)
PY

mise_bin=$state/.local/bin/mise
if [ ! -x "$mise_bin" ] || [ "$(sha256sum "$mise_bin" | awk '{print $1}')" != "$mise_sha256" ]; then
  scratch=$(mktemp -d /tmp/agent-coding-entrypoint.XXXXXX)
  trap 'rm -rf -- "$scratch"' EXIT HUP INT TERM
  curl -fsSL --proto '=https' --tlsv1.2 \
    "https://github.com/jdx/mise/releases/download/v${mise_version}/mise-v${mise_version}-linux-x64" \
    -o "$scratch/mise"
  printf '%s  %s\n' "$mise_sha256" "$scratch/mise" | sha256sum -c - >/dev/null
  install -m 0755 -- "$scratch/mise" "$mise_bin"
fi

opencode_bin=$state/.local/share/mise/installs/github-sst-opencode/$opencode_version/opencode
browser_bin=$state/.local/share/mise/installs/github-vercel-labs-agent-browser/$agent_browser_version/agent-browser
if [ ! -x "$opencode_bin" ] || [ ! -x "$browser_bin" ]; then
  env -i HOME="$state" LOGNAME=agent-coding USER=agent-coding \
    PATH="$state/.local/bin:/usr/local/bin:/usr/bin:/bin" \
    MISE_CONFIG_DIR="$state/.config/mise" MISE_DATA_DIR="$state/.local/share/mise" \
    MISE_CACHE_DIR="$state/.cache/mise" MISE_STATE_DIR="$state/.local/state/mise" \
    MISE_TRUSTED_CONFIG_PATHS="$state/.config/mise" MISE_YES=1 \
    "$mise_bin" -C "$state" install --yes
fi
[ -x "$opencode_bin" ] || {
  printf 'agent-coding-entrypoint: mise did not install OpenCode\n' >&2
  exit 1
}
[ -x "$browser_bin" ] || {
  printf 'agent-coding-entrypoint: mise did not install agent-browser\n' >&2
  exit 1
}
printf '%s  %s\n' "$agent_browser_sha256" "$browser_bin" | sha256sum -c - >/dev/null
ln -sfn "../share/mise/installs/github-sst-opencode/$opencode_version/opencode" "$state/.local/bin/opencode"
ln -sfn "../share/mise/installs/github-vercel-labs-agent-browser/$agent_browser_version/agent-browser" "$state/.local/bin/agent-browser"

exec "$state/.local/bin/opencode" "$@"
