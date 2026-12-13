#!/usr/bin/env bats
# bats file_tags=core
# A Restic repository disk that appears after boot mounts without an operator,
# and the mechanism is the unit chain: every consumer carries Wants= and After=
# on the backend's mount unit, so systemd re-attempts a failed mount on each
# hourly/daily run. An automount at the same path would make is_mountpoint's
# field-5 check see an autofs mount while the repository is absent.
#
#   bats hosts/server/tests/restic-late-mount.bats
load ../../../tests/helpers

# shellcheck source=/dev/null
source hosts/server/scripts/restic-plane-common.sh

consumers=(
    hosts/server/units/systemd/restic-backup@.service
    hosts/server/units/systemd/restic-init.service
    hosts/server/units/systemd/restic-verify.service
)

directive_value() { # file directive
    sed -e :a -e '/\\$/N; s/\\\n/ /; ta' "$1" |
        grep -E "^$2=" | head -n1 | sed -e "s/^$2=//"
}

carries_unit() { # file directive unit
    local value
    value=$(directive_value "$1" "$2")
    [[ -n $value ]] && tr ' ' '\n' <<<"$value" | grep -qxF "$3"
}

for _backend in "${!repository_inventory[@]}"; do
    _mount=$(repository_field "$_backend" mount_unit) || continue
    [[ $_mount == - ]] && continue
    for _consumer in "${consumers[@]}"; do
        register "$_consumer Wants= $_mount ($_backend)" carries_unit "$_consumer" Wants "$_mount"
        register "$_consumer After= $_mount ($_backend)" carries_unit "$_consumer" After "$_mount"
    done
done
unset _backend _mount _consumer
