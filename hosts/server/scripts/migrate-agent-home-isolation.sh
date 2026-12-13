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

# Stop the writers before the chown, or a running Syncthing or assistant can
# create a file under the old owner between the walk and the check.
if [[ $dry_run == false ]]; then
  systemctl stop agent-local.service 2>/dev/null || true
  systemctl stop syncthing.service 2>/dev/null || true
fi

# The personal data plane belongs to the operator now that the agents are on
# their own UIDs. The services get ACLs, not the tree.
run chown -R smores:smores \
  /var/srv/files /var/srv/books /var/srv/photos /var/srv/music \
  /var/srv/email /var/srv/calendar
run chmod 0751 /var/srv
run chown smores:smores /var/srv

# The assistant state belongs to the assistant principal. The config seed
# creates its own directories as 967; this walks the tree a previous image left
# on the shared application uid.
run chown -R assistant:assistant /var/lib/state/agent/local
run chmod 0750 /var/lib/state/agent/local
# The collectors write these subtrees as uid 1000; the assistant reads them
# through the 0750 root. Put them back after the recursive chown.
for path in /var/lib/state/agent/local/watch \
  /var/lib/state/agent/local/quarantine /var/lib/state/agent/local/index; do
  [[ -e $path ]] || continue
  run chown -R 1000:1000 "$path"
  run chmod 0755 "$path"
done
if [[ -e /var/lib/state/agent/local/quarantine/firefox-sync ]]; then
  run chmod 0700 /var/lib/state/agent/local/quarantine/firefox-sync
fi
run install -d -o assistant -g smores -m 0750 /var/home/assistant

# The ACL spec is the storage-layout table's; keep the two in step.
run setfacl -R -m 'u:assistant:rX,u:core:rwX,u:smores:rwX' /var/srv/files
run setfacl -R -m 'u:assistant:rX,u:core:rX,u:smores:rX' /var/srv/books
run setfacl -R -m 'u:assistant:rX,u:core:rX,u:smores:rX' /var/srv/photos
run setfacl -R -m 'u:assistant:rX,u:core:rX,u:smores:rX' /var/srv/music
run setfacl -R -m 'u:assistant:rX,u:core:rwX,u:smores:rwX' /var/srv/email
run setfacl -R -m 'u:assistant:rX,u:core:rwX,u:smores:rwX' /var/srv/calendar
run setfacl -R -m 'u:assistant:rwX,u:core:rwX,u:smores:rwX' /var/srv/files/todos
run setfacl -R -m 'u:assistant:rwX,u:core:rwX,u:smores:rwX' /var/srv/files/notes
run setfacl -R -m 'u:assistant:rX' /var/lib/state/agent/feeds

# Defaults keep a file Syncthing or the assistant creates readable by the other
# principals without a second pass.
for path in /var/srv/files /var/srv/books /var/srv/photos /var/srv/music \
  /var/srv/email /var/srv/calendar; do
  case $path in
    */files) acl='u:assistant:rX,u:core:rwX,u:smores:rwX' ;;
    */email | */calendar) acl='u:assistant:rX,u:core:rwX,u:smores:rwX' ;;
    *) acl='u:assistant:rX,u:core:rX,u:smores:rX' ;;
  esac
  run setfacl -R -d -m "$acl" "$path"
done
run setfacl -R -d -m 'u:assistant:rwX,u:core:rwX,u:smores:rwX' /var/srv/files/todos
run setfacl -R -d -m 'u:assistant:rwX,u:core:rwX,u:smores:rwX' /var/srv/files/notes
run setfacl -R -d -m 'u:assistant:rX' /var/lib/state/agent/feeds

if [[ $dry_run == false ]]; then
  systemctl start syncthing.service 2>/dev/null || true
  systemctl start agent-local.service 2>/dev/null || true
fi

echo "migrate-agent-home-isolation: /srv belongs to smores; assistant state belongs to assistant"
