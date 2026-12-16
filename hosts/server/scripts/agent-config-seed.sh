#!/usr/bin/env bash
# Seed the personal assistant's state dataset before its server starts. Run by
# agent-config.service; never on its own.
#
# For the personal deployment (personal -> local) this does three things:
#
#   1. installs the image's OpenCode config template and AGENTS.md as root-owned
#      0444 on every boot. The host template is the edit path; the assistant
#      can read them; a session edit is replaced at boot;
#   2. writes ~/.config/opencode/service.json at every boot with the port, the
#      OpenCode server password and SHELL. The password comes from the
#      `agent-ui-assistant-password` Podman secret mounted at
#      /run/secrets/agent-ui-assistant-password, and it never appears in this
#      script's argv, in an environment variable of a child process, or in a log
#      line: it is passed to the renderer on file descriptor 3, which no process
#      table shows, and the renderer writes the file directly;
#   3. creates the workspace, the OpenCode state directories and the collector
#      directories the data plane reads.
set -euo pipefail

secrets_dir=${SMORTRESS_AGENT_SECRETS_DIR:-/run/secrets}
template_dir=${SMORTRESS_AGENT_TEMPLATE_DIR:-/usr/share/homelab/agent}
agent_root=${SMORTRESS_AGENT_ROOT:-/var/lib/state/agent}

die() {
  echo "agent-config-seed: $*" >&2
  exit 1
}

# render_service SERVICE_JSON SECRET_FILE < password
# The OpenCode server started with `serve --service` reads its port, password
# and environment from this file. The password is the one field the image owns
# at every boot; the rest is the OpenCode defaults plus the shell the tools get.
# Atomic replace, so a crash cannot leave a half-written service config the next
# boot would fail to read.
render_service() {
  python3 - "$1" 3<"$2" <<'PY'
import json
import os
import sys
import tempfile

port = 49376
secret = os.read(3, 1 << 20).decode("utf-8").rstrip("\n")
if not secret:
    raise SystemExit("agent-config-seed: the OpenCode password is empty")

service = {
    "port": port,
    "password": secret,
    "env": {"SHELL": "/bin/bash"},
}

directory = os.path.dirname(sys.argv[1])
fd, scratch = tempfile.mkstemp(dir=directory, prefix=".service.", text=True)
try:
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(service, handle, indent=2)
        handle.write("\n")
    os.replace(scratch, sys.argv[1])
except BaseException:
    os.unlink(scratch)
    raise
PY
}

state=local
home=$agent_root/$state
config_dir=$home/.config/opencode
service=$config_dir/service.json
password=$secrets_dir/agent-ui-assistant-password

# A missing dataset means zfs-ready@state.service did not run, and the copy
# would land on the root filesystem: an assistant that starts against an empty
# home that looks configured.
[[ -d $home ]] || die "$home is missing; zfs-ready@state.service did not run"
[[ -s $template_dir/opencode.json ]] || die "the image has no OpenCode config template"
[[ -s $template_dir/AGENTS.md ]] || die "the image has no assistant instructions"
[[ -s $password ]] || die "$password is missing; the agent-ui-assistant-password Podman secret is not mounted"

# The assistant's own principal, not the shared application uid 1000. The
# .config parent is the assistant's too: a restored tree can carry 1000 there
# and leave the server unable to reach its own config.
install -d -o 967 -g 967 -m 0750 "$home/.config"
install -d -o 967 -g 967 -m 0750 "$config_dir"
install -d -o 967 -g 967 -m 0750 "$home/.local/state/opencode"
install -d -o 967 -g 967 -m 0750 "$home/workspace"
# The entrypoint picks current, then last-good, then its own bootstrap; the updater
# writes both trees here.
install -d -o 967 -g 967 -m 0750 "$home/opencode/bin"

# A restored state dataset can carry the shared application uid. The assistant
# owns these trees, so the contents follow the principal before the server
# starts; the seed's install lines above only own the directories.
for dir in "$home/.local" "$home/workspace" "$home/opencode"; do
  [[ -e $dir ]] || continue
  chown -R 967:967 "$dir"
done

install -m 0444 -o root -g root "$template_dir/opencode.json" "$config_dir/opencode.json"
install -m 0444 -o root -g root "$template_dir/AGENTS.md" "$config_dir/AGENTS.md"
render_service "$service" "$password"
# The service file holds the server password, so only its owner reads it. The
# assistant owns the dataset and therefore the file.
chown 967:967 "$service"
chmod 0600 "$service"
echo "agent-config-seed: $state assistant config seeded (OpenCode password refreshed)"

# The retired gateway kept a key and a UI password in these two files. Neither
# is read now, and leaving credentials in a restorable dataset is the leak this
# cutover closes.
rm -f "$home/.env" "$home/webui.env"

# The source watcher's feed (SDLC #995): the one file the assistant reads to
# learn that a tree changed. Created here because the watcher unit runs with
# ProtectSystem=strict and a directory Podman or systemd has to create would
# land root-owned inside the assistant's dataset. The feed is collector-owned
# (uid 1000) and world-readable inside the 0750 assistant root; the assistant
# can read it and the coding agent cannot traverse the root.
#
# `sources/` is not created: nothing publishes a view into it any more -- the
# mail stream (SDLC #1209) and the finance, browsing and calendar collectors write
# their feeds under /var/lib/state/agent/feeds -- and the watcher no longer watches
# it. A feed's own `state.json` is its change channel (design #1204,
# docs/agent-data-plane.md).
install -d -o 1000 -g 1000 -m 0755 "$home/watch"
# The collectors' quarantine and the derived index: every raw collector is
# personal.
install -d -o 1000 -g 1000 -m 0755 "$home/quarantine"
install -d -o 1000 -g 1000 -m 0755 "$home/index" "$home/index/hledger"
# The projection's account mapping belongs to the operator, so it is seeded
# once and never rewritten: `cp -n` leaves an edited copy alone at every boot,
# and `{}` means every account renders as `assets:unknown:<id>` until someone
# maps it. The unit always has a file to read, which is the point.
cp -n "$template_dir/hledger-accounts.json" "$home/index/hledger/accounts.json"
chown 1000:1000 "$home/index/hledger/accounts.json"
# The Sync reader's session and the document it stages beside it. 0700
# because a copy of the session is a copy of the account's login; the
# document is replaced on every pass and shares the directory so one mount
# carries both (agent-collect@sync.service.d/10-collect.conf).
install -d -o 1000 -g 1000 -m 0700 "$home/quarantine/firefox-sync"

echo "agent-config-seed: $state is seeded (config, workspace, watch, quarantine, index)"
