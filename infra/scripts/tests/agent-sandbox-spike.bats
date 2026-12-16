#!/usr/bin/env bats
# bats file_tags=core
# The tracked agent sandbox spike report: the validator recomputes every
# aggregate from the two per-host rows, refuses an unmeasured or failed cell,
# and in strict mode requires the accepted human decision and the eight
# accepted decision nodes in the state tree.
#
#   bats infra/scripts/tests/agent-sandbox-spike.bats
#
# Every fixture is a scratch git repository and a scratch state tree, so the
# suite never reads the real estate, the real state, or AI_SDLC_STATE.
load ../../../tests/helpers

validator=$repo_root/infra/scripts/check-agent-sandbox-spike.py
tab=$(printf '\t')

common_cells=(
    p0-choices
    rootless-same-store
    nested-multi-uid
    network-allow-deny
    loopback-ingress
    host-execution-negative
    cache-quota
    outer-limits
    capabilities
    selinux
    broker-shape
    agent-boundary-proof
)
laptop_cells=(laptop-packages laptop-vpn)
decisions=(
    assistant-data-without-runtime
    host-filtered-public-nat
    nested-runtime-not-shared-socket
    podman-shared-kernel-residual
    private-checkouts-and-brokers
    root-owned-system-launcher
    shared-chromium-not-session-boundary
    spike-before-production
)

# write_report <report> [selinux-status]: a fully measured report. The selinux
# status is the one cell whose per-host and aggregate status may differ from
# PASS, so a fixture can reach every status rule without hand-building the table.
write_report() {
    local report=$1 selinux=${2:-PASS} cell status
    {
        printf '# Agent sandbox spike\n\npre-spike-main: %s\n\n' "$base"
        for cell in "${common_cells[@]}"; do
            status=PASS
            [[ $cell == selinux ]] && status=$selinux
            printf '%s\tsmortress\t%s\t%s raw: /var/tmp/agent-sandbox-spike/smortress.log\n' \
                "$cell" "$status" "$cell"
            printf '%s\tsmorespro\t%s\t%s raw: /var/tmp/agent-sandbox-spike/smorespro.log\n' \
                "$cell" "$status" "$cell"
            printf '%s\toverall\t%s\t%s recomputed from both hosts\n' "$cell" "$status" "$cell"
        done
        for cell in "${laptop_cells[@]}"; do
            printf '%s\tsmorespro\tPASS\t%s rpm -q and VPN probe\n' "$cell" "$cell"
        done
        printf 'summary\tsmortress=RECORDED smorespro=RECORDED\n'
        printf 'decision\toverall\tACCEPTED\thuman 2026-12-14\n'
        printf 'follow-up\toverall\tRECORDED\truntime inputs for the follow-up feature\n'
        if [[ $selinux == ACCEPTED_NO_MAC ]]; then
            printf 'no-mac-acceptance\toverall\tACCEPTED\thuman 2026-12-14\n'
        fi
        printf '\n## PRs\n\nspike-pr-merge: %s\n' "$pr"
    } >"$report"
}

# make_state <dir> [status]: the decision tree strict mode resolves. It carries
# only what the validator reads: flow.toml and one state.json per decision.
make_state() {
    local dir=$1 status=${2:-accepted} decision
    mkdir -p "$dir/designs/agent-sandboxes/decisions"
    printf '[repos]\n' >"$dir/flow.toml"
    for decision in "${decisions[@]}"; do
        mkdir -p "$dir/designs/agent-sandboxes/decisions/$decision"
        printf '{"status": "%s"}\n' "$status" \
            >"$dir/designs/agent-sandboxes/decisions/$decision/state.json"
    done
}

git_commit() { # <repo> <path> <message>
    git -C "$1" -c user.name=fixture -c user.email=fixture@example.invalid add "$2"
    git -C "$1" -c user.name=fixture -c user.email=fixture@example.invalid commit -qm "$3"
}

commit_report() { # <repo>
    git -C "$1" -c user.name=fixture -c user.email=fixture@example.invalid add -A
    git -C "$1" -c user.name=fixture -c user.email=fixture@example.invalid commit -qm fixture
    git -C "$1" update-ref refs/remotes/origin/main HEAD
}

make_repo() { # <dir>
    local dir=$1
    mkdir -p "$dir/docs"
    git -C "$dir" init -q -b main
    printf 'before the spike\n' >"$dir/base.txt"
    git_commit "$dir" base.txt base
    base=$(git -C "$dir" rev-parse HEAD)
    printf 'the merged spike PR\n' >"$dir/spike.txt"
    git_commit "$dir" spike.txt spike
    pr=$(git -C "$dir" rev-parse HEAD)
    write_report "$dir/docs/agent-sandbox-spike.md"
    commit_report "$dir"
}

# edit_row <report> <cell> <host> <status> <evidence>: rewrite one row in place.
edit_row() {
    local report=$1
    awk -F'\t' -v OFS='\t' -v cell="$2" -v host="$3" -v status="$4" -v evidence="$5" '
        $1 == cell && $2 == host { $3 = status; $4 = evidence }
        { print }
    ' "$report" >"$report.new" && mv "$report.new" "$report"
}

drop_row() { # <report> <cell> <host>
    local report=$1
    awk -F'\t' -v cell="$2" -v host="$3" '!($1 == cell && $2 == host)' \
        "$report" >"$report.new" && mv "$report.new" "$report"
}

drop_meta() { # <report> <key>
    local report=$1
    awk -F'\t' -v key="$2" '$1 != key' "$report" >"$report.new" && mv "$report.new" "$report"
}

drop_pr() { # <report>
    sed -i '/^## PRs$/d; /^spike-pr-merge: /d' "$1"
}

setup() {
    repo=$BATS_TEST_TMPDIR/repo
    state=$BATS_TEST_TMPDIR/state
    report=$repo/docs/agent-sandbox-spike.md
    make_repo "$repo"
    make_state "$state"
}

@test "a fully valid report passes strict" {
    run python3 "$validator" --state "$state" "$report"
    assert_success
    assert_output --partial "ok"
}

@test "measurement does not require decision metadata" {
    drop_meta "$report" decision
    drop_meta "$report" follow-up
    drop_pr "$report"
    run python3 "$validator" --measurement "$report"
    assert_success
}

@test "the canonical header row is skipped" {
    sed -i "1a\\cell${tab}host${tab}status${tab}evidence" "$report"
    run python3 "$validator" --measurement "$report"
    assert_success
}

@test "an invalid pre-spike-main fails" {
    sed -i "s/^pre-spike-main: .*/pre-spike-main: not-a-commit/" "$report"
    run python3 "$validator" --measurement "$report"
    assert_failure
    assert_output --partial "pre-spike-main"
}

@test "a missing pre-spike-main fails strict" {
    sed -i '/^pre-spike-main: /d' "$report"
    commit_report "$repo"
    run python3 "$validator" --state "$state" "$report"
    assert_failure
    assert_output --partial "pre-spike-main"
}

@test "a pre-spike-main that is not an ancestor fails" {
    tree=$(git -C "$repo" rev-parse 'HEAD^{tree}')
    side=$(
        git -C "$repo" -c user.name=fixture -c user.email=fixture@example.invalid \
            commit-tree "$tree" -m side
    )
    sed -i "s/^pre-spike-main: .*/pre-spike-main: $side/" "$report"
    run python3 "$validator" --measurement "$report"
    assert_failure
    assert_output --partial "ancestor"
}

@test "measurement requires the summary" {
    drop_meta "$report" summary
    run python3 "$validator" --measurement "$report"
    assert_failure
    assert_output --partial "summary"
}

@test "a missing per-host cell fails" {
    drop_row "$report" p0-choices smorespro
    run python3 "$validator" --measurement "$report"
    assert_failure
    assert_output --partial "missing cell p0-choices smorespro"
}

@test "a duplicate cell fails" {
    printf 'p0-choices\tsmortress\tPASS\tduplicate row\n' >>"$report"
    run python3 "$validator" --measurement "$report"
    assert_failure
    assert_output --partial "duplicate"
}

@test "empty evidence fails" {
    edit_row "$report" p0-choices smortress PASS ''
    run python3 "$validator" --measurement "$report"
    assert_failure
    assert_output --partial "evidence"
}

@test "whitespace-only evidence fails" {
    edit_row "$report" p0-choices smortress PASS '   '
    run python3 "$validator" --measurement "$report"
    assert_failure
    assert_output --partial "evidence"
}

@test "an untrimmed evidence row fails" {
    edit_row "$report" p0-choices smortress PASS '    leading space'
    run python3 "$validator" --measurement "$report"
    assert_failure
    assert_output --partial "evidence"
}

@test "NOT_TESTED fails" {
    edit_row "$report" p0-choices smortress NOT_TESTED 'not run'
    run python3 "$validator" --measurement "$report"
    assert_failure
    assert_output --partial "NOT_TESTED"
}

@test "FAIL fails" {
    edit_row "$report" p0-choices smortress FAIL 'probe failed'
    run python3 "$validator" --measurement "$report"
    assert_failure
    assert_output --partial "FAIL"
}

@test "ACCEPTED_NO_MAC on a non-selinux cell fails" {
    edit_row "$report" broker-shape overall ACCEPTED_NO_MAC 'no labels needed'
    run python3 "$validator" --measurement "$report"
    assert_failure
    assert_output --partial "ACCEPTED_NO_MAC"
}

@test "an ACCEPTED_NO_MAC selinux without acceptance fails strict" {
    write_report "$report" ACCEPTED_NO_MAC
    drop_meta "$report" no-mac-acceptance
    commit_report "$repo"
    run python3 "$validator" --state "$state" "$report"
    assert_failure
    assert_output --partial "no-mac-acceptance"
}

@test "a whitespace-only no-MAC acceptance fails strict" {
    write_report "$report" ACCEPTED_NO_MAC
    edit_row "$report" no-mac-acceptance overall ACCEPTED '   '
    commit_report "$repo"
    run python3 "$validator" --state "$state" "$report"
    assert_failure
    assert_output --partial "no-mac-acceptance"
}

@test "a wrong or mismatched overall fails" {
    edit_row "$report" selinux overall ACCEPTED_NO_MAC 'claims no labels'
    run python3 "$validator" --measurement "$report"
    assert_failure
    assert_output --partial "mismatched overall selinux"
}

@test "an aggregate-only forgery fails" {
    awk -F'\t' '$2 == "smortress" || $2 == "smorespro" { next } { print }' \
        "$report" >"$report.new" && mv "$report.new" "$report"
    run python3 "$validator" --measurement "$report"
    assert_failure
    assert_output --partial "missing cell"
}

@test "a missing laptop cell on smorespro fails" {
    drop_row "$report" laptop-vpn smorespro
    run python3 "$validator" --measurement "$report"
    assert_failure
    assert_output --partial "laptop-vpn"
}

@test "an unexpected laptop-only cell on smortress fails" {
    printf 'laptop-packages\tsmortress\tPASS\tlaptop-only cell on the server\n' >>"$report"
    run python3 "$validator" --measurement "$report"
    assert_failure
    assert_output --partial "laptop-packages smortress"
}

@test "a wrong summary fails" {
    sed -i "s/^summary${tab}smortress=RECORDED smorespro=RECORDED$/summary${tab}smorespro=RECORDED smortress=RECORDED/" \
        "$report"
    run python3 "$validator" --measurement "$report"
    assert_failure
    assert_output --partial "summary"
}

@test "a missing decision fails strict" {
    drop_meta "$report" decision
    commit_report "$repo"
    run python3 "$validator" --state "$state" "$report"
    assert_failure
    assert_output --partial "decision"
}

@test "a whitespace-only decision fails strict" {
    edit_row "$report" decision overall ACCEPTED '   '
    commit_report "$repo"
    run python3 "$validator" --state "$state" "$report"
    assert_failure
    assert_output --partial "decision"
}

@test "a missing follow-up fails strict" {
    drop_meta "$report" follow-up
    commit_report "$repo"
    run python3 "$validator" --state "$state" "$report"
    assert_failure
    assert_output --partial "follow-up"
}

@test "a whitespace-only follow-up fails strict" {
    edit_row "$report" follow-up overall RECORDED '   '
    commit_report "$repo"
    run python3 "$validator" --state "$state" "$report"
    assert_failure
    assert_output --partial "follow-up"
}

@test "a rejected decision fails strict" {
    edit_row "$report" decision overall REJECTED 'human rejected the topology'
    commit_report "$repo"
    run python3 "$validator" --state "$state" "$report"
    assert_failure
    assert_output --partial "decision"
}

@test "a proposed decision state fails strict" {
    printf '{"status": "proposed"}\n' \
        >"$state/designs/agent-sandboxes/decisions/root-owned-system-launcher/state.json"
    run python3 "$validator" --state "$state" "$report"
    assert_failure
    assert_output --partial "proposed"
}

@test "a missing spike-pr-merge fails strict" {
    drop_pr "$report"
    commit_report "$repo"
    run python3 "$validator" --state "$state" "$report"
    assert_failure
    assert_output --partial "spike-pr-merge"
}

@test "an invented spike-pr-merge fails strict" {
    sed -i "s/^spike-pr-merge: .*/spike-pr-merge: 0000000000000000000000000000000000000000/" \
        "$report"
    commit_report "$repo"
    run python3 "$validator" --state "$state" "$report"
    assert_failure
    assert_output --partial "spike-pr-merge"
}

@test "a spike-pr-merge outside origin/main fails strict" {
    tree=$(git -C "$repo" rev-parse 'HEAD^{tree}')
    side=$(
        git -C "$repo" -c user.name=fixture -c user.email=fixture@example.invalid \
            commit-tree "$tree" -m side
    )
    sed -i "s/^spike-pr-merge: .*/spike-pr-merge: $side/" "$report"
    commit_report "$repo"
    run python3 "$validator" --state "$state" "$report"
    assert_failure
    assert_output --partial "spike-pr-merge"
}

@test "an uncommitted report fails strict" {
    printf '\nuncommitted note\n' >>"$report"
    run python3 "$validator" --state "$state" "$report"
    assert_failure
    assert_output --partial "uncommitted"
}

@test "a report that is not at origin/main fails strict" {
    printf 'later\n' >"$repo/later"
    git -C "$repo" -c user.name=fixture -c user.email=fixture@example.invalid add later
    git -C "$repo" -c user.name=fixture -c user.email=fixture@example.invalid commit -qm later
    run python3 "$validator" --state "$state" "$report"
    assert_failure
    assert_output --partial "origin/main"
}

@test "the real report records every measurement cell and the summary" {
    # The gated harness proves its scaffold is rejected; the measurement commit
    # turns this into a success assertion once no placeholder remains.
    run python3 "$validator" --measurement "$repo_root/docs/agent-sandbox-spike.md"
    if grep -q $'\tNOT_TESTED\t' "$repo_root/docs/agent-sandbox-spike.md"; then
        assert_failure
        assert_output --partial "NOT_TESTED"
    else
        assert_success
    fi
}

# --- the spike script's static safety contract ------------------------------
# These read the text; none executes a host operation. The measurement itself
# is a human maintenance-window run and is not a CI test.
spike=$repo_root/infra/scripts/agent-sandbox-spike.sh

assert_spike_has() {
    run grep -Fq -- "$1" "$spike"
    assert_success
}

assert_spike_lacks() {
    run bash -c "! grep -Fq -- $(printf '%q' "$1") $(printf '%q' "$spike")"
    assert_success
}

@test "the spike never recursively relabels image or sandbox symlinks" {
    assert_spike_lacks 'chcon -R'
    assert_spike_lacks 'chcon --recursive'
}

@test "the spike script parses, is executable, and emits the exact four-field schema" {
    run bash -n "$spike"
    assert_success
    assert test -x "$spike"
    assert_spike_has 'printf '\''%s\t%s\t%s\tlog=%s %s\n'\'' "$cell" "$HOST" "$status"'
    assert_spike_has 'tr '\''\t\r\n'\'' '\''   '\'''
    assert_spike_has 'tee -a "$ROWS"'
    assert_spike_has 'log=%s'
    assert_spike_has '"$LOG" "$text"'
}

@test "runtime paths are unique root-owned dirs, never a fixed world-writable path" {
    assert_spike_has 'mktemp -d /run/agent-sandbox-spike.XXXXXXXX'
    assert_spike_has 'mktemp -d /var/tmp/agent-sandbox-spike.XXXXXXXX'
    assert_spike_has 'chmod 0700 "$EVIDENCE_DIR"'
    run bash -c "! grep -Eq '(mktemp -d /tmp/|^[^#]*[^a-z]/tmp/agent-sandbox-spike)' '$spike'"
    assert_success
    assert_spike_lacks 'chmod 0777'
}

@test "the launcher is a root-owned system service running rootless podman as agent" {
    assert_spike_has 'systemd-run --quiet --collect --unit="$OUTER_UNIT" --uid="$AGENT"'
    assert_spike_has 'systemd-run --quiet --collect --unit="$NET_HOLDER_UNIT" --uid="$AGENT"'
    assert_spike_has '--property=Type=exec'
    assert_spike_lacks 'sudo podman'
    assert_spike_lacks 'podman --remote'
    assert_spike_lacks '/run/podman/podman.sock --'
    assert_spike_has 'item.startswith(("CONTAINER_HOST=", "DOCKER_HOST="))'
}

@test "maintenance prechecks refuse an active agent workload and never manage it" {
    assert_spike_has 'refusing to arm an agent-UID filter while agent-coding or another agent process is active'
    assert_spike_has 'systemctl --machine="$AGENT@.host" --user is-active agent-coding.service'
    assert_spike_has 'pgrep -u "$AGENT_UID"'
    run bash -c "! grep -Eq '(^|[;&|(])[[:space:]]*systemctl[^#]*--user[^#]*(start|stop|restart|enable|disable)' '$spike'"
    assert_success
    assert_spike_lacks 'loginctl enable-linger'
    assert_spike_lacks 'loginctl disable-linger'
}

@test "the nft filter keys on the agent UID and proves tamper denial and recovery" {
    assert_spike_has 'meta skuid $AGENT_UID'
    assert_spike_has 'nft -f "$RUNDIR/filter.nft"'
    assert_spike_has 'runuser -u "$AGENT" -- nft delete table inet "$TABLE"'
    assert_spike_has 'recovery'
    assert_spike_lacks 'nsenter'
    assert_spike_lacks '--network=pasta'
    assert_spike_lacks 'Network=pasta'
}

@test "the boundary proof is a separate post-restart phase with a mandatory safe path" {
    assert_spike_has 'MODE=boundary'
    assert_spike_has '[[ $path == /* ]]'
    assert_spike_has '[[ -f $path && ! -L $path ]]'
    assert_spike_has '[[ $real != "$repo"/* ]]'
    assert_spike_has 'timeout "$BOUNDARY_TIMEOUT" "$BOUNDARY"'
    assert_spike_has 'record agent-boundary-proof NOT_TESTED'
    assert_spike_has 'agent-coding=$active filter=$filter_clean'
}

@test "cleanup is signal-safe and the watchdog only cleans" {
    assert_spike_has 'trap on_exit EXIT INT TERM'
    assert_spike_has 'nft delete table inet "$TABLE"'
    assert_spike_has 'stop_unit "$OUTER_UNIT"'
    assert_spike_has 'stop_unit "$NET_HOLDER_UNIT"'
    assert_spike_has 'mountpoint -q "$STORE_MNT"'
    assert_spike_has 'losetup -d "$loop"'
    assert_spike_has 'rm -rf -- "$RUNDIR"'
    assert_spike_has '--cleanup-only --watchdog'
    assert_spike_lacks 'kill "$PPID"'
    assert_spike_lacks 'kill -9'
}

@test "the rootless runroot lives under the preserved agent runtime dir" {
    assert_spike_has 'RUNROOT=$XDG_RUNTIME/runroot'
    assert_spike_has '--runroot "$RUNROOT"'
    assert_spike_has 'runroot = "$RUNROOT"'
    assert_spike_lacks '--runroot "$STORE/runroot"'
}

@test "the cache is bounded before the first pull and measured, not inferred" {
    assert_spike_has 'mount -t tmpfs'
    assert_spike_has 'remount,size=128M'
    assert_spike_has 'below-limit'
    assert_spike_has 'over-limit'
    assert_spike_has 'ENOSPC'
    assert_spike_has 'host free'
    assert_spike_lacks 'mkfs.xfs'
    assert_spike_lacks 'xfs_quota'
    assert_spike_lacks 'btrfs quota'
}

@test "the outer environment and config are root-owned and the policy rejects by default" {
    assert_spike_has 'CONTAINERS_CONF="$CONF/containers.conf"'
    assert_spike_has 'CONTAINERS_STORAGE_CONF="$CONF/storage.conf"'
    assert_spike_has 'CONTAINERS_REGISTRIES_CONF="$CONF/registries.conf"'
    assert_spike_has 'PATH=/usr/bin:/bin'
    assert_spike_has '"default":[{"type":"reject"}]'
    assert_spike_has 'podman_agent pull --signature-policy="$CONF/policy.json" "$OUTER_IMAGE"'
    assert_spike_has 'podman_agent pull --signature-policy="$CONF/policy.json" "$BROWSER_IMAGE"'
    assert_spike_has 'nested_podman build --network=host --signature-policy /spike-conf/policy.json'
    assert_spike_lacks '--storage-driver="$DRIVER" --signature-policy="$CONF/policy.json"'
    assert_spike_lacks '--storage-driver=vfs --signature-policy /spike-conf/policy.json'
    assert_spike_has 'chown root:root "$CONF"/*.conf "$CONF/policy.json"'
    assert_spike_has 'registry_repo=$(image_repo "$ref")'
    assert_spike_lacks 'i ref repo'
    assert_spike_lacks '/etc/containers'
    assert_spike_lacks '--privileged'
    assert_spike_lacks '--security-opt label=disable'
}

@test "nested podman uses multi-UID subuids, the bounded cache, and disabled inner cgroups" {
    assert_spike_has 'label=type:container_engine_t'
    assert_spike_has '--security-opt unmask=ALL'
    assert_spike_has 'printf "builder:2001:63535\n" >/etc/subuid'
    assert_spike_has 'printf "builder:2001:63535\n" >/etc/subgid'
    assert_spike_has 'useradd -m -u 2000 -g builder -s /bin/sh builder'
    assert_spike_has 'host_id_for()'
    assert_spike_has 'chgrp "$host_gid" "$STORE"'
    assert_spike_has 'chown "$host_uid:$host_gid" "$STORE/build" "$STORE/nested"'
    assert_spike_has '--storage-driver=vfs'
    assert_spike_has '/store/nested/graph'
    assert_spike_has '--cgroups=disabled'
    assert_spike_has '--tmpfs /dev/mqueue:rw,nosuid,nodev,noexec'
    assert_spike_has 'find "$STORE/nested/graph" -xdev ! -type l'
    assert_spike_has '$STORE/nested/graph/vfs-containers'
    assert_spike_has 'max <= 65535'
    assert_spike_lacks 'Delegate=yes'
}

@test "selinux can emit ACCEPTED_NO_MAC only for its own cell" {
    assert_spike_has 'CELL_OVERRIDE=ACCEPTED_NO_MAC'
    assert_spike_has 'record "$cell" "${CELL_OVERRIDE:-PASS}"'
}

@test "the host-execution negative validates the target before root exec" {
    assert_spike_has 'stat -c %u -- "$target"'
    assert_spike_has 'readlink -f -- "$target"'
    assert_spike_has 'exec "$target"'
    assert_spike_has 'agent-writable candidate'
    assert_spike_has 'root-owned control'
}

@test "the network cell requires a real baseline and never turns a dead endpoint into deny" {
    assert_spike_has 'pre-filter baseline unavailable'
    assert_spike_has 'a dead or refused endpoint is not a deny PASS'
    assert_spike_has 'refused-not-dropped'
    assert_spike_has 'recovery $recovery'
    assert_spike_has 'public-ipv4'
    assert_spike_has 'public-ipv6'
    assert_spike_has 'public-dns'
    assert_spike_has 'host-lan'
    assert_spike_has 'tailnet'
    assert_spike_has 'link-local'
    assert_spike_has 'ula'
    assert_spike_has 'internal-dns'
    assert_spike_has 'PASTA_HOST_IP=169.254.1.2'
    assert_spike_has 'add_listener_target host-lan "$value" "$PASTA_HOST_IP"'
}

@test "the laptop-only cells are guarded to smorespro and no VPN command runs" {
    assert_spike_has 'if [[ $HOST == smorespro ]]'
    assert_spike_has 'measure laptop-packages probe_laptop_packages'
    assert_spike_has 'measure laptop-vpn probe_laptop_vpn'
    assert_spike_has 'systemctl is-active nym-vpnd.service'
    assert_spike_has 'nft list table inet nym'
    assert_spike_lacks 'nym-vpnc'
    assert_spike_lacks 'tailscale up'
    assert_spike_lacks 'tailscale down'
}

@test "the script writes no host /etc, account, home, production store, or secret" {
    run bash -c "! grep -Eq '(>|tee|sed -i)[[:space:]]+/etc/' '$spike'"
    assert_success
    run bash -c "! grep -n 'useradd' '$spike' | grep -vE 'builder|for tool in'"
    assert_success
    assert_spike_lacks 'secrets/'
    assert_spike_lacks 'sops'
    assert_spike_lacks 'openssl rand'
    assert_spike_lacks 'systemctl start agent-coding'
    assert_spike_lacks 'systemctl stop agent-coding'
}

@test "the tmpfs mount root is traversable while the store subdir stays restricted" {
    assert_spike_has 'mount -t tmpfs -o "size=${STORE_QUOTA_MB}M,mode=0755"'
    assert_spike_lacks 'context=system_u:object_r:container_file_t:s0'
    assert_spike_has 'chmod 0755 "$STORE_MNT"'
    assert_spike_has 'chmod 0750 "$STORE"'
    assert_spike_has 'chcon -t container_file_t "$STORE"'
    assert_spike_lacks 'chcon -R'
}

@test "the named rootless bridge is IPv6-enabled with allocated IPv4 and ULA subnets" {
    assert_spike_has 'podman_agent network create --ipv6 --disable-dns "$NET_NAME"'
    assert_spike_lacks '--ipv6-subnet'
    assert_spike_lacks '10.89.0.0/24'
    assert_spike_lacks 'fd00:dead:beef'
    assert_spike_has '--network "$NET_NAME" --dns "$PUBLIC_DNS"'
    assert_spike_has '--tmpfs /dev/mqueue:rw,nosuid,nodev,noexec'
    assert_spike_has '"subnet": *"f[cd][0-9a-f:]+/64"'
}

@test "public allow is outbound only; listeners are private/LAN/tailnet/ULA/link-local" {
    assert_spike_has 'NET_ALLOW=("public-ipv4|$PUBLIC_IPV4_URL"'
    assert_spike_has 'public-dns|dns:$PUBLIC_DNS_NAME@$PUBLIC_DNS'
    assert_spike_has 'start_listener host-loopback 127.0.0.1'
    assert_spike_has '--publish "127.0.0.1:$port:$cport"'
    run bash -c "! grep -Eq 'add_listener_target public' '$spike'"
    assert_success
    assert_spike_has 'fc* | fd* | fe80:*'
    assert_spike_has 'case $value in'
    assert_spike_has '10.* | 192.168.* | 172.1[6-9].*'
    assert_spike_has 'socket.if_nametoindex(scope)'
    assert_spike_has 'add_internal6_cidr()'
    assert_spike_has 'ip -6 -o route show'
    assert_spike_has '--other-net-bind'
    assert_spike_has 'add_listener_target other-net "$OTHER_NET_BIND"'
    assert_spike_has 'LINK_LOCAL_IP=169.254.253.1'
    assert_spike_has 'LINK_LOCAL_CIDR=$LINK_LOCAL_IP/32'
    assert_spike_has 'prepare_link_local'
    assert_spike_has 'add_listener_target link-local "$LINK_LOCAL_IP"'
    assert_spike_has 'ip addr del "$link_addr" dev lo'
    assert_spike_lacks 'nsenter'
}

@test "public and internal DNS are queried from all three layers including Chromium" {
    assert_spike_has 'browser_dns_probe()'
    assert_spike_has 'browser) browser_dns_probe "$name" "$server" ;;'
    assert_spike_has 'grep -qF -- "$PUBLIC_DNS_MARKER" "$out"'
    assert_spike_has 'PUBLIC_DNS_MARKER=${SPIKE_PUBLIC_DNS_MARKER:-Example Domain}'
    run bash -c "! grep -Fq 'dns:* && \$ctx == browser' '$spike'"
    assert_success
    assert_spike_has 'python3 /spike-conf/dns_probe.py'
    assert_spike_has 'busybox nslookup "$name" "$server"'
    assert_spike_has 'agent-spike-inner curl -fsS --max-time "$PROBE_TIMEOUT" "$url"'
}

@test "host socket existence is not a failure; actual outer/inner control mounts are" {
    assert_spike_has 'host_control_mounts()'
    assert_spike_has 'sensitive = ("/run/podman/podman.sock", "/run/user", "/run/systemd/private", "/var/home")'
    assert_spike_has 'not src.startswith(allow)'
    assert_spike_has 'host_control_mounts "$OUTER_NAME"'
    assert_spike_has 'host_control_mounts agent-spike-inner nested'
    run bash -c "! grep -Fq \"! -S /run/podman/podman.sock\" '$spike'"
    assert_success
    assert_spike_has 'planted home user unit ignored'
    assert_spike_has 'agent-spike-planted.service'
    assert_spike_has '$OUTER_UNIT.service.d'
}

@test "capabilities accept empty sets and report only observed residual" {
    assert_spike_has 'if [[ $hex == 0 ]]'
    assert_spike_has 'hostcaps=${hostcaps#=}'
    assert_spike_has 'observed residual=[${residual:-none}]'
    assert_spike_has 'caps_of[$ctx]=$caps'
    run bash -c "! grep -Fq 'residual CAP_SYS_ADMIN/CAP_NET_ADMIN recorded' '$spike'"
    assert_success
}

@test "systemd memory limits use valid uppercase units" {
    assert_spike_has 'MEM_LIMIT=${SPIKE_MEM_LIMIT:-2G}'
    assert_spike_has '--property=MemoryMax=1G'
    assert_spike_lacks 'MemoryMax=1g'
    assert_spike_lacks 'SPIKE_MEM_LIMIT:-2g'
}

@test "limits use the root-owned service cgroup and keep Delegate=no" {
    assert_spike_has '--property=Delegate=no'
    assert_spike_has '--property=Type=exec --property=CPUQuota="$CPU_QUOTA"'
    assert_spike_has 'place_probe_in_cgroup()'
    assert_spike_has 'cpu_quota =~ ^[0-9]+$ && $cpu_period =~ ^[0-9]+$'
    assert_spike_has 'systemctl show -p ControlGroup --value "$OUTER_UNIT"'
    assert_spike_has '/sys/fs/cgroup$cg/memory.max'
    assert_spike_has 'CPU_WORKERS'
    assert_spike_has 'pids.events'
    assert_spike_has 'memory.events'
    assert_spike_has 'CPU_QUOTA=${SPIKE_CPU_QUOTA:-100%}'
    run bash -c "! grep -Fq -- '--memory \"\$MEM_LIMIT\"' '$spike'"
    assert_success
    run bash -c "! grep -Fq -- '--cpus \"\$CPU_LIMIT\"' '$spike'"
    assert_success
    assert_spike_lacks 'Delegate=yes'
}

@test "stock outer/browser tools are verified before the filter and missing tools are NOT_TESTED" {
    assert_spike_has 'OUTER_IMAGE_DEFAULT=quay.io/podman/stable:latest'
    assert_spike_has 'verify_tools()'
    assert_spike_has 'for tool in podman python3 curl useradd'
    assert_spike_has 'command -v chromium || command -v chromium-browser'
    assert_spike_has 'command -v curl >/dev/null 2>&1 && busybox --list | grep -qx nslookup'
    assert_spike_has 'BROWSER_TOOLS_OK=0'
    assert_spike_has 'OUTER_TOOLS_OK=0'
    assert_spike_has 'affected cells are NOT_TESTED'
}

@test "laptop packages expands the pins base and records rootless podman evidence" {
    assert_spike_has 'FEDORA_VERSION=//p'
    assert_spike_has 'owner="quay.io/fedora/fedora-bootc:${fedora}"'
    assert_spike_has 'rootless podman info true'
    assert_spike_has 'agent account present'
}

@test "laptop VPN compares before/after status and host/outer/browser egress" {
    assert_spike_has 'vpn_status()'
    assert_spike_has 'egress_triplet()'
    assert_spike_has 'VPN_BEFORE='
    assert_spike_has 'EGRESS_BEFORE='
    assert_spike_has 'host=outer=browser egress='
    assert_spike_has 'NymVPN active='
    assert_spike_lacks 'nym-vpnc'
}

@test "broker-shape is a recorded evaluation section, not a deployment check" {
    assert_spike_has '## Broker evaluation'
    assert_spike_has 'unyolo'
    assert_spike_has 'octo-sts'
    assert_spike_has 'follow-up input'
    assert_spike_lacks 'systemctl list-unit-files'
    assert_spike_lacks 'a broker deployment exists'
}

@test "watchdog preparation is mandatory and cleanup handles partial startup" {
    assert_spike_has "prepare_watchdog || die 'cleanup watchdog did not start; nothing was armed'"
    assert_spike_has 'podman_agent network rm -f "$NET_NAME"'
    assert_spike_has '[[ -n ${STORE_MNT:-} ]] && mountpoint -q "$STORE_MNT"'
    assert_spike_lacks 'prepare_watchdog || true'
}
