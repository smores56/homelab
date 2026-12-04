#!/usr/bin/env bats
# bats file_tags=core
# The egress gate and the browsing collector behind it, plus every unit the
# image enables.
#
# One file of the suite that was tests/core/app-quadlets.bats, split so bats can
# run the sections as parallel files (a file is one job). The tables, the
# file-scope sources and every checker more than one section calls are in
# tests/core/app-quadlets-lib.bash; the checkers only this file uses stay here.
#
#   bats tests/core/app-quadlets-egress.bats
load ../helpers
load ./app-quadlets-lib

setup_file() { aq_setup_file; }
setup() { aq_setup; }

image_enables() { # unit basename
  grep -qF "$1" hosts/server/Containerfile
}

# 8d. The egress gate: an internal network with exactly two peers, and a policy
#     that lives in the image. A collector's reach is a reviewed fact, not
#     something a container can edit, and nothing is published.
@test "the browsing network is internal and addressed" {
  local waterfox_net=hosts/server/units/quadlet/agent-waterfox.network
  [[ -f $waterfox_net ]] && grep -qxF 'Internal=true' "$waterfox_net" && grep -qE '^Subnet=' "$waterfox_net"
}

@test "the egress policy grants the FxA token exchange and the account's sync node" {
  python3 - hosts/server/rootfs/usr/share/smortress/agent/egress-policy.json <<'PYJSON'
import json, sys
document = json.load(open(sys.argv[1], encoding="utf-8"))
# The browser is the only client of this gate, and the hosts are the three its
# own prefs and token exchange name -- measured against the build in the image,
# not assumed: `identity.sync.tokenserver.uri` is
# https://token.services.mozilla.com/1.0/sync/1.5 and
# `identity.fxaccounts.remote.oauth.uri` is https://oauth.accounts.firefox.com/v1,
# and the token server answers with a per-account node under
# sync.services.mozilla.com.
assert list(document["sources"]) == ["waterfox"], document["sources"]
assert document["sources"]["waterfox"]["allow"] == [
    "oauth.accounts.firefox.com:443",
    "token.services.mozilla.com:443",
    "*.sync.services.mozilla.com:443",
]
PYJSON
}

egress_gate() { # gate (proxy or dns)
  printf 'hosts/server/units/quadlet/agent-egress-%s.container\n' "$1"
}

egress_gate_joins_only_the_internal_network() { # gate
  assert_equal "$(sed -n 's/^Network=agent-waterfox\.network.*//p' "$(egress_gate "$1")" | grep -c .)" 0
}

egress_gate_is_on_the_internal_network() { # gate
  grep -qE '^Network=agent-waterfox\.network(:ip=[0-9.]+)?$' "$(egress_gate "$1")"
}

egress_gate_reaches_upstream_on_the_collectors_network() { # gate
  grep -qxF 'Network=agent-collect.network' "$(egress_gate "$1")"
}

egress_gate_reads_the_policy_read_only() { # gate
  grep -qF 'egress-policy.json:/etc/smortress/agent/egress-policy.json:ro' "$(egress_gate "$1")"
}

quadlet_runs_a_pinned_image() { # quadlet
  # shellcheck source=/dev/null
  source scripts/quadlet-images.sh
  local image
  image=$(grep -oE '^Image=.*' "$1" | cut -d= -f2-)
  image_is_pinned_in_the_table "$image"
}

for _gate in proxy dns; do
  _unit=hosts/server/units/quadlet/agent-egress-$_gate.container
  _base=${_unit##*/}
  registered "$_unit exists" file_exists "$_unit"
  registered "$_unit joins the internal network" egress_gate_joins_only_the_internal_network "$_gate"
  registered "$_unit is on the internal network" egress_gate_is_on_the_internal_network "$_gate"
  registered "$_unit reaches upstream on the collectors' network" \
    egress_gate_reaches_upstream_on_the_collectors_network "$_gate"
  registered "$_unit reads the policy read-only" egress_gate_reads_the_policy_read_only "$_gate"
  registered "$_unit publishes nothing" quadlet_publishes_nothing "$_unit"
  registered "$_unit runs a pinned image from the table" quadlet_runs_a_pinned_image "$_unit"
  registered "the extension ships $_base" image_installs "$_base"
done
unset _gate _unit _base

@test "the DNS responder holds only the capability it needs" {
  grep -qxF 'AddCapability=NET_BIND_SERVICE' hosts/server/units/quadlet/agent-egress-dns.container &&
    grep -qxF 'DropCapability=ALL' hosts/server/units/quadlet/agent-egress-dns.container
}

@test "the collector network ships in the extension" {
  grep -qF 'hosts/server/units/quadlet/agent-collect.network' hosts/server/sysext/payload.tsv
}

secret_has_a_strict_manifest_entry() { # secret
  grep -qE "^${1//./\\.}\.yaml[[:space:]]" hosts/server/rootfs/usr/share/smortress/secrets.manifest
}

secret_becomes_a_podman_secret() { # secret
  grep -qF "$1" hosts/server/scripts/quadlet-secrets.sh
}

for _secret in simplefin-access-url tmail-bridge-password; do
  registered "$_secret has a decrypt manifest entry" secret_has_a_strict_manifest_entry "$_secret"
  registered "$_secret becomes a Podman secret" secret_becomes_a_podman_secret "$_secret"
done
unset _secret

# 8e. The browsing collector (#713): a real browser whose only egress is the gate
#     above, a profile seeded before it starts, a snapshot the collector can
#     accept, and a watcher on the profile's own database. The peer addresses are
#     derived from the two gate Quadlets rather than repeated here: moving the
#     proxy or the resolver has to fail this section too.
readonly waterfox=hosts/server/units/quadlet/agent-waterfox.container
readonly waterfox_seed=hosts/server/units/systemd/smortress-agent-waterfox-seed.service
readonly waterfox_frag=hosts/server/units/systemd/smortress-agent-collect@waterfox.service.d/10-collect.conf
readonly waterfox_path=hosts/server/units/systemd/smortress-agent-collect-waterfox.path
readonly waterfox_timer=hosts/server/units/systemd/smortress-agent-collect-waterfox.timer
readonly browsing_profile=/var/lib/agent/local/quarantine/waterfox-profile/profile

egress_proxy_ip() {
  sed -n 's/^Network=agent-waterfox\.network:ip=\([0-9.]*\)$/\1/p' hosts/server/units/quadlet/agent-egress-proxy.container
}
egress_proxy_port() {
  sed -n 's/^Exec=proxy .*--listen [0-9.]*:\([0-9]*\)$/\1/p' hosts/server/units/quadlet/agent-egress-proxy.container
}
egress_dns_ip() {
  sed -n 's/^Network=agent-waterfox\.network:ip=\([0-9.]*\)$/\1/p' hosts/server/units/quadlet/agent-egress-dns.container
}

@test "the egress gate names two distinct peers" {
  local proxy_ip proxy_port dns_ip
  proxy_ip=$(egress_proxy_ip)
  proxy_port=$(egress_proxy_port)
  dns_ip=$(egress_dns_ip)
  if [[ -z $proxy_ip || -z $proxy_port || -z $dns_ip || $proxy_ip == "$dns_ip" ]]; then
    printf 'proxy=%s:%s dns=%s\n' "$proxy_ip" "$proxy_port" "$dns_ip" >&2
    return 1
  fi
}

@test "$waterfox exists" {
  [[ -f $waterfox ]]
}

@test "$waterfox joins exactly one network" {
  assert_equal "$(grep -cE '^Network=' "$waterfox")" 1
}

@test "the browser is on the internal network and nowhere else" {
  grep -qE '^Network=agent-waterfox\.network(:ip=[0-9.]+)?$' "$waterfox"
}

@test "the browser publishes nothing" {
  ! grep -qE '^PublishPort=' "$waterfox"
}

@test "the browser runs a pinned image from the table" {
  quadlet_runs_a_pinned_image "$waterfox"
}

@test "the profile volume is the account membership, label-shared" {
  grep -qxF 'Volume=/var/lib/agent/local/quarantine/waterfox-profile:/data:z' "$waterfox"
}

for _flag in 'ReadOnly=true' 'User=1000:1000' 'NoNewPrivileges=true' 'DropCapability=ALL'; do
  registered "the browser sets $_flag" quadlet_sets "$waterfox" "$_flag"
done
unset _flag

@test "the browser has a writable tmpfs for its scratch space" {
  grep -qE '^Tmpfs=/tmp:' "$waterfox"
}

@test "the browser resolves through the allowlist responder" {
  local dns_ip
  dns_ip=$(egress_dns_ip)
  if ! grep -qE -- "--dns=$dns_ip( |$)" "$waterfox"; then
    printf 'want --dns=%s\n' "$dns_ip" >&2
    return 1
  fi
}

# Firefox has no `--proxy-server` (that flag is Chromium's), so the proxy is named
# in the `user.js` the seeder writes. Both halves are asserted: the document the
# seeder writes has to carry the address the gate Quadlet pins, and the unit must
# not grow a flag the browser would ignore.
@test "the browser's only egress is the allowlist proxy, named in its user.js" {
  local proxy_ip proxy_port
  proxy_ip=$(egress_proxy_ip)
  proxy_port=$(egress_proxy_port)
  if ! grep -qF "user_pref(\"network.proxy.http\", \"$proxy_ip\");" apps/waterfox_ingest/seed.py ||
    ! grep -qF "user_pref(\"network.proxy.http_port\", $proxy_port);" apps/waterfox_ingest/seed.py; then
    printf 'want %s:%s in the seeded prefs\n' "$proxy_ip" "$proxy_port" >&2
    return 1
  fi
  ! grep -qF -- '--proxy-server' "$waterfox"
}

@test "the browser is bounded at 640/800 MiB" {
  grep -qE -- '--memory=640m' "$waterfox" && grep -qE -- '--memory-swap=800m' "$waterfox"
}

browser_runs_with() { # flag
  grep -qF -- "$1" "$waterfox"
}

# `-profile` is the seeded volume rather than `~/.waterfox`; `-no-remote` keeps the
# browser from trying to hand the profile to a remote-control socket that cannot
# exist in the container; the content sandbox is off because the sealed host grants
# no user namespaces (the image's smoke run sets the same variable).
for _flag in '-profile /data/profile' '-no-remote' 'MOZ_DISABLE_CONTENT_SANDBOX=1' 'about:blank'; do
  registered "the browser runs with $_flag" browser_runs_with "$_flag"
done
unset _flag

@test "the browser restarts except on a deliberate stop" {
  grep -qxF 'Restart=always' "$waterfox" && grep -qxF 'SuccessExitStatus=143' "$waterfox"
}

@test "the browser starts after its profile is seeded" {
  grep -qE '^After=.*smortress-agent-waterfox-seed\.service' "$waterfox" &&
    grep -qE '^Wants=.*smortress-agent-waterfox-seed\.service' "$waterfox"
}

@test "$waterfox_seed exists" {
  [[ -f $waterfox_seed ]]
}

@test "the seed is planted before the Quadlet-generated browser unit" {
  grep -qE '^Before=.*agent-waterfox\.service' "$waterfox_seed"
}

@test "the seed waits for the operator's staged archive" {
  grep -qxF 'ConditionPathExists=/var/lib/agent/local/quarantine/waterfox-seed.tar.gz' "$waterfox_seed"
}

@test "the seeder unpacks the archive into the profile volume" {
  grep -qF -- '--volume /var/lib/agent/local/quarantine/waterfox-seed.tar.gz:/seed/waterfox-seed.tar.gz:ro,z' \
    "$waterfox_seed" &&
    grep -qE -- '/var/lib/agent/local/quarantine/waterfox-profile:/data:z' "$waterfox_seed" &&
    grep -qF -- '-m apps.waterfox_ingest.seed --archive /seed/waterfox-seed.tar.gz --profile /data' \
      "$waterfox_seed"
}

@test "the seeder deletes the archive once it is planted" {
  grep -qxF 'ExecStartPost=/usr/bin/rm -f /var/lib/agent/local/quarantine/waterfox-seed.tar.gz' \
    "$waterfox_seed"
}

# Root with every capability dropped cannot create the staging directory in the
# 0700 volume (no DAC_OVERRIDE) and cannot hand the files to 1000 (no CHOWN), so
# the one-shot runs as the user the volume and the archive belong to, and adds no
# capability back.
@test "the seeder runs as the browser's user and adds no capability" {
  grep -qF -- '--cap-drop=all --security-opt no-new-privileges --user 1000:1000' "$waterfox_seed" &&
    ! grep -qF -- '--cap-add=' "$waterfox_seed"
}

@test "the seeder is a local one-shot with no address" {
  assert_equal "$(grep -cE '^ *--network ' "$waterfox_seed")" 1 &&
    grep -qE '^ *--network none' "$waterfox_seed"
}

# The archive carries the account's session, and it is a file the operator staged:
# nothing here decrypts a SOPS output, so the unit that runs it holds no secret.
@test "the seed holds no Podman secret" {
  ! grep -qE -- '--secret|/run/smortress/secrets' "$waterfox_seed"
}

@test "the image enables the seed unit" {
  grep -qF 'smortress-agent-waterfox-seed.service' hosts/server/Containerfile
}

# Since SDLC #1021 the browsing pass is `smortress-agent-collect@waterfox.service`:
# the snapshot is the fragment's `ExecStartPre=` and the collection is the
# template's one stage. There is no third stage: the feed the collection writes is
# the readable form, so nothing publishes a view beside it.
@test "$waterfox_frag exists" {
  [[ -f $waterfox_frag ]]
}

@test "the browsing instance is the snapshot and the collection" {
  assert_equal "$(grep -cE '^ExecStartPre=' "$waterfox_frag")" 1
  assert_equal "$(grep -cE '^ExecStart=' "$waterfox_frag")" 0
  assert_equal "$(grep -cE '^ExecStart(Pre)?=' hosts/server/units/systemd/smortress-agent-collect@.service)" 1
}

@test "the snapshot is the stage that runs first" {
  grep -qxF 'ExecStartPre=/usr/bin/podman run --rm --replace --name smortress-agent-waterfox-snapshot \' \
    "$waterfox_frag" &&
    grep -qF -- '-m apps.waterfox_ingest.snapshot --database /profile/profile/places.sqlite' "$waterfox_frag"
}

@test "only the snapshot writes the quarantine copy" {
  grep -qE -- '/var/lib/agent/local/quarantine/waterfox-profile:/profile:ro' "$waterfox_frag" &&
    grep -qE -- '/var/lib/agent/local/quarantine/waterfox:/quarantine:z' "$waterfox_frag"
}

@test "the collector reads the copy read-only" {
  grep -qE -- 'AGENT_COLLECT_SOURCE=--volume /var/lib/agent/local/quarantine/waterfox:/quarantine:ro' \
    "$waterfox_frag"
}

@test "the collection writes the feed and no view sits beside it" {
  grep -qF -- '--feed /feeds/browsing' "$waterfox_frag"
  run grep -qF -- 'sources/browsing' "$waterfox_frag"
  assert_failure
  run grep -qF -- 'publish_browsing' "$waterfox_frag"
  assert_failure
}

@test "the collector names its database and its feed" {
  grep -qF -- 'AGENT_COLLECT_ARGS=browsing --database /quarantine/places.sqlite --feed /feeds/browsing' \
    "$waterfox_frag"
}

@test "no stage has a network" {
  # The fragment inherits the template's `--network $AGENT_COLLECT_NETWORK`, whose
  # default is `none`, and overrides nothing: the one stage it writes names `none`.
  grep -qxF 'Environment=AGENT_COLLECT_NETWORK=none' hosts/server/units/systemd/smortress-agent-collect@.service
  assert_equal "$(grep -cE -- '^[[:space:]]*--network ' "$waterfox_frag")" 1
  assert_equal "$(grep -cE -- '^[[:space:]]*--network none' "$waterfox_frag")" 1
}

@test "the browsing fragment overrides no network of its own" {
  # Both stages the fragment writes name `none` and the collection stage takes the
  # template's default, so a fragment that set the variable would be the third place
  # the browsing pass could grow an address.
  ! grep -q '^Environment="\?AGENT_COLLECT_NETWORK=' "$waterfox_frag"
}

@test "the collection pass holds no Podman secret" {
  ! grep -qE -- '--secret' hosts/server/units/systemd/smortress-agent-collect@.service "$waterfox_frag"
}

for _image in $(grep -oE 'ghcr\.io/smores56/homelab-platform/[a-z-]+@sha256:[0-9a-f]{64}' "$waterfox_frag"); do
  registered "the collection pass runs a pinned image from the table" image_is_pinned_in_the_table "$_image"
done
unset _image

for _unit in smortress-agent-collect-waterfox.path smortress-agent-collect-waterfox.timer; do
  registered "the image enables $_unit" image_enables "$_unit"
done
unset _unit

@test "$waterfox_path exists" {
  [[ -f $waterfox_path ]]
}

@test "the watcher runs the collection pass" {
  assert_equal "$(sed -n 's/^Unit=//p' "$waterfox_path")" 'smortress-agent-collect@waterfox.service'
}

@test "the watcher follows the profile's Places database" {
  assert_equal \
    "$(grep -cE '^PathModified=/var/lib/agent/local/quarantine/waterfox-profile/profile/places\.sqlite$' "$waterfox_path")" 1
}

@test "the watcher also follows the write-ahead log a commit lands in first" {
  grep -qxF 'PathModified=/var/lib/agent/local/quarantine/waterfox-profile/profile/places.sqlite-wal' \
    "$waterfox_path" &&
    grep -qxF 'PathModified=/var/lib/agent/local/quarantine/waterfox-profile/profile/places.sqlite-shm' \
      "$waterfox_path"
}

@test "the reconcile timer runs the collection pass" {
  assert_equal "$(sed -n 's/^Unit=//p' "$waterfox_timer")" 'smortress-agent-collect@waterfox.service'
}

@test "the reconcile timer closes a missed pass on the next boot" {
  grep -qxF 'Persistent=true' "$waterfox_timer"
}

@test "the reconcile timer is six-hourly" {
  grep -qE '^OnCalendar=\*-\*-\* 00/6:' "$waterfox_timer"
}

# shellcheck disable=SC2016  # the matched text is a line of the seed script
@test "the seeder creates the profile 0700 and the copy 0750, personal only" {
  grep -qF 'install -d -o 1000 -g 1000 -m 0700 "$home/quarantine/waterfox-profile"' "$seed_script" &&
    grep -qF 'install -d -o 1000 -g 1000 -m 0750 "$home/quarantine/waterfox"' "$seed_script"
}

for _module in apps/waterfox_ingest/*.py; do
  registered "the runtime image installs ${_module#apps/waterfox_ingest/}" runtime_image_installs "$_module"
done
unset _module

# `systemctl enable` on a unit with no [Install] section is a silent no-op: the
# build succeeds, `is-enabled` reports "static", and nothing starts it at boot.
# The mail stream and the browsing seed shipped that way and stayed dead until an
# operator started them by hand on every boot, so every unit the image enables
# has to be enableable. Template instances in the list come from packaged units
# and are skipped.
@test "every smortress unit the image enables declares [Install]" {
  local enable_block never_starts=() unit
  enable_block=$(sed -n '/systemctl enable \\$/,/;[[:space:]]*\\$/p' hosts/server/Containerfile)
  while read -r unit; do
    if [[ $unit == *@* ]]; then
      continue
    fi
    if [[ ! -f hosts/server/units/systemd/$unit ]]; then
      continue
    fi
    if ! grep -qx '\[Install\]' "hosts/server/units/systemd/$unit"; then
      never_starts+=("$unit")
    fi
  done < <(grep -oE 'smortress-[a-z0-9.-]+\.(service|timer|path)' <<<"$enable_block" | sort -u)
  if ((${#never_starts[@]} != 0)); then
    printf '%s\n' "${never_starts[*]}" >&2
    return 1
  fi
}

# A unit that runs the data plane has to hand the container the package, not
# only the facade tree: `-m data_plane` with `/usr/lib/data-plane` alone is
# `No module named data_plane` on every tick. The calendar collector shipped
# that way and failed its first real run after a clean dump.
puts_the_data_plane_on_pythonpath() { # unit
  if ! grep -q -- '--env PYTHONPATH=/usr/lib/data-plane/python:/usr/lib/data-plane' "$1"; then
    printf '%s\n' "$(grep -n 'PYTHONPATH' "$1" || echo 'no PYTHONPATH at all')" >&2
    return 1
  fi
}

for _unit in hosts/server/units/systemd/*.service; do
  _runs_data_plane=0
  while IFS= read -r _line; do
    case $_line in
      *'-m data_plane'*)
        _runs_data_plane=1
        break
        ;;
    esac
  done <"$_unit"
  if ((!_runs_data_plane)); then
    continue
  fi
  registered "$_unit puts the data plane on PYTHONPATH" puts_the_data_plane_on_pythonpath "$_unit"
done
unset _unit _line _runs_data_plane
