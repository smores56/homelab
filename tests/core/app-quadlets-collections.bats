#!/usr/bin/env bats
# bats file_tags=core
# The finance projection, the calendar pass, the bridge and the mail stream:
# the collectors whose passes feed the personal index.
#
# One file of the suite that was tests/core/app-quadlets.bats, split so bats can
# run the sections as parallel files (a file is one job). The tables, the
# file-scope sources and every checker more than one section calls are in
# tests/core/app-quadlets-lib.bash; the checkers only this file uses stay here.
#
#   bats tests/core/app-quadlets-collections.bats
load ../helpers
load ./app-quadlets-lib

setup_file() { aq_setup_file; }
setup() { aq_setup; }

# 8.1. The finance collector's second stage: the hledger projection. It is derived
#     state, so it reads the feed read-only and writes one directory under the
#     personal index -- the same directory the seed unit creates at uid 1000.
#
# Since SDLC #1021 the collector is an instance of `agent-collect@.service`
# and the stages that only it runs live in its fragment: the pull is the
# template's single stage, and the fragment adds the projection. The view that
# used to sit between them is gone (SDLC #1208): the collection writes the feed.
readonly finance_frag=hosts/server/units/systemd/agent-collect@finance.service.d/10-collect.conf
readonly collector_template=hosts/server/units/systemd/agent-collect@.service

@test "the finance instance is collect then project" {
  # Two stages: the pull, which writes the feed (SDLC #1208), and the derived
  # journal. `Type=oneshot` runs them in order, so the journal is rendered from
  # the feed the pull just committed.
  assert_equal "$(grep -cE '^ExecStart(Pre)?=' "$finance_frag")" 1
  assert_equal "$(grep -cE '^ExecStart(Pre)?=' "$collector_template")" 1
  assert_equal "$(sed -n 's/^[[:space:]]*-m \(data_plane[a-z._]*\).*/\1/p' "$finance_frag" | paste -sd' ')" \
    'data_plane.derived.hledger'
}

@test "the finance instance writes the feed and projects it into the personal index" {
  grep -qF -- '--feed /feeds/finance' "$finance_frag" &&
    grep -qF -- '--volume /var/lib/agent/feeds:/feeds:ro' "$finance_frag" &&
    grep -qF -- '--volume /var/lib/agent/local/index:/index:z' "$finance_frag" &&
    grep -qF -- '--out /index/hledger/finance.journal' "$finance_frag"
}

@test "the finance instance holds its credential in one stage only" {
  assert_equal "$(grep -cF -- '--secret' "$collector_template" "$finance_frag" |
    awk -F: '{n += $2} END {print n}')" 1
}

# 8a. The calendar pass: one stage that reads the provider over CalDAV and writes
#     the feed itself. The exporter stage, the sealed session it needed and the
#     entity directory it left behind are gone with the client they belonged to
#     (SDLC #1316): the pages are the provider's own `.ics` bytes, so the pass that
#     reads them is the pass that commits them, and the credential is a Podman
#     secret rather than a session on a volume.
readonly calendar_frag=hosts/server/units/systemd/agent-collect@calendar.service.d/10-collect.conf
readonly calendar_timer=hosts/server/units/systemd/agent-collect-calendar.timer

@test "hosts/server/units/systemd/agent-collect@calendar.service.d/10-collect.conf exists" {
  [[ -f $calendar_frag ]]
}

@test "the calendar instance is the template's single stage, and writes the feed" {
  # One stage. A drop-in's `ExecStartPre=` runs before the template's collection
  # stage and its `ExecStart=` after it; this fragment adds neither, so the pass
  # it names is the whole run and no earlier stage can fail into a half-written
  # feed.
  assert_equal "$(grep -cE '^ExecStart(Pre)?=' "$calendar_frag")" 0
  assert_equal "$(grep -cE '^ExecStart(Pre)?=' "$collector_template")" 1
  grep -qxF 'Environment="AGENT_COLLECT_ARGS=thundermail --url https://mail.thundermail.com/dav/cal/ --user smores@thundermail.com --key-file /run/secrets/agent-thundermail-app-password --feed /feeds/calendar --pages /pages"' \
    "$calendar_frag"
}

@test "the calendar instance reaches only the collector network" {
  # CalDAV over the provider is the pass's one address: it issues PROPFIND, REPORT
  # and GET and needs no socket beyond the collectors' network. The fragment names
  # no network of its own -- the template's stage takes this one from the
  # environment, which is the only place it can be overridden.
  grep -qxF 'Environment=AGENT_COLLECT_NETWORK=systemd-agent-collect' "$calendar_frag"
  assert_equal "$(grep -cE -- '^[[:space:]]*--network ' "$calendar_frag")" 0
}

@test "the calendar instance writes the feed and no view beside a replica" {
  # The feed is the only copy: nothing here mounts the replica or a second
  # output directory, and the feed the template mounts is the target. The raw
  # dataset is the page tree the pass writes, so it is the one read-write mount
  # the fragment adds.
  grep -qF -- '--feed /feeds/calendar' "$calendar_frag"
  grep -qF -- '--pages /pages' "$calendar_frag"
  grep -qF -- '--volume /srv/calendar:/pages:z' "$calendar_frag"
  run grep -qF -- '/replica' "$calendar_frag"
  assert_failure
  run grep -qF -- 'sources/calendar' "$calendar_frag"
  assert_failure
}

@test "the calendar pass holds the app password as one mounted secret" {
  # The password is a Podman secret at uid 1000 mode 0400, shared with agent-media
  # and the mail stream by human decision (design #1316), and only this fragment
  # names it; the command only ever names the file. crun 1.31 cannot create a
  # mounted secret's mount point on a read-only rootfs (podman #30301), so the
  # directory it lands in is a tmpfs first.
  grep -qF -- '--secret agent-thundermail-app-password,type=mount,uid=1000,gid=1000,mode=0400' "$calendar_frag"
  grep -qF -- '--tmpfs /run/secrets:rw,nosuid,nodev,mode=0755' "$calendar_frag"
  grep -qF -- '--key-file /run/secrets/agent-thundermail-app-password' "$calendar_frag"
}

@test "the calendar pass reads no staged export and waits for no seal" {
  # The provider is the source. There is no exporter image to run and no session
  # to seal, so there is nothing a run could be skipped for want of: a pass that
  # cannot reach the provider fails loudly on the request instead, which is the
  # honest report, and no mount of a dump directory survives.
  assert_equal "$(grep -cE '^ConditionPathExists=' "$calendar_frag")" 0
  run grep -qiE -- 'tuta|tmail|session\.gpg|/entities|quarantine' "$calendar_frag"
  assert_failure
}

@test "hosts/server/units/systemd/agent-collect-calendar.timer runs the calendar pass" {
  assert_equal "$(sed -n 's/^Unit=//p' "$calendar_timer")" "agent-collect@calendar.service"
  # The description names the provider the pass reads, not the one it left.
  run grep -qi 'tuta' "$calendar_timer"
  assert_failure
}

@test "hosts/server/units/systemd/agent-collect-calendar.timer closes a missed run on the next boot" {
  grep -qxF 'Persistent=true' "$calendar_timer"
}

# 8b. The bridge: the provider half. It holds the Tuta session, so its volume is
#     the account, and it sits on the collectors' network rather than a
#     deployment's.
readonly bridge=hosts/server/units/quadlet/agent-tmail.container

@test "hosts/server/units/quadlet/agent-tmail.container exists" {
  [[ -f $bridge ]]
}

@test "the bridge runs a pinned image from the table" {
  # shellcheck source=/dev/null
  source scripts/quadlet-images.sh
  local image
  image=$(grep -oE '^Image=.*' "$bridge" | cut -d= -f2-)
  if ! app_image_matches "$image"; then
    printf '%s\n' "$image" >&2
    return 1
  fi
}

@test "the bridge names exactly one network" {
  assert_equal "$(grep -cE '^Network=' "$bridge")" 1
}

@test "the bridge is on the collectors' network" {
  grep -qxF 'Network=agent-collect.network' "$bridge"
}

@test "the bridge's session volume is the one dataset path" {
  grep -qxF 'Volume=/var/lib/agent/local/quarantine/tmail:/data:z' "$bridge"
}

@test "the bridge has a read-only root" {
  grep -qxF 'ReadOnly=true' "$bridge"
}

@test "the bridge runs as the uid that owns its certificate" {
  grep -qxF 'User=1000:1000' "$bridge"
}

@test "the bridge has a writable tmpfs for its runtime dir" {
  grep -qE '^Tmpfs=/tmp:' "$bridge"
}

for _flag in 'NoNewPrivileges=true' 'DropCapability=ALL'; do
  registered "the bridge sets $_flag" quadlet_sets "$bridge" "$_flag"
done
unset _flag

@test "the bridge publishes nothing" {
  ! grep -qE '^PublishPort=' "$bridge"
}

# 8c. The mail stream collector: the one process that reads the provider's
#     mailbox. It is a long-running service, not a timer, and it holds no
#     provider session -- one app password over IMAPS, verified by name.
readonly stream=hosts/server/units/systemd/agent-mail-stream.service

@test "hosts/server/units/systemd/agent-mail-stream.service exists" {
  [[ -f $stream ]]
}

# One stage: the stream that writes the feed the agent reads. A stage that named
# no network would land on podman's default with egress -- so the count is per
# container, not per file.
@test "every container the mail stream runs names exactly one network" {
  assert_equal \
    "$(grep -cE '^ExecStart=' "$stream")" \
    "$(grep -cE -- '--network ' "$stream")"
}

@test "the mail stream runs on the collectors' network" {
  grep -qE -- '--network systemd-agent-collect' "$stream"
}

@test "the mail stream commits the feed itself and has no publisher beside it" {
  # A `Type=simple` unit starts every ExecStart at once, so a publisher there
  # would run once at boot and race the first pass. The feed the stream commits
  # is what the agent reads (SDLC #1209): there is no replica and no view.
  assert_equal "$(grep -cE '^ExecStart=' "$stream")" 1
  grep -qF -- '--volume /var/lib/agent/feeds:/feeds:z' "$stream" &&
    ! grep -rqF 'publish_mail' lib/python/data_plane/
}

@test "the mail stream dials the provider's IMAPS host" {
  grep -qF -- '--host mail.thundermail.com --port 993 --user smores@thundermail.com' "$stream"
}

@test "the mail stream mounts only the shared app-password secret" {
  grep -qF -- '--secret agent-thundermail-app-password,type=mount,uid=1000,gid=1000,mode=0400' "$stream" &&
    grep -qF -- '--password-file /run/secrets/agent-thundermail-app-password' "$stream"
}

@test "the mail stream waits on no bridge unit and no certificate condition" {
  ! grep -qE '^(Requires|After)=.*agent-tmail\.service' "$stream" &&
    ! grep -qE '^ConditionPathExists=' "$stream"
}

@test "the mail stream pins no certificate" {
  ! grep -qE -- 'cert\.pem|--ca-file' "$stream"
}

@test "the mail stream never mounts a provider session volume" {
  ! grep -qE -- '--volume [^ ]*quarantine' "$stream"
}

@test "the mail stream is a supervised long-running service" {
  grep -qE '^Restart=on-failure' "$stream" && grep -qE '^Type=simple' "$stream"
}

@test "the image enables the mail stream" {
  grep -qF 'agent-mail-stream.service' hosts/server/Containerfile
}
