#!/bin/sh
# Rootful agent entrypoint for the upstream Wolfi base. The container starts
# directly from cgr.dev/chainguard/wolfi-base; this read-only Materia script
# links the shared read-only config into the per-agent state home, installs the
# small base toolset and pinned mise/OpenCode into that state tree through the
# egress proxy, and execs OpenCode. The agent's password arrives as a Podman
# environment secret, never as a file or argv value, and OpenCode strips it from
# the environment seen by spawned tools.
set -eu
umask 077

state=${HOME:?HOME must name the agent state directory}
config_dir=${AGENT_CONFIG_DIR:-/opt/agent-config}
mise_version=2026.12.14
mise_sha256=84f22ab67d913ff12e98d6275c0a5aa4d11bcfa6cd2e55deda364982575c336a
opencode_version=2.6.6
agent_browser_version=0.45.0
agent_browser_sha256=5eff2baaabb337ec728e4571ccfb228ad1fb6babce529fcaf7a6062fcdec6087
todo_version=2.14.0
todo_tarball_sha256=71a703ecbf79a163f1aa9b831e7ea0e6036cdbb06fdfc6b5c3502b627efb873d
todo_sha256=f19f37d94cacede0461ec59dbad6f2023d8e151af1cfaa07cc7f138d1d88e82c

[ -d "$state" ] || {
  printf 'agent-entrypoint: state directory is missing: %s\n' "$state" >&2
  exit 1
}
mkdir -p "$state/.local/bin" "$state/.local/share/mise" "$state/.cache/mise" \
  "$state/.local/state/mise" "$state/.config/opencode" \
  "$state/.config/shell/opencode" "$state/.config/mise" \
  "$state/.config/todo" "$state/.ssh" "$state/workspace"
rm -f -- "$state/.config/opencode/service.json"

link_readonly() {
  source=$1 destination=$2
  [ -e "$source" ] || return 0
  rm -rf -- "$destination"
  ln -s -- "$source" "$destination"
}
link_readonly "$config_dir/opencode.json" "$state/.config/opencode/opencode.json"
link_readonly "$config_dir/AGENTS.md" "$state/.config/opencode/AGENTS.md"
link_readonly "$config_dir/plugins" "$state/.config/opencode/plugins"
link_readonly "$config_dir/shell/opencode/bash" "$state/.config/shell/opencode/bash"
link_readonly "$config_dir/mise-agent.toml" "$state/.config/mise/config.toml"
if [ -n "${AGENT_SSH_CONFIG:-}" ]; then
  link_readonly "$AGENT_SSH_CONFIG" "$state/.ssh/config"
fi
if [ -r "$config_dir/todo.conf" ]; then
  link_readonly "$config_dir/todo.conf" "$state/.config/todo/config"
fi

# Wolfi base has apk, a POSIX shell and CA certificates but no HTTPS client,
# bash or git. Install those into the state-local tool root once through the
# egress proxy; the cache is excluded from backups and rebuilt after restore.
tools_root=$state/.cache/agent-tools
tools_lib=$tools_root/lib:$tools_root/usr/lib
curl_bin=$tools_root/usr/bin/curl
if [ ! -x "$curl_bin" ]; then
  rm -rf -- "$tools_root"
  mkdir -p "$tools_root/etc/apk"
  if [ -r /etc/apk/arch ]; then
    cp /etc/apk/arch "$tools_root/etc/apk/arch"
  else
    uname -m >"$tools_root/etc/apk/arch"
  fi
  if ! apk --root "$tools_root" --initdb --no-chown --no-scripts --no-cache \
    --keys-dir /etc/apk/keys --repositories-file /etc/apk/repositories \
    add curl bash git openssh-client ripgrep jq >"$state/.cache/agent-apk.log" 2>&1; then
    cat "$state/.cache/agent-apk.log" >&2
    printf 'agent-entrypoint: apk bootstrap failed\n' >&2
    exit 1
  fi
fi
[ -x "$curl_bin" ] || {
  printf 'agent-entrypoint: curl bootstrap did not produce %s\n' "$curl_bin" >&2
  exit 1
}

write_wrapper() { # name relative-path
  wrapper=$state/.local/bin/$1
  {
    printf '%s\n' '#!/bin/sh'
    printf 'LD_LIBRARY_PATH=%s exec %s/%s "$@"\n' "$tools_lib" "$tools_root" "$2"
  } >"$wrapper"
  chmod 0755 "$wrapper"
}
for spec in "bash usr/bin/bash" "ssh usr/bin/ssh" "curl usr/bin/curl" \
  "rg usr/bin/rg" "jq usr/bin/jq"; do
  # shellcheck disable=SC2086
  write_wrapper $spec
done
cat >"$state/.local/bin/git" <<EOF
#!/bin/sh
export LD_LIBRARY_PATH=$tools_lib
export GIT_EXEC_PATH=$tools_root/usr/libexec/git-core
export GIT_TEMPLATE_DIR=$tools_root/usr/share/git-core/templates
exec $tools_root/usr/bin/git "\$@"
EOF
chmod 0755 "$state/.local/bin/git"

fetch() {
  LD_LIBRARY_PATH="$tools_lib" CURL_CA_BUNDLE=/etc/ssl/certs/ca-certificates.crt \
    "$curl_bin" "$@"
}

# The assistant's todo.txt interface is a pinned upstream shell program, like
# mise/OpenCode, installed into the same per-agent state tree. Coding agents do
# not mount the todo config, so only the assistant bootstraps it.
if [ -r "$config_dir/todo.conf" ]; then
  todo_dir=$state/.local/share/todo
  todo_sh=$todo_dir/todo.sh
  if [ ! -f "$todo_sh" ] || [ "$(sha256sum "$todo_sh" | awk '{print $1}')" != "$todo_sha256" ]; then
    mkdir -p "$state/.cache/agent-bootstrap"
    scratch=$(mktemp -d "$state/.cache/agent-bootstrap/todo.XXXXXX")
    fetch -fsSL --proto '=https' --tlsv1.2 \
      "https://github.com/todotxt/todo.txt-cli/releases/download/v${todo_version}/todo.txt_cli-${todo_version}.tar.gz" \
      -o "$scratch/todo.tgz"
    printf '%s  %s\n' "$todo_tarball_sha256" "$scratch/todo.tgz" | sha256sum -c - >/dev/null
    mkdir -p "$todo_dir"
    tar -xzf "$scratch/todo.tgz" -C "$scratch" "todo.txt_cli-${todo_version}/todo.sh"
    install -m 0755 -- "$scratch/todo.txt_cli-${todo_version}/todo.sh" "$todo_sh"
    printf '%s  %s\n' "$todo_sha256" "$todo_sh" | sha256sum -c - >/dev/null
    rm -rf -- "$scratch"
  fi
  cat >"$state/.local/bin/todo" <<EOF
#!/bin/sh
set -eu
exec 9>"$state/.cache/todo.lock"
flock -x 9
exec "$state/.local/bin/bash" "$state/.local/share/todo/todo.sh" -d "$state/.config/todo/config" "\$@"
EOF
  chmod 0755 "$state/.local/bin/todo"
fi

mise_bin=$state/.local/bin/mise
if [ ! -x "$mise_bin" ] || [ "$(sha256sum "$mise_bin" | awk '{print $1}')" != "$mise_sha256" ]; then
  mkdir -p "$state/.cache/agent-bootstrap"
  scratch=$(mktemp -d "$state/.cache/agent-bootstrap/mise.XXXXXX")
  fetch -fsSL --proto '=https' --tlsv1.2 \
    "https://github.com/jdx/mise/releases/download/v${mise_version}/mise-v${mise_version}-linux-x64" \
    -o "$scratch/mise"
  printf '%s  %s\n' "$mise_sha256" "$scratch/mise" | sha256sum -c - >/dev/null
  install -m 0755 -- "$scratch/mise" "$mise_bin"
  rm -rf -- "$scratch"
fi

opencode_bin=$state/.local/share/mise/installs/github-sst-opencode/$opencode_version/opencode
browser_bin=$state/.local/share/mise/installs/github-vercel-labs-agent-browser/$agent_browser_version/agent-browser
if [ ! -x "$opencode_bin" ] || [ ! -x "$browser_bin" ]; then
  env -i HOME="$state" LOGNAME=agent USER=agent \
    PATH="$state/.local/bin:$state/.local/share/mise/shims:/usr/local/bin:/usr/bin:/bin" \
    MISE_CONFIG_DIR="$state/.config/mise" MISE_DATA_DIR="$state/.local/share/mise" \
    MISE_CACHE_DIR="$state/.cache/mise" MISE_STATE_DIR="$state/.local/state/mise" \
    MISE_TRUSTED_CONFIG_PATHS="$state/.config/mise" MISE_YES=1 \
    HTTPS_PROXY="${HTTPS_PROXY:-}" https_proxy="${https_proxy:-${HTTPS_PROXY:-}}" \
    HTTP_PROXY="${HTTP_PROXY:-}" http_proxy="${http_proxy:-${HTTP_PROXY:-}}" \
    NO_PROXY="${NO_PROXY:-}" no_proxy="${no_proxy:-${NO_PROXY:-}}" \
    SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt \
    "$mise_bin" -C "$state" install --yes
fi
[ -x "$opencode_bin" ] || {
  printf 'agent-entrypoint: mise did not install OpenCode\n' >&2
  exit 1
}
[ -x "$browser_bin" ] || {
  printf 'agent-entrypoint: mise did not install agent-browser\n' >&2
  exit 1
}
printf '%s  %s\n' "$agent_browser_sha256" "$browser_bin" | sha256sum -c - >/dev/null
ln -sfn "../share/mise/installs/github-sst-opencode/$opencode_version/opencode" "$state/.local/bin/opencode"
ln -sfn "../share/mise/installs/github-vercel-labs-agent-browser/$agent_browser_version/agent-browser" "$state/.local/bin/agent-browser"

export PATH="$state/.local/bin:$state/.local/share/mise/shims:$PATH"
export SHELL="$state/.local/bin/bash"
exec "$state/.local/bin/opencode" "$@"
