#!/usr/bin/env bats
# bats file_tags=core
# The collectors: one template, three drop-ins, and the timers that were already
# per collector.
#
# One file of the suite that was tests/core/app-quadlets.bats, split so bats can
# run the sections as parallel files (a file is one job). The tables, the
# file-scope sources and every checker more than one section calls are in
# hosts/server/tests/app-quadlets-lib.bash; the checkers only this file uses stay here.
#
# SDLC #1021 collapsed thirteen units into `agent-collect@.service` and
# `agent-collect@<name>.service.d/`. The suite changed with it and stayed
# a parity claim: the same collectors, on the same schedules, with the same
# budgets, sources, addresses, credentials and subcommands. SDLC #1212 deleted the
# four that walked a local tree -- notes, tasks, photos and music -- because the
# trees they copied are mounted where they already live; the tables below are the
# three API collectors that are left, and the last two tests are the tripwire
# against the deleted set returning. What it asserts about
# the *shared* half (the digest, the hardening, the Python environment) is one
# check over the template plus one over every stage of every fragment, so the
# collapse can neither quietly reintroduce a copy nor quietly drop a flag.
#
#   bats hosts/server/tests/app-quadlets-collectors.bats
load ../../../tests/helpers
load ./app-quadlets-lib

setup_file() { aq_setup_file; }
setup() { aq_setup; }

readonly template=hosts/server/units/systemd/agent-collect@.service

drop_in() { # instance -> the fragment that says what this collector is
  printf 'hosts/server/units/systemd/agent-collect@%s.service.d/10-collect.conf\n' "$1"
}

# The three collectors: what starts one, when, and how long its stages may take.
# The schedules and budgets of the API collectors are parity facts moved out of
# the old units, so each is asserted verbatim; the Sync reader's are choices made
# where it was written (fifteen minutes, ten minutes of budget) and are asserted
# the same way, because a change to either is a change to the feed's freshness.
collector_schedules=(
  "sync|hosts/server/units/systemd/agent-collect-sync.timer|*-*-* *:00/15:00|600"
  "calendar|hosts/server/units/systemd/agent-collect-calendar.timer|*-*-* 00/2:40:00|900"
  "finance|hosts/server/units/systemd/agent-collect-finance.timer|*-*-* 06:30:00|300"
)

# The same three again: the address a collection stage gets, the credential only
# the provider collectors hold, the ordering their source dataset needs, the
# arguments that name the collector's own module and input, the path that has to
# exist first, and the mount the collection stage is handed as its source -- read
# from the one its own first stage wrote for the Sync reader, and the raw dataset
# the calendar pass writes itself (the pages are the provider's own bytes, so its
# mount is the one that is not `:ro`).
collector_shapes=(
  "sync|none||agent-ffs-network.service|browsing-sync --records /sync/history.json --feed /feeds/browsing|/var/lib/state/agent/local/quarantine/firefox-sync/session.secret|/var/lib/state/agent/local/quarantine/firefox-sync:/sync:ro"
  "calendar|systemd-agent-collect|agent-thundermail-app-password|sops-decrypt.service quadlet-secrets.service agent-collect-network.service|thundermail --url https://mail.thundermail.com/dav/cal/ --user smores@thundermail.com --key-file /run/secrets/agent-thundermail-app-password --feed /feeds/calendar --pages /pages||/srv/calendar:/pages:z"
  "finance|systemd-agent-collect|simplefin-access-url|sops-decrypt.service quadlet-secrets.service agent-collect-network.service|finance --access-url-file /run/secrets/simplefin-access-url --include-pending --feed /feeds/finance||"
)

# The checkers a register loop names: one claim each, so the loop carries no
# per-item logic of its own.
collector_has_a_fragment() { # fragment
  [[ -f $1 ]]
}

collector_timer_runs_the_instance() { # timer instance
  [[ $(sed -n 's/^Unit=//p' "$1") == "agent-collect@$2.service" ]]
}

collector_timer_fires_on() { # timer schedule
  grep -qxF "OnCalendar=$2" "$1"
}

collector_timer_closes_a_missed_run() { # timer
  grep -qxF 'Persistent=true' "$1"
}

collector_keeps_its_budget() { # fragment seconds
  grep -qxF "TimeoutStartSec=$2" "$1"
}

collector_reaches_no_address() { # fragment
  ! grep -q '^Environment="\?AGENT_COLLECT_NETWORK=' "$1"
}

collector_reaches_only_the_collectors_network() { # fragment network
  grep -qxF "Environment=AGENT_COLLECT_NETWORK=$2" "$1"
}

collector_starts_the_generated_network_unit() { # fragment
  grep -qE '^Requires=.*agent-collect-network\.service' "$1"
}

collector_is_ordered_after_the_generated_network_unit() { # fragment
  grep -qE '^After=.*agent-collect-network\.service' "$1"
}

collector_is_not_on_a_deployment_network() { # template fragment
  ! grep -qE -- '--network agent-(local|egress)\.network' "$1" "$2"
}

collector_holds_its_credential_once() { # fragment secret
  assert_equal "$(grep -cF -- "--secret $2,type=mount,uid=1000,gid=1000,mode=0400" "$1")" 1
}

collector_holds_no_credential() { # template fragment
  assert_equal "$(grep -c -- '--secret' "$1" "$2" | awk -F: '{n += $2} END {print n}')" 0
}

collector_never_names_another_secret() { # fragment
  ! grep -qE -- 'agent-(hosted-key|facade-(personal|general)-token)' "$1"
}

collector_waits_for() { # fragment unit
  grep -qE "^Requires=.*$2" "$1"
}

collector_is_ordered_after() { # fragment unit
  grep -qE "^After=.*$2" "$1"
}

collector_is_handed_the_source_it_reads() { # fragment source
  grep -qF -- "AGENT_COLLECT_SOURCE=--volume $2" "$1"
}

collector_reads_the_source_it_staged() { # fragment
  ! grep -q '^Environment="\?AGENT_COLLECT_SOURCE=--volume' "$1"
}

collector_runs_its_own_subcommand() { # fragment arguments
  grep -qxF "Environment=\"AGENT_COLLECT_ARGS=$2\"" "$1"
}

collector_is_skipped_until_its_input_exists() { # fragment path
  grep -qxF "ConditionPathExists=$2" "$1"
}

collector_needs_no_input_condition() { # fragment
  ! grep -q '^ConditionPathExists=' "$1"
}

collector_stages_all_run_with() { # instance variable
  # Every stage this collector runs carries the template's flag set -- including
  # the stage the template itself holds, and every stage the fragment adds: the
  # shared half is not optional for a stage that was written here.
  # Comment lines are excluded: the template documents the unbraced spelling.
  assert_equal "$(cat "$template" "$(drop_in "$1")" | grep -v '^#' | grep -cF "\$$2" || true)" \
    "$(collector_stages "$1")"
}

collector_names_no_runtime_digest() { # fragment
  ! grep -qF 'agent-runtime@sha256' "$1"
}

collector_runs_the_code_its_own_image_ships() { # template fragment
  baked_by_runtime_image /usr/lib/data-plane &&
    ! grep -qF -- '--volume /usr/lib/data-plane' "$1" "$2"
}

collector_pins_its_image_to_the_table() { # fragment
  local literal
  while IFS= read -r literal; do
    image_is_pinned_in_the_table "$literal" || return 1
  done < <(grep -oE 'ghcr\.io/[a-z0-9./-]+@sha256:[0-9a-f]{64}' "$1")
}

# The stages of one collector are the template's collection stage plus whatever
# its fragment adds in front (`ExecStartPre=`) or behind (`ExecStart=`), so the
# count is only true of the pair.
collector_stages() { # instance -> number of stages the merged unit runs
  local file total=0
  for file in "$template" "$(drop_in "$1")"; do
    total=$((total + $(grep -cE '^ExecStart(Pre)?=' "$file")))
  done
  printf '%s\n' "$total"
}

# 8. The template: the pinned runtime, the container's Python environment, the
#    flag set every stage runs under, and the one stage every collector has.
#    Everything here is written once, which is the whole point of the collapse.
@test "hosts/server/units/systemd/agent-collect@.service exists" {
  [[ -f $template ]]
}

@test "the collector template is the only collector unit that names the runtime image" {
  # `hosts/server/units/systemd/agent-collect*` covers the template, the three
  # fragments and the three timers: the reference belongs to the template alone,
  # and every stage in every fragment spells `$AGENT_COLLECT_IMAGE` instead. No
  # digest appears anywhere: the reference floats and the publish workflow moves
  # it.
  assert_equal "$(grep -rlF 'agent-runtime@sha256' hosts/server/units/systemd/agent-collect* || true)" ""
  assert_equal "$(grep -rlF 'ghcr.io/smores56/homelab/agent-runtime:latest' \
    hosts/server/units/systemd/agent-collect*)" "$template"
}

@test "the template's runtime image is the reference the table names" {
  local image
  image=$(sed -n 's/^Environment=AGENT_COLLECT_IMAGE=//p' "$template")
  image_is_pinned_in_the_table "$image"
}

@test "the template hardens every stage in one flag set" {
  local hardening flag
  hardening=$(sed -n 's/^Environment="AGENT_COLLECT_HARDENING=\(.*\)"$/\1/p' "$template")
  for flag in '--read-only' '--cap-drop=all' '--security-opt no-new-privileges' '--user 1000:1000'; do
    assert_contains "$hardening" "$flag"
  done
}

@test "every stage names a flag set unbraced, so it splits" {
  # systemd expands `${...}` to a single word whatever the value holds, so a
  # braced flag list reaches podman as one argument and every tick fails with
  # `unknown flag: --read-only --cap-drop` (systemd 262, 2026-11-28). The empty
  # defaults follow the same rule: an unbraced empty variable expands to no
  # argument, a braced one to an empty argument.
  assert_equal "$(grep -rnE '^[^#]*\$\{AGENT_COLLECT_' hosts/server/units/systemd/ || true)" ""
  # A brace left behind is not a reference either: systemd reads the trailing
  # `}` as part of the name and refuses the unit with "Invalid environment
  # variable name ... AGENT_COLLECT_ENV}" (shipped once, 2026-11-28).
  assert_equal "$(grep -rnE '^[^#]*\$AGENT_COLLECT_[A-Z_]*\}' hosts/server/units/systemd/ || true)" ""
}

@test "the template's collection stage replaces a stale container" {
  # `--replace` on every stage start: a killed run leaves a container behind, and
  # without it the next pass fails on the name instead of collecting.
  grep -qF -- '--rm --replace --name agent-collect-%i' "$template"
}

@test "the template puts the data plane's package root on PYTHONPATH once" {
  # `/usr/lib/data-plane/python` *and* `/usr/lib/data-plane`: the package lives
  # under the first, and a unit naming only the second imports nothing -- which is
  # how both collectors shipped once.
  grep -qF -- 'AGENT_COLLECT_ENV=--env PYTHONPATH=/usr/lib/data-plane/python:/usr/lib/data-plane' "$template" &&
    grep -qF -- '--env PYTHONDONTWRITEBYTECODE=1' "$template"
}

@test "the template's collection stage is the only one, and the feed is its one writable mount" {
  assert_equal "$(grep -cE '^ExecStart=' "$template")" 1
  grep -qF -- '--volume /var/lib/state/agent/feeds:/feeds:z' "$template"
  # One writable mount, the feed: a collection stage can add read-only mounts but
  # never a second place to write. The replica tree it used to share is deleted
  # (SDLC #1212), and `--root` went with the store behind it.
  assert_equal "$(grep -cE -- '--volume [^ ]*:z' "$template")" 1
  assert_equal "$(grep -cF -- '/replica' "$template")" 0
  assert_equal "$(grep -cE -- '--root' "$template")" 0
  # The collector itself is handed no address and no secret of its own -- the
  # defaults are the local-file case, and a provider collector overrides the keys
  # its fragment needs.
  grep -qxF 'Environment=AGENT_COLLECT_NETWORK=none' "$template"
  assert_equal "$(grep -c -- '--secret' "$template")" 0
}

@test "the template waits for its datasets and the agent config" {
  # T3 merged every state dataset under tank/state, so there is one probe to
  # wait for: a per-dataset instance is one systemd can never start.
  grep -qE '^Requires=.*zfs-ready@state\.service' "$template" &&
    grep -qE '^After=.*zfs-ready@state\.service' "$template" &&
    grep -qE '^Requires=.*agent-config\.service' "$template" &&
    grep -qE '^After=.*agent-config\.service' "$template"
}

@test "the collector set is the three instances, and no collector service is left behind" {
  # Three collectors, each with one fragment for the things only that collector
  # knows. The set is compared exactly, so a fragment for a deleted collector --
  # notes, tasks, photos or music -- is a failure here and not a quiet extra.
  local expected
  expected=$(printf '%s\n' "${collector_schedules[@]}" | cut -d'|' -f1 | sort)
  assert_equal "$(ls -d hosts/server/units/systemd/agent-collect@*.service.d |
    sed -e 's|.*collect@||' -e 's|\.service\.d||' | sort)" "$expected"
  assert_equal "$(ls hosts/server/units/systemd/agent-collect-*.service 2>/dev/null | wc -l)" 0
}

# The ExecStart blocks of a unit file, continuation lines and all: an image, an
# environment or a flag belongs to a stage, and a claim about stages cannot be
# counted over the whole file without counting the comments and the definitions.
stage_blocks() { # file
  awk '/^ExecStart(Pre)?=/ {printing = 1} printing {print} printing && !/\\$/ {printing = 0}' "$1"
}

@test "every collector stage names exactly one image" {
  # One image per stage is what makes the reference reviewable: a stage naming two
  # images, or none at all, would run code no table lists.
  local file stages images
  for file in "$template" hosts/server/units/systemd/agent-collect@*.service.d/*.conf; do
    stages=$(grep -cE '^ExecStart(Pre)?=' "$file" || true)
    images=$(stage_blocks "$file" |
      grep -oE '\$AGENT_COLLECT_IMAGE([[:space:]]|$)|ghcr\.io/[a-z0-9./-]+:latest' | wc -l)
    if [[ $stages != "$images" ]]; then
      printf '%s: %s stages, %s images\n' "$file" "$stages" "$images" >&2
      return 1
    fi
  done
}

@test "every stage that starts the image's Python carries the data plane's environment" {
  # PYTHONPATH and PYTHONDONTWRITEBYTECODE belong to the code the runtime image
  # ships, so a stage that starts Python out of it is handed both and a stage
  # that runs another image (the calendar's exporter) or another program out of
  # it (the Sync reader) is not given a path it cannot use. `--entrypoint
  # python3` is what a Python stage looks like here, because Python is never the
  # image's default entrypoint.
  local file
  for file in "$template" hosts/server/units/systemd/agent-collect@*.service.d/*.conf; do
    assert_equal "$(stage_blocks "$file" | grep -cF -- '--entrypoint python3')" \
      "$(stage_blocks "$file" | grep -cF '$AGENT_COLLECT_ENV')"
  done
}

for _case in "${collector_schedules[@]}"; do
  IFS='|' read -r _name _timer _schedule _timeout <<<"$_case"
  registered "$_name collector has a fragment" collector_has_a_fragment "$(drop_in "$_name")"
  registered "$_timer runs the $_name instance" \
    collector_timer_runs_the_instance "$_timer" "$_name"
  registered "$_timer still fires on $_schedule" collector_timer_fires_on "$_timer" "$_schedule"
  registered "$_timer closes a missed run on the next boot" \
    collector_timer_closes_a_missed_run "$_timer"
  registered "$_name keeps its $_timeout second budget" \
    collector_keeps_its_budget "$(drop_in "$_name")" "$_timeout"
done
unset _case _name _timer _schedule _timeout

for _case in "${collector_shapes[@]}"; do
  IFS='|' read -r _name _network _credential _requires _arguments _condition _source <<<"$_case"
  _frag=$(drop_in "$_name")
  if [[ $_network == none ]]; then
    registered "$_name reaches no address at all" collector_reaches_no_address "$_frag"
  else
    registered "$_name reaches only the collectors' network" \
      collector_reaches_only_the_collectors_network "$_frag" "$_network"
    registered "$_name starts the generated network unit" \
      collector_starts_the_generated_network_unit "$_frag"
    registered "$_name is ordered after the generated network unit" \
      collector_is_ordered_after_the_generated_network_unit "$_frag"
  fi
  # A deployment's network carries the provider key: no collector may join one.
  registered "$_name is not on a deployment network" \
    collector_is_not_on_a_deployment_network "$template" "$_frag"
  if [[ -n $_credential ]]; then
    registered "$_name mounts only its own credential, in one stage" \
      collector_holds_its_credential_once "$_frag" "$_credential"
  else
    registered "$_name holds no credential" collector_holds_no_credential "$template" "$_frag"
  fi
  registered "$_name never names another deployment's secret" \
    collector_never_names_another_secret "$_frag"
  for _unit in $_requires; do
    registered "$_name waits for $_unit" collector_waits_for "$_frag" "$_unit"
    registered "$_name is ordered after $_unit" collector_is_ordered_after "$_frag" "$_unit"
  done
  if [[ -n $_source ]]; then
    registered "$_name is handed the source it reads" \
      collector_is_handed_the_source_it_reads "$_frag" "$_source"
  else
    registered "$_name reads the source it staged itself" \
      collector_reads_the_source_it_staged "$_frag"
  fi
  registered "$_name runs its own subcommand over its own input" \
    collector_runs_its_own_subcommand "$_frag" "$_arguments"
  if [[ -n $_condition ]]; then
    registered "$_name is skipped until its input exists" \
      collector_is_skipped_until_its_input_exists "$_frag" "$_condition"
  else
    registered "$_name needs no input condition" collector_needs_no_input_condition "$_frag"
  fi
  registered "$_name's stages all carry the template's flag set" \
    collector_stages_all_run_with "$_name" AGENT_COLLECT_HARDENING
  registered "$_name names no runtime digest of its own" \
    collector_names_no_runtime_digest "$_frag"
  registered "$_name runs the code its own image ships" \
    collector_runs_the_code_its_own_image_ships "$template" "$_frag"
  registered "$_name's own image is the digest the table pins" \
    collector_pins_its_image_to_the_table "$_frag"
done
unset _case _name _frag _unit _network _credential _requires _arguments _condition _source

# The four collectors that only walked a local tree -- notes, tasks, photos and
# music -- are deleted (SDLC #1212): the vault, the todo list and the two libraries
# are mounted where they already live, so a pass that copied them was a second
# copy nothing read. Their modules, timers and drop-ins cannot come back without
# this failing, and neither can the replica store the four committed into.
@test "the deleted local-tree collectors are gone from the package and from units" {
  local name
  # `waterfox` is in this list for its units: the pass it named now runs against
  # the account's Sync records, so a watcher, a timer or a fragment for the
  # browser is a deleted collector back.
  for name in notes tasks photos music media mail waterfox; do
    if [[ -e infra/lib/python/data_plane/collectors/raw/$name.py ]]; then
      printf 'infra/lib/python/data_plane/collectors/raw/%s.py is back\n' "$name" >&2
      return 1
    fi
    if compgen -G "hosts/server/units/systemd/agent-collect*$name*" >/dev/null; then
      printf 'a unit for %s is back\n' "$name" >&2
      return 1
    fi
  done
  if [[ -e apps/waterfox_ingest ]]; then
    printf 'apps/waterfox_ingest is back\n' >&2
    return 1
  fi
}

@test "a collector that walks a local artifact is two stages: one of its own, and the collection" {
  local name
  # The Sync collector's own stage is the pull and finance's the hledger
  # projection the collection feeds. The pull runs a static binary rather than
  # Python, which is why its entrypoint and its environment are asserted below
  # rather than assumed. Calendar has none: it reads the provider over CalDAV
  # itself, so the exporter stage it used to run first is gone (SDLC #1316).
  for name in sync finance; do
    assert_equal "$(collector_stages "$name")" 2
  done
  assert_equal "$(collector_stages calendar)" 1
}

@test "the Sync pull is the only stage on the egress gate, and it names the proxy" {
  # The template's one network variable stays at `none`, so the collection stage
  # is dark and the pull carries its own address. Both halves are asserted: a
  # network added through `AGENT_COLLECT_NETWORK` would put the collection stage
  # on the gate as well, and the parity table above would still say `none`.
  local frag proxy_ip proxy_port
  frag=$(drop_in sync)
  assert_equal "$(grep -cE -- '^[[:space:]]*--network ' "$frag")" 1
  assert_equal "$(grep -c -- '--network systemd-agent-ffs' "$frag")" 1
  # The address is the proxy Quadlet's own, read here rather than repeated: a
  # proxy that moved would leave this unit dialling nothing.
  proxy_ip=$(sed -n 's/^Network=agent-ffs\.network:ip=\([0-9.]*\)$/\1/p' \
    hosts/server/units/quadlet/agent-egress-proxy.container)
  proxy_port=$(sed -n 's/^Exec=proxy .*--listen [0-9.]*:\([0-9]*\)$/\1/p' \
    hosts/server/units/quadlet/agent-egress-proxy.container)
  if [[ -z $proxy_ip || -z $proxy_port ]]; then
    printf 'the proxy Quadlet names no address or no port\n' >&2
    return 1
  fi
  # Both spellings: Go reads either case, and an image that only honours one of
  # them is a silent direct-dial attempt on a bridge with no route out.
  grep -qF -- "HTTPS_PROXY=http://$proxy_ip:$proxy_port" "$frag" &&
    grep -qF -- "https_proxy=http://$proxy_ip:$proxy_port" "$frag"
}

@test "the Sync session is writable only for the pull, and the feed never holds it" {
  # `ffsclient` refreshes and rewrites the session in place, so the pull mounts
  # the directory read-write; the collection stage reads the same directory
  # read-only, and the feed is the only writable mount it ever gets. The session
  # path is explicit because the default is under `$HOME`, which a read-only root
  # running as uid 1000 does not have.
  local frag
  frag=$(drop_in sync)
  grep -qF -- '--volume /var/lib/state/agent/local/quarantine/firefox-sync:/sync:z' "$frag"
  grep -qF -- '--sessionfile /sync/session.secret' "$frag"
  assert_equal "$(grep -cE -- '--volume [^ ]*:z' "$frag")" 1
  # One directory, both stages: the account's document is staged where the
  # session is, so the collection stage mounts the same path read-only.
  grep -qF -- 'AGENT_COLLECT_SOURCE=--volume /var/lib/state/agent/local/quarantine/firefox-sync:/sync:ro' \
    "$frag"
}

@test "the Sync pull runs the reader the runtime image installs" {
  # The binary is pinned into the image (`ARG FFS_CLIENT_VERSION` and its
  # checksum); a unit naming a path the image does not install is a pull that
  # fails on its first tick instead of at review.
  grep -qF -- '--entrypoint /usr/local/bin/ffsclient' "$(drop_in sync)" &&
    grep -qF 'install -m 0755 /tmp/ffsclient /usr/local/bin/ffsclient' \
      apps/images/agent-runtime/Containerfile
}

@test "the Sync pull asks for the payload the adapter decodes" {
  # `--raw` prints the server's encrypted `payload`, `--decoded` prints `data` as
  # a JSON string, and `browsing_sync` parses `data`. The two have to be asserted
  # together: a unit asking for the other one fails every tick with a refusal and
  # no test would see it.
  grep -qF -- 'list history --decoded --format json --minimized-json' "$(drop_in sync)" &&
    grep -qF 'envelope.get("data")' infra/lib/python/data_plane/collectors/raw/browsing_sync.py
}

@test "the image enables every collector unit that ships, and no deleted one" {
  # `systemctl enable` on a unit the image does not carry fails at first boot,
  # not at build time: a deleted collector's timer left in the list is a machine
  # that starts with a red unit and a green build. The list is derived from the
  # table above, so a fourth collector cannot be added without being enabled and
  # a deleted one cannot stay enabled.
  #
  # A timer the payload ships is not the image's to enable (SDLC #1335, T3): it
  # starts from its tmpfiles link, so the derivation subtracts the payload rows
  # and the test below holds that link to the same table.
  local enabled expected payload
  enabled=$(sed -n '/systemctl enable \\$/,/;[[:space:]]*\\$/p' hosts/server/Containerfile |
    grep -oE 'agent-collect[a-z0-9@.-]*' | sort -u)
  expected=$(printf '%s\n' "${collector_schedules[@]}" | cut -d'|' -f2 |
    xargs -n1 basename | sort -u)
  payload=$(awk -F'\t' '!/^[[:space:]]*(#|$)/ { print $2 }' hosts/server/sysext/payload.tsv |
    sed -n 's|^/usr/lib/systemd/system/||p' | sort -u)
  assert_equal "$enabled" "$(comm -23 <(printf '%s\n' "$expected") <(printf '%s\n' "$payload"))"
}
