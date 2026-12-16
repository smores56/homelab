#!/usr/bin/env bats
# bats file_tags=core
# The finance projection, the calendar pass, the bridge and the mail stream:
# the collectors whose passes feed the personal index.
#
# One file of the suite that was tests/core/app-quadlets.bats, split so bats can
# run the sections as parallel files (a file is one job). The tables, the
# file-scope sources and every checker more than one section calls are in
# hosts/server/tests/app-quadlets-lib.bash; the checkers only this file uses stay here.
#
#   bats hosts/server/tests/app-quadlets-collections.bats
load ../../../tests/helpers
load ./app-quadlets-lib

setup_file() { aq_setup_file; }
setup() { aq_setup; }

# 8.1. The finance collector's second stage: the hledger projection. It is derived
#     state, so it reads the feed read-only and writes one directory under the
#     personal index -- the same directory the seed unit creates at uid 1000.
#
# The three collectors are standalone services in the agent component now; the
# finance pass has both its collection and derived projection stages in one
# oneshot service. The view that used to sit between them is gone (SDLC #1208).
readonly finance_frag=apps/materia/components/agent/agent-collect-finance.service

@test "the finance instance is collect then project" {
  # Two stages: the pull, which writes the feed (SDLC #1208), and the derived
  # journal. `Type=oneshot` runs them in order, so the journal is rendered from
  # the feed the pull just committed.
  assert_equal "$(grep -cE '^ExecStart(Pre)?=' "$finance_frag")" 2
  assert_equal "$(sed -n 's/^[[:space:]]*-m \(data_plane[a-z._]*\).*/\1/p' "$finance_frag" | paste -sd' ')" \
    'data_plane.collectors.raw data_plane.derived.hledger'
}

@test "the finance instance writes the feed and projects it into the personal index" {
  grep -qF -- '--feed /feeds/finance' "$finance_frag" &&
    grep -qF -- '--volume /var/lib/state/agent/feeds:/feeds:ro' "$finance_frag" &&
    grep -qF -- '--volume /var/lib/state/agent/local/index:/index:z' "$finance_frag" &&
    grep -qF -- '--out /index/hledger/finance.journal' "$finance_frag"
}

@test "the finance instance holds its credential in one stage only" {
  assert_equal "$(grep -cF -- '--secret' "$finance_frag")" 1
  grep -qF -- '--secret materia-simplefin-access-url,type=mount,target=/run/secrets/simplefin-access-url,uid=1000,gid=1000,mode=0400' "$finance_frag"
}

# 8a. The calendar pass: one stage that reads the provider over CalDAV and writes
#     the feed itself. The exporter stage, the sealed session it needed and the
#     entity directory it left behind are gone with the client they belonged to
#     (SDLC #1316): the pages are the provider's own `.ics` bytes, so the pass that
#     reads them is the pass that commits them, and the credential is a Podman
#     secret rather than a session on a volume.
readonly calendar_frag=apps/materia/components/agent/agent-collect-calendar.service
readonly calendar_timer=apps/materia/components/agent/agent-collect-calendar.timer

@test "apps/materia/components/agent/agent-collect-calendar.service exists" {
  [[ -f $calendar_frag ]]
}

@test "the calendar instance is a single stage, and writes the feed" {
  # One stage: the pass it names is the whole run and no earlier stage can fail
  # into a half-written feed.
  assert_equal "$(grep -cE '^ExecStart(Pre)?=' "$calendar_frag")" 1
  grep -qxF 'Environment="AGENT_COLLECT_ARGS=thundermail --url https://mail.thundermail.com/dav/cal/ --user smores@thundermail.com --key-file /run/secrets/agent-thundermail-app-password --feed /feeds/calendar --pages /pages"' \
    "$calendar_frag"
}

@test "the calendar instance reaches only the collector network" {
  # CalDAV over the provider is the pass's one address: the stage takes the
  # collectors' network from the environment and names no other.
  grep -qxF 'Environment=AGENT_COLLECT_NETWORK=systemd-agent-collect' "$calendar_frag"
  assert_equal "$(grep -cE -- '^[[:space:]]*--network \$AGENT_COLLECT_NETWORK([[:space:]]|$)' "$calendar_frag")" 1
  run grep -qF -- '--network systemd-agent-ffs' "$calendar_frag"
  assert_failure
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
  grep -qF -- '--secret materia-agent-thundermail-app-password,type=mount,target=/run/secrets/agent-thundermail-app-password,uid=1000,gid=1000,mode=0400' "$calendar_frag"
  grep -qF -- '--tmpfs /run/secrets:rw,nosuid,nodev,mode=0755' "$calendar_frag"
  grep -qF -- '--key-file /run/secrets/agent-thundermail-app-password' "$calendar_frag"
}

@test "the calendar pass reads no staged export and waits for no seal" {
  # The provider is the source. There is no exporter image to run and no session
  # to seal, so there is nothing a run could be skipped for want of: a pass that
  # cannot reach the provider fails loudly on the request instead, which is the
  # honest report, and no mount of a dump directory survives.
  assert_equal "$(grep -cE '^ConditionPathExists=' "$calendar_frag")" 0
  run grep -qiE -- 'session\.gpg|/entities|quarantine' "$calendar_frag"
  assert_failure
}

@test "apps/materia/components/agent/agent-collect-calendar.timer runs the calendar pass" {
  assert_equal "$(sed -n 's/^Unit=//p' "$calendar_timer")" "agent-collect-calendar.service"
}

@test "apps/materia/components/agent/agent-collect-calendar.timer closes a missed run on the next boot" {
  grep -qxF 'Persistent=true' "$calendar_timer"
}

# 8c. The mail stream collector: the one process that reads the provider's
#     mailbox. It is a long-running service, not a timer, and it holds no
#     provider session -- one app password over IMAPS, verified by name.
readonly stream=apps/materia/components/agent/agent-mail-stream.service

@test "apps/materia/components/agent/agent-mail-stream.service exists" {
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
  grep -qF -- '--volume /var/lib/state/agent/feeds:/feeds:z' "$stream" &&
    ! grep -rqF --exclude-dir=tests 'publish_mail' infra/lib/python/data_plane/
}

@test "the mail stream dials the provider's IMAPS host" {
  grep -qF -- '--host mail.thundermail.com --port 993 --user smores@thundermail.com' "$stream"
}

@test "the mail stream mounts only the shared app-password secret" {
  grep -qF -- '--secret materia-agent-thundermail-app-password,type=mount,target=/run/secrets/agent-thundermail-app-password,uid=1000,gid=1000,mode=0400' "$stream" &&
    grep -qF -- '--password-file /run/secrets/agent-thundermail-app-password' "$stream"
}

@test "the mail stream waits on no certificate condition" {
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

# The collector plane is a Materia component: Materia installs the units itself,
# so neither the image nor the extension payload carries them any more.
@test "the mail stream is a Materia component unit" {
  run grep -qF 'agent-mail-stream.service' hosts/server/Containerfile
  assert_failure
  run grep -qF 'agent-mail-stream.service' hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
  assert_failure
  run grep -qF 'agent-mail-stream.service' hosts/server/sysext/payload.tsv
  assert_failure
  grep -qF 'Service = "agent-mail-stream.service"' apps/materia/components/agent/MANIFEST.toml
  awk '/Service = "agent-mail-stream.service"/{f=1} f && /Type = "unit"/{ok=1} END{exit !ok}' \
    apps/materia/components/agent/MANIFEST.toml
  grep -qxF 'WantedBy=multi-user.target' "$stream"
}

@test "the sync timer is a Materia component unit" {
  grep -qF 'Service = "agent-collect-sync.timer"' apps/materia/components/agent/MANIFEST.toml
  grep -qxF 'WantedBy=timers.target' apps/materia/components/agent/agent-collect-sync.timer
  run grep -qF 'agent-collect-sync.timer' hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
  assert_failure
  run grep -qF 'agent-collect-sync.timer' hosts/server/sysext/payload.tsv
  assert_failure
}
