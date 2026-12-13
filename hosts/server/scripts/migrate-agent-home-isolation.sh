#!/usr/bin/env bash
# Move the personal data plane back to smores and the assistant state to the
# assistant user. Run once, as root, on smortress, after the image carries the
# `assistant` sysusers entry and before the assistant's next boot.
#
# The storage layout owns the dataset-root ownership and the ACL spec
# (hosts/server/scripts/storage-layout.sh); this script is the one-time
# recursive chown the layout does not do: it walks the existing trees and then
# applies the same ACLs so a host that is not rebooting is correct immediately.
#
# `--dry-run` prints the plan and changes nothing.
set -euo pipefail

dry_run=false
case ${1:-} in
  --dry-run) dry_run=true ;;
  '') ;;
  *)
    printf 'usage: %s [--dry-run]\n' "$0" >&2
    exit 2
    ;;
esac

die() {
  echo "migrate-agent-home-isolation: $*" >&2
  exit 1
}
[[ $(id -u) -eq 0 ]] || die "run as root"

run() {
  if [[ $dry_run == true ]]; then
    printf 'would:'
    printf ' %q' "$@"
    printf '\n'
  else
    "$@"
  fi
}

getent passwd assistant >/dev/null || die "no assistant user; apply the image's sysusers first"
getent passwd smores >/dev/null || die "no smores user"
getent passwd agent >/dev/null || die "no agent user"
[[ ! -L /var/lib/state/agent/local ]] || die "state root is a symlink"
[[ ! -L /var/home/assistant ]] || die "assistant home is a symlink"

# Stop the writers before the chown, or a running Syncthing or assistant can
# create a file under the old owner between the walk and the check.
if [[ $dry_run == false ]]; then
  systemctl stop agent-local.service 2>/dev/null || true
  systemctl stop syncthing.service 2>/dev/null || true
  systemctl stop immich-server.service opdshelf.service 2>/dev/null || true
  systemctl stop agent-mail-stream.service 2>/dev/null || true
  systemctl stop source-watch.service 2>/dev/null || true
  systemctl stop github-capture.timer github-capture.service 2>/dev/null || true
  systemctl stop agent-collect-calendar.timer agent-collect-finance.timer \
    agent-collect-sync.timer 2>/dev/null || true
  systemctl stop state-snapshot.timer home-state-snapshot.timer 2>/dev/null || true
  for unit in $(systemctl list-units --type=service --all --no-legend 2>/dev/null |
    awk '$1 ~ /^agent-collect@/ {print $1}'); do
    systemctl stop "$unit" 2>/dev/null || true
  done
fi

# The personal data plane belongs to the operator now that the agents are on
# their own UIDs. The services get ACLs, not the tree.
run chown -R -h smores:smores \
  /var/srv/files /var/srv/books /var/srv/photos /var/srv/music \
  /var/srv/email /var/srv/calendar
run chmod 0751 /var/srv
run chown smores:smores /var/srv

# The assistant state belongs to the assistant principal. The config seed
# creates its own directories as 967; this walks the tree a previous image left
# on the shared application uid.
run chown -R -h assistant:assistant /var/lib/state/agent/local
run chmod 0750 /var/lib/state/agent/local
# The collectors write these subtrees as uid 1000; the assistant reads them
# through the 0750 root. Put them back after the recursive chown.
for path in /var/lib/state/agent/local/watch \
  /var/lib/state/agent/local/quarantine /var/lib/state/agent/local/index; do
  [[ ! -L $path ]] || die "state path is a symlink: $path"
  [[ -e $path ]] || continue
  run chown -R -h 1000:1000 "$path"
  run chmod 0755 "$path"
done
if [[ -L /var/lib/state/agent/local/quarantine/firefox-sync ]]; then
  die "firefox-sync is a symlink"
fi
if [[ -e /var/lib/state/agent/local/quarantine/firefox-sync ]]; then
  run chmod 0700 /var/lib/state/agent/local/quarantine/firefox-sync
fi
run install -d -o assistant -g smores -m 0750 /var/home/assistant

# The ACL spec is the storage-layout table's; keep the two in step.
run setfacl -R -P -m 'u:assistant:rX,u:core:rwX,u:smores:rwX' /var/srv/files
run setfacl -R -P -m 'u:assistant:rX,u:core:rwX,u:smores:rX' /var/srv/books
run setfacl -R -P -m 'u:assistant:rX,u:core:rwX,u:smores:rX' /var/srv/photos
run setfacl -R -P -m 'u:assistant:rX,u:core:rX,u:smores:rX' /var/srv/music
run setfacl -R -P -m 'u:assistant:rX,u:core:rwX,u:smores:rwX' /var/srv/email
run setfacl -R -P -m 'u:assistant:rX,u:core:rwX,u:smores:rwX' /var/srv/calendar
run setfacl -R -P -m 'u:assistant:rwX,u:core:rwX,u:smores:rwX' /var/srv/files/todos
run setfacl -R -P -m 'u:assistant:rwX,u:core:rwX,u:smores:rwX' /var/srv/files/notes
run setfacl -R -P -m 'u:assistant:rX' /var/lib/state/agent/feeds

# Defaults keep a file Syncthing or the assistant creates readable by the other
# principals without a second pass.
for path in /var/srv/files /var/srv/books /var/srv/photos /var/srv/music \
  /var/srv/email /var/srv/calendar; do
  case $path in
    */files) acl='u:assistant:rX,u:core:rwX,u:smores:rwX' ;;
    */books | */photos) acl='u:assistant:rX,u:core:rwX,u:smores:rX' ;;
    */email | */calendar) acl='u:assistant:rX,u:core:rwX,u:smores:rwX' ;;
    *) acl='u:assistant:rX,u:core:rX,u:smores:rX' ;;
  esac
  run setfacl -R -P -d -m "$acl" "$path"
done
run setfacl -R -P -d -m 'u:assistant:rwX,u:core:rwX,u:smores:rwX' /var/srv/files/todos
run setfacl -R -P -d -m 'u:assistant:rwX,u:core:rwX,u:smores:rwX' /var/srv/files/notes
run setfacl -R -P -d -m 'u:assistant:rX' /var/lib/state/agent/feeds

if [[ $dry_run == false ]]; then
  systemctl start syncthing.service 2>/dev/null || true
  systemctl start agent-local.service 2>/dev/null || true
  systemctl start immich-server.service opdshelf.service 2>/dev/null || true
  systemctl start github-capture.timer 2>/dev/null || true
  systemctl start agent-collect-calendar.timer agent-collect-finance.timer \
    agent-collect-sync.timer 2>/dev/null || true
  systemctl start state-snapshot.timer home-state-snapshot.timer 2>/dev/null || true
fi

echo "migrate-agent-home-isolation: /srv belongs to smores; assistant state belongs to assistant"
