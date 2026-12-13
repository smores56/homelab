#!/usr/bin/env bats
# bats file_tags=core
# The Restic plane against a real repository (SDLC #1121, T3): the real restic
# creates, backs up, tags and reads a local repository in the test's own scratch
# tree, and the plane's own verifier judges it. Nothing here reaches the
# network: the repository is a directory, the password is a file, and the only
# HTTP client in play is a stub that records every call it is asked to make.
#
# What the stubbed matrix used to assert about snapshot shape, tag filtering,
# path sets, freshness and the newer-failed-attempt rule is asserted here
# against restic's own output instead of a JSON fixture.
#
# The repositories are built once, in setup_file, and every test starts from a
# copy: restic init, backup and tag cost ~5s per repository, and paying that per
# test was most of this file's runtime (SDLC #1193).
#
#   bats hosts/server/tests/restic-integration.bats
load ../../../tests/helpers

verify=hosts/server/scripts/restic-verify.sh
init=hosts/server/scripts/restic-init.sh
feeds_drill=hosts/server/scripts/restic-feeds-drill.sh
unit=photos

# service_paths <service>: the recorded path set the storage table names for the
# service, as the snapshot carries it. The verifier compares a snapshot's paths
# against exactly this list, so the fixture backs up this list and no copy of it.
service_paths() {
    (
        # shellcheck source=/dev/null
        source hosts/server/scripts/storage-layout.sh
        service_paths_for "$1"
    )
}

# service_paths_json <service>: the same set as one JSON array.
service_paths_json() {
    local path
    local -a paths=()
    while IFS= read -r path; do paths+=("$path"); done < <(service_paths "$1")
    jq -cn --args '$ARGS.positional' -- "${paths[@]}"
}

# The file's fixture: the secrets both scripts read, the HTTP stub the aggregate
# mode may reach, and one template repository per snapshot shape. All of it is
# built once and only ever read — the tests copy a template, they never build a
# repository of their own unless the case is about building one.
setup_file() {
    command -v restic >/dev/null 2>&1 || skip "restic is not on PATH"
    fixture=$BATS_FILE_TMPDIR/fixture
    secrets=$fixture/secrets
    install -d -m 0700 "$secrets"
    printf 'hunter2\n' >"$secrets/restic-password.yaml"
    chmod 0600 "$secrets/restic-password.yaml"
    install -d -m 0755 "$fixture/bin"

    # The one HTTP client the aggregate mode can reach, and a record of every
    # call: the local mode must never touch it.
    # The sender hands the url to curl through `--config -`, never argv, so the
    # stub reads the config off stdin and records the url it was told to call.
    cat >"$fixture/bin/curl" <<'STUB'
#!/usr/bin/env bash
url= last=
while (($#)); do
    case $1 in
        --config)
            if [[ ${2:-} == - ]]; then cfg=$(cat); else cfg=$(cat -- "${2:-}"); fi
            url=${cfg#url = \"}
            url=${url%\"}
            shift 2
            ;;
        *) last=$1; shift ;;
    esac
done
printf '%s\n' "${url:-$last}" >>"$CURL_LOG"
exit "${STUB_CURL_EXIT:-0}"
STUB
    chmod 0755 "$fixture/bin/curl"

    # The drivers start restic in the pinned image; here the engine is the real
    # binary, so the shared `podman run` stub is a pass-through that execs
    # whatever RESTIC_BIN names for that call. Nothing about the container is
    # asserted in this suite.
    stub_podman "$fixture/bin/podman"

    template=$BATS_FILE_TMPDIR/template
    install -d -m 0755 "$template"
    restic_real=$(readlink -f "$(command -v restic)")
    export fixture secrets template restic_real RESTIC_REAL=$restic_real
    # The template build runs the drivers before any test exists, so the stub
    # gets the real binary here; a test points RESTIC_BIN at its recording copy.
    export RESTIC_BIN=$restic_real
    export PODMAN_BIN=$fixture/bin/podman RESTIC_IMAGE=example.invalid/restic/restic@sha256:test
    export RESTIC_HOST=smortress RUN_ID=ssd-20261206T000000Z STUB_CURL_EXIT=0
    export HOMELAB_SECRETS_DIR=$secrets RESTIC_PASSWORD_FILE=$secrets/restic-password.yaml
    export RESTIC_CACHE_DIR=$BATS_FILE_TMPDIR/cache
    # The host's own retry and deadline knobs are not under test, here or below.
    export RESTIC_ATTEMPTS=1 RESTIC_RETRY_SLEEP_LOCAL=0

    # Two shapes at once: the fresh repository every freshness case starts from,
    # and the same snapshot aged past the maximum age (restic reads a naive
    # --time as local time, so it is built without -u). They are independent
    # trees, so the slower of the two sets the wait.
    (build_template fresh) &
    fresh=$!
    (build_template aged --time "$(date -d "@$(($(date -u +%s) - 9000))" '+%Y-%m-%d %H:%M:%S')") &
    aged=$!
    if ! wait "$fresh"; then fail "the fresh template repository did not build"; fi
    if ! wait "$aged"; then fail "the aged template repository did not build"; fi
}

# build_template <shape> [<restic backup flag>...]: one repository in the file's
# fixture, holding the unit's tree as one verified snapshot. `init` creates it
# the way a first boot does — that is where the create half of the init case
# runs — and the backup is the production shape: chrooted into a scratch root
# whose paths are the table's absolute ones.
build_template() {
    local shape=$1
    shift
    work=$BATS_FILE_TMPDIR/build-$shape
    install -d -m 0755 "$work"
    export RESTIC_BASE=$template/$shape RESTIC_MOUNTINFO=$work/mountinfo
    export STORAGE_MOUNT_ROOT=$work/mounts
    install -d -m 0755 "$RESTIC_BASE/ssd" "$RESTIC_BASE/hdd" "$STORAGE_MOUNT_ROOT"
    printf '36 25 8:1 / %s/ssd rw,relatime - ext4 /dev/sdb1 rw\n' \
        "$RESTIC_BASE" >"$RESTIC_MOUNTINFO"
    if ! "$init" ssd >"$work/init.log" 2>&1 ||
        ! grep -qx "ssd: created $RESTIC_BASE/ssd/restic" "$work/init.log"; then
        printf 'the template init did not create a repository:\n%s\n' \
            "$(cat -- "$work/init.log")" >&2
        return 1
    fi
    back_up ssd "$@" || return 1
    verified_id=$(tag_verified ssd "$sid")
    if [[ -z $verified_id ]]; then
        fail "the template snapshot was not tagged verified: $sid"
        return 1
    fi
    printf '%s\n' "$verified_id" >"$template/$shape.id"
}

# Every test's scratch tree: a copy of a template goes at the path the plane uses
# for a backend, and the durable state tree, the mountpoints and the restic
# wrapper are this test's alone. A mountinfo says each repository root is a
# mountpoint: a test directory is not one, and the verifier must not treat a
# repository under an unmounted root as usable.
setup() {
    work=$BATS_TEST_TMPDIR/work
    state=$work/state
    install -d -m 0700 "$state"
    install -d -m 0755 "$work/restic/ssd" "$work/restic/hdd" "$work/bin" "$work/mounts"
    printf '36 25 8:1 / %s/ssd rw,relatime - ext4 /dev/sdb1 rw\n37 25 8:2 / %s/hdd rw,relatime - ext4 /dev/sda1 rw\n' \
        "$work/restic" "$work/restic" >"$work/mountinfo"

    # The verifier's restic: the real binary behind a record of every call it was
    # asked to make. restic reads a repository's whole index to answer any
    # listing, so a listing the verifier makes without needing it is a cost this
    # suite has to be able to count (SDLC #1193).
    cat >"$work/bin/restic" <<STUB
#!/usr/bin/env bash
printf '%s\n' "\$*" >>"\$RESTIC_CALL_LOG"
exec "$restic_real" "\$@"
STUB
    chmod 0755 "$work/bin/restic"

    export STORAGE_MOUNT_ROOT=$work/mounts RESTIC_BASE=$work/restic
    export RESTIC_STATE_ROOT=$state RESTIC_CACHE_DIR=$work/cache
    export HOMELAB_SECRETS_DIR=$secrets RESTIC_MOUNTINFO=$work/mountinfo
    export RESTIC_PASSWORD_FILE=$secrets/restic-password.yaml
    export RESTIC_CHECK_URL=https://healthcheck.invalid/ping/abc
    printf 'smortress-restic: %s\n' "$RESTIC_CHECK_URL" >"$work/notifications.yaml"
    export DEPLOY_PING_SECRET=$work/notifications.yaml DEPLOY_CURL_BIN=$fixture/bin/curl
    export RESTIC_HOST=smortress RUN_ID=ssd-20261206T000000Z CURL_BIN=$fixture/bin/curl CURL_LOG=$work/curl
    export STUB_CURL_EXIT=0
    export RESTIC_BIN=$work/bin/restic RESTIC_CALL_LOG=$work/restic-calls
    : >"$RESTIC_CALL_LOG"
    # The host's own retry and deadline knobs are not under test; keep a failing
    # verdict from waiting them out.
    export RESTIC_ATTEMPTS=1 RESTIC_RETRY_SLEEP_LOCAL=0
}

# seed_paths <backend>: the service's tree for that backend, at the stable paths
# the storage table names. The recorded path set does not carry the backend, so
# both repositories hold the same paths and each is backed up from its own tree.
seed_paths() {
    local path source service=${backup_unit:-$unit}
    pairs=()
    paths=()
    while IFS= read -r path; do
        source=$work/live$path
        install -d -m 0755 "$source"
        printf 'fixture\n' >"$source/one.txt"
        # A case that needs a shape other than one.txt (the feeds drill) names
        # a function here; every other case leaves it unset.
        [[ -z ${seed_extra:-} ]] || "$seed_extra" "$path" "$source"
        pairs+=("$path" "$source")
        paths+=("$path")
    done < <(service_paths "$service")
}

# back_up <backend> [<restic backup flag>...]: one snapshot of the unit's tree,
# tagged the way the driver tags it. The snapshot id lands in `sid`.
#
# The recorded paths are absolute (/photos, /lib/immich/postgres) and this
# machine's / is read-only, so restic runs chrooted into a scratch root where
# they exist — the same shape production gives it with the container's bind mounts.
# The repository goes in and comes back out around the run.
#
# The run's own stderr is kept: unshare, chroot and restic each report why they
# stopped there, and a discarded stderr turns any of them into a silent empty
# snapshot id that names no cause.
back_up() {
    local backend=$1
    shift
    seed_paths "$backend"
    local root=$work/root-$backend i stage source rc=0
    local json=$work/backup-$backend.json stderr=$work/backup-$backend.log why
    rm -rf "$root"
    install -d -m 0755 "$root/tmp"
    cp -- "$(readlink -f "$(command -v restic)")" "$root/restic"
    for ((i = 0; i < ${#pairs[@]}; i += 2)); do
        stage=${pairs[i]}
        source=${pairs[i + 1]}
        install -d -m 0755 "$root$(dirname -- "$stage")"
        cp -a -- "$source" "$root$stage"
    done
    cp -a -- "$RESTIC_BASE/$backend/restic" "$root/repo"
    unshare --map-root-user \
        env -u RESTIC_PASSWORD_FILE -u RESTIC_CACHE_DIR -u RESTIC_REPOSITORY \
        TMPDIR=/tmp RESTIC_PASSWORD="$(cat -- "$RESTIC_PASSWORD_FILE")" \
        chroot "$root" /restic --no-cache -r /repo backup \
        --host "$RESTIC_HOST" --tag "run:$RUN_ID" --tag "unit:$unit" \
        --tag "host:$RESTIC_HOST" --json "$@" "${paths[@]}" 2>"$stderr" >"$json" || rc=$?
    sid=$(jq -r 'select(.message_type == "summary") | .snapshot_id' "$json")
    rm -rf -- "$RESTIC_BASE/$backend/restic"
    cp -a -- "$root/repo" "$RESTIC_BASE/$backend/restic"
    rm -rf -- "$root"
    if [[ -z $sid ]]; then
        why=$(cat -- "$stderr" "$json")
        fail "backing up $backend wrote no snapshot (exit $rc): $why"
    fi
}

# tag_verified <backend> <snapshot>: the plane's tag step. `restic tag` rewrites
# the snapshot, so the id it returns is the one the repository holds afterwards.
tag_verified() {
    restic -r "$RESTIC_BASE/$1/restic" tag --add verified "$2" >/dev/null 2>&1
    restic -r "$RESTIC_BASE/$1/restic" snapshots --json --no-lock \
        --host "$RESTIC_HOST" --tag "unit:$unit,verified" 2>/dev/null |
        jq -r '.[0].id // empty'
}

# tag_verified_tree <backend> <snapshot> <paths-json>: tag a snapshot verified and
# read back the id restic rewrote it to, selecting it by the path set it archives.
# A repository can hold more than one verified snapshot of the unit, so the id it
# was tagged under is not what names it afterwards.
tag_verified_tree() {
    restic -r "$RESTIC_BASE/$1/restic" tag --add verified "$2" >/dev/null 2>&1
    restic -r "$RESTIC_BASE/$1/restic" snapshots --json --no-lock 2>/dev/null |
        jq -r --argjson p "$3" '[.[] | select((.paths | sort) == ($p | sort))] | last | .id // empty'
}

# template_repository <backend> [<shape>]: this test's copy of a template
# repository, with the verified snapshot id in `verified_id`. The copy is the
# point: init, backup and tag ran once, in setup_file.
template_repository() {
    local backend=$1 shape=${2:-fresh}
    install -d -m 0755 "$RESTIC_BASE/$backend"
    cp -a -- "$template/$shape/ssd/restic" "$RESTIC_BASE/$backend/restic"
    verified_id=$(cat -- "$template/$shape.id")
}

# seed_state <backend> <service> <result> <snapshot>: the durable state and
# journal a run with that result leaves, for the one service under test. The
# path set is the table's, which is what a successful run records, and the run
# is the id the fixture's snapshots carry.
seed_state() {
    local backend=$1 name=$2 result=$3 snap=$4 now
    now=$(date -u +%Y-%m-%dT%H:%M:%SZ)
    install -d -m 0700 "$state/state" "$state/journal"
    jq -n --arg b "$backend" --arg s "$name" --arg now "$now" \
        --arg result "$result" --arg snap "$snap" --arg run "$RUN_ID" \
        --argjson p "$(service_paths_json "$name")" '
        {schema: 3, backend: $b, service: $s, host: "smortress",
         repository: "test", paths: $p, run: $run,
         last_attempt: {n: 1, start: $now, end: $now, exit: 0, run: $run,
                        result: $result, reason: (if $result == "success" then "" else "exit-3" end),
                        snapshot: (if $result == "success" then $snap else null end)},
         last_success: (if $result == "success" then {end: $now, snapshot: $snap, run: $run} else null end),
         final: (if $result == "success" then {end: $now, snapshot: $snap} else null end),
         pending_reap: []}' >"$state/state/$backend-$name.json"
    jq -cn --arg result "$result" --arg snap "$snap" --arg run "$RUN_ID" '
        {schema: 3, attempt: 1, result: $result, run: $run,
         snapshot: (if $result == "success" then $snap else null end)}' \
        >"$state/journal/$backend-$name.jsonl"
}

# page_entry <file> [<absent_since>] [<absence_reason>]: one feed ledger entry,
# carrying the file's real sha256 and size, so a restored page is checked against
# the bytes the ledger recorded rather than a placeholder.
page_entry() {
    local file=$1 absent=${2-} reason=${3-} sha size
    sha=$(sha256sum "$file" | cut -d' ' -f1)
    size=$(wc -c <"$file" | tr -d '[:space:]')
    jq -cn --arg sha "$sha" --argjson size "$size" --arg absent "$absent" \
        --arg reason "$reason" '
        {sha256: $sha, size: $size, present: true,
         absent_since: (if $absent == "" then null else $absent end),
         absence_reason: (if $reason == "" then null else $reason end),
         metadata: {}}'
}

# seed_feeds_tree <stage> <source>: the tree the feeds unit holds. Its three
# paths are three datasets (SDLC #1267): mail pages under raw/email, calendar
# pages under raw/calendar, and only the ledgers under state/agent-feeds. The
# table lists the page datasets before the state one, so the state row records
# the bytes it just seeded. Calendar keeps one event the provider still lists and
# one it stopped listing (present, with absent_since and a reason); mail keeps a
# folder ledger and the mailbox document that must agree with it. Nothing here is
# a fixture-only shape: the drill reads the same fields the collectors write.
seed_feeds_tree() {
    local stage=$1 root=$2 live carried a b
    case $stage in
    /raw/email)
        # The mail pages are content-addressed: a folder ledger records the
        # address each message lives at, so the tree has a year directory and no
        # per-folder one.
        install -d -m 0755 "$root/2025"
        printf 'From: one@example.invalid\r\nSubject: one\r\n\r\nbody one\r\n' \
            >"$root/2025/20250603T080000Z-1111111111111111.eml"
        printf 'From: two@example.invalid\r\nSubject: two\r\n\r\nbody two\r\n' \
            >"$root/2025/20250603T120000Z-2222222222222222.eml"
        feeds_email=$root
        ;;
    /raw/calendar)
        install -d -m 0755 "$root/events"
        printf 'BEGIN:VCALENDAR\r\nVERSION:2.0\r\nUID:evt-1\r\nSUMMARY:listed\r\nEND:VCALENDAR\r\n' \
            >"$root/events/evt-1.ics"
        printf 'BEGIN:VCALENDAR\r\nVERSION:2.0\r\nUID:evt-2\r\nSUMMARY:carried\r\nEND:VCALENDAR\r\n' \
            >"$root/events/evt-2.ics"
        feeds_calendar=$root
        ;;
    /state/agent/feeds)
        [[ -n ${feeds_email:-} && -n ${feeds_calendar:-} ]] ||
            fail "the table seeded the feeds state before its page datasets"
        install -d -m 0755 "$root/calendar" "$root/mail/INBOX"

        live=$(page_entry "$feeds_calendar/events/evt-1.ics")
        carried=$(page_entry "$feeds_calendar/events/evt-2.ics" \
            2026-11-30T00:00:00Z provider-supplies-no-tombstone)
        jq -cn --argjson live "$live" --argjson carried "$carried" '
        {source_id: "thundermail.calendar", run_at: "2026-11-30T00:00:00Z",
         watermark: {cursor: "fixture"},
         counts: {objects: 2, written: 1, carried: 1, deleted: 0},
         pages: {"events/evt-1.ics": $live, "events/evt-2.ics": $carried}}' \
            >"$root/calendar/state.json"

        a=$(page_entry "$feeds_email/2025/20250603T080000Z-1111111111111111.eml")
        b=$(page_entry "$feeds_email/2025/20250603T120000Z-2222222222222222.eml")
        jq -cn --argjson a "$a" --argjson b "$b" '
        {source_id: "thundermail.mail", run_at: "2026-11-30T00:00:00Z",
         watermark: {uidvalidity: 1, uid: 2},
         counts: {objects: 2, written: 0, carried: 2, deleted: 0},
         pages: {"1": ($a + {address: "2025/20250603T080000Z-1111111111111111.eml"}),
                 "2": ($b + {address: "2025/20250603T120000Z-2222222222222222.eml"})}}' \
            >"$root/mail/INBOX/state.json"

        jq -cn '
        {run_at: "2026-11-30T00:00:00Z", ok: true,
         folders: {INBOX: {uidvalidity: 1, uid: 2, objects: 2,
                           run_at: "2026-11-30T00:00:00Z"}},
         absent_folders: {}}' >"$root/mail/state.json"
        ;;
    esac
}

# feeds_backup: this test's SSD repository holds one verified feeds snapshot,
# built from the feeds tree. Sets `verified_id`. `unit` is feeds for the rest of
# the test: the storage table names the paths and the driver's tag follows it.
feeds_backup() {
    unit=feeds
    seed_extra=seed_feeds_tree
    template_repository ssd
    back_up ssd
    unset seed_extra
    verified_id=$(tag_verified_tree ssd "$sid" "$(service_paths_json feeds)")
    [[ -n $verified_id ]] || fail "the feeds snapshot was not tagged verified: $sid"
}

# feeds_snapshot: feeds_backup, then restore it the way the runbook drill does.
# The unit holds three paths, so the drill reads the whole restore target and
# finds the ledgers and the two page trees under it.
feeds_snapshot() {
    feeds_backup
    install -d -m 0755 "$work/drill"
    # The backup runs as root in a user namespace, so the snapshot records
    # root-owned files. Restore the same way: an unprivileged restore cannot
    # lchown them and exits 1.
    unshare --map-root-user restic -r "$RESTIC_BASE/ssd/restic" restore "$verified_id" \
        --target "$work/drill" --no-lock >/dev/null 2>&1 ||
        fail "restic could not restore the feeds snapshot"
    drill_root=$work/drill
}

# unit_directive <file> <key>: one systemd directive's value with continuation
# lines joined, the way the driver's After=/Wants= span several lines.
unit_directive() {
    awk -v key="$2" '
        $0 ~ "^" key "=" { on = 1; sub("^" key "=", "") }
        on { printf "%s ", $0; if ($0 !~ /\\[[:space:]]*$/) exit }' "$1"
}

verify_local() { # the gate's question: one read-only query per backend
    rc=0
    out=$("$verify" --local --json 2>"$work/verify-stderr") || rc=$?
}

verify_plane() { # the hourly evaluation, with the HTTP client stubbed
    rc=0
    out=$("$verify" "$@" 2>&1) || rc=$?
}

# listings <backend>: how many snapshot listings the verifier asked that
# backend's repository for. A listing is restic reading the repository's index,
# which is the same read whatever tag filter it carries.
# The engine puts --retry-lock between the repository and the subcommand.
listings() { count_in "$RESTIC_CALL_LOG" "/$1/restic .* snapshots"; }

# every_service: the service names of the storage table, one per line.
every_service() {
    (
        # shellcheck source=/dev/null
        source hosts/server/scripts/storage-layout.sh
        printf '%s\n' "${services[@]}"
    )
}

# every_hourly_service: the services the local (hourly) repositories cover.
every_hourly_service() {
    (
        # shellcheck source=/dev/null
        source hosts/server/scripts/storage-layout.sh
        local service
        for service in "${services[@]}"; do
            [[ $(service_cadence_for "$service") == hourly ]] && printf '%s\n' "$service"
        done
    )
}

# The create half of this case is the template build in setup_file: it runs this
# same script against an absent repository, and every test below starts from what
# it created. What is left is the second boot, which must leave the repository
# it finds alone.
@test "init finds an existing repository and never re-initialises one" {
    template_repository ssd
    id=$(restic -r "$RESTIC_BASE/ssd/restic" cat config 2>/dev/null | jq -r '.id // empty')
    assert_equal "${#id}" 64

    run "$init" ssd
    assert_success
    assert_output --partial "already initialised"
    assert_equal "$(restic -r "$RESTIC_BASE/ssd/restic" cat config 2>/dev/null | jq -r '.id')" "$id"
}

@test "init refuses a repository root that is not mounted" {
    : >"$work/mountinfo"
    run "$init" ssd
    assert_failure
    assert_output --partial "is not a mountpoint"
    if [[ -e $RESTIC_BASE/ssd/restic ]]; then
        fail "a repository was created under an unmounted root"
    fi
}

@test "the unit's tree backs up and the snapshot tags verified" {
    template_repository ssd
    listed=$(restic -r "$RESTIC_BASE/ssd/restic" snapshots --json --no-lock \
        --host "$RESTIC_HOST" --tag "unit:$unit,verified" 2>/dev/null)
    assert_equal "$(jq -r 'length' <<<"$listed")" 1
    assert_equal "$(jq -r '.[0].id' <<<"$listed")" "$verified_id"
    assert_equal "$(jq -r '.[0].tags | sort | join(",")' <<<"$listed")" \
        "host:$RESTIC_HOST,run:$RUN_ID,unit:$unit,verified"
    assert_equal "$(jq -c '.[0].paths | sort' <<<"$listed")" \
        "$(service_paths "$unit" | jq -R . | jq -s -c 'sort')"
}

@test "the verifier reports the tagged snapshot fresh on both local repositories" {
    template_repository ssd
    ssd_id=$verified_id
    template_repository hdd
    hdd_id=$verified_id
    : >"$CURL_LOG"

    verify_local
    assert_equal "$rc" 0
    assert_equal "$(jq -r '.ssd.usable' <<<"$out")" true
    assert_equal "$(jq -r '.hdd.usable' <<<"$out")" true
    assert_equal "$(jq -r '.ssd.services.photos.fresh' <<<"$out")" true
    assert_equal "$(jq -r '.ssd.services.photos.reason' <<<"$out")" ok
    assert_equal "$(jq -r '.ssd.services.photos.snapshot' <<<"$out")" "$ssd_id"
    assert_equal "$(jq -r '.hdd.services.photos.snapshot' <<<"$out")" "$hdd_id"
    # Every hourly service of the table is answered, and only the two local
    # repositories are in the payload.
    assert_equal "$(jq -r '.ssd.services | length' <<<"$out")" \
        "$(every_hourly_service | wc -l)"
    assert_equal "$(jq -r 'has("r2")' <<<"$out")" false
    # Read-only: the query never reached the HTTP client, and needs no URL.
    if [[ -s $CURL_LOG ]]; then
        fail "the local query pinged: $(cat "$CURL_LOG")"
    fi
}

@test "a verified snapshot past the maximum age is a stale verdict, not a failure" {
    template_repository ssd aged

    verify_local
    assert_equal "$rc" 0
    assert_equal "$(jq -r '.ssd.services.photos.fresh' <<<"$out")" false
    assert_equal "$(jq -r '.ssd.services.photos.reason' <<<"$out")" stale
    assert_equal "$(jq -r '.ssd.services.photos.snapshot' <<<"$out")" "$verified_id"
}

@test "a newer unverified attempt is not fresh and the verified snapshot still stands" {
    template_repository ssd
    # The failed attempt of a later run: restic wrote a snapshot, the run never
    # tagged it verified, so it is not a recovery point.
    back_up ssd
    newer_id=$sid
    if [[ $newer_id == "$verified_id" ]]; then
        fail "the second attempt did not write a new snapshot"
    fi

    verify_local
    assert_equal "$rc" 0
    assert_equal "$(jq -r '.ssd.services.photos.fresh' <<<"$out")" false
    assert_equal "$(jq -r '.ssd.services.photos.reason' <<<"$out")" unverified
    # The newest snapshot is what the verdict names: an older verified one does
    # not excuse a newer run that did not pass.
    assert_equal "$(jq -r '.ssd.services.photos.snapshot' <<<"$out")" "$newer_id"
    # The verifier's own filter still offers exactly one recovery point.
    assert_equal "$(restic -r "$RESTIC_BASE/ssd/restic" snapshots --json --no-lock \
        --host "$RESTIC_HOST" --tag "unit:$unit,verified" 2>/dev/null |
        jq -r 'length')" 1
    assert_equal "$(restic -r "$RESTIC_BASE/ssd/restic" snapshots --json --no-lock \
        --host "$RESTIC_HOST" --tag "unit:$unit,verified" 2>/dev/null |
        jq -r '.[0].id')" "$verified_id"
}

@test "a healthy service verifies in the aggregate evaluation" {
    template_repository ssd
    seed_state ssd "$unit" success "$verified_id"

    verify_plane --no-ping
    assert_contains "$out" "ok   ssd/$unit snapshot $verified_id"
}

# The hourly run judges every service of every backend against the repository.
# One listing answers all of them: restic reads the whole index for a listing
# whatever the tag filter, so a listing per service is the same read repeated
# once per service — a dozen services, 2 local repositories, every hour
# (SDLC #1193).
@test "one listing per backend answers every service" {
    template_repository ssd
    ssd_id=$verified_id
    template_repository hdd
    hdd_id=$verified_id
    # Every hourly service of the table has durable state against the SSD
    # repository. The ones the template holds no snapshot for are judged from the
    # same listing and fail closed, which is what proves they were judged and not
    # skipped.
    for name in $(every_hourly_service); do
        seed_state ssd "$name" success "$ssd_id"
    done
    seed_state hdd "$unit" success "$hdd_id"
    : >"$RESTIC_CALL_LOG"

    verify_plane --no-ping
    assert_equal "$(listings ssd)" 1
    assert_equal "$(listings hdd)" 1
    assert_contains "$out" "ok   ssd/$unit snapshot $ssd_id"
    # Every verdict the per-service listings gave is still reported from the one.
    for name in $(every_hourly_service); do
        assert_contains "$out" "ssd/$name"
    done
    # The services the template holds no snapshot for hold another service's
    # tree, and that still fails the path-set rule the partition must not have
    # traded away.
    assert_equal "$(grep -c 'recorded snapshot .* is not in ' <<<"$out")" \
        "$(($(every_hourly_service | wc -l) - 1))"
}

@test "a newer failed attempt fails the plane even with a recent success" {
    template_repository ssd
    back_up ssd
    # The recorded run is the failed one: its exit 3 left an untagged snapshot.
    seed_state ssd "$unit" failure ""
    jq '.last_attempt = {n: 2, start: .last_success.end, end: .last_success.end,
        exit: 3, result: "failure", reason: "exit-3", snapshot: null}
        | .last_success = {end: .last_success.end, snapshot: $s}
        | .final = .last_success' --arg s "$verified_id" \
        "$state/state/ssd-$unit.json" >"$state/state/ssd-$unit.json.tmp" &&
        mv "$state/state/ssd-$unit.json.tmp" "$state/state/ssd-$unit.json"
    jq -cn '{schema: 2, attempt: 2, result: "failure", snapshot: null}' \
        >>"$state/journal/ssd-$unit.jsonl"
    verify_plane
    assert_not_equal "$rc" 0
    assert_contains "$out" "ssd/$unit: latest attempt is failure (exit-3)"
    # The failure is reported to the check, and the success ping never fires.
    assert_contains "$(cat "$CURL_LOG")" "$RESTIC_CHECK_URL/fail"
    if grep -qx "$RESTIC_CHECK_URL" "$CURL_LOG"; then
        fail "the success check was pinged while a destination is failing"
    fi
}

@test "a verified snapshot of the wrong path set fails the unit" {
    template_repository ssd
    # A snapshot tagged and verified like a recovery point, but archiving another
    # unit's tree: what the storage table names for this unit is what it must
    # hold, and an accepted wrong path set would restore the wrong data.
    backup_unit=books back_up ssd
    verified_id=$(tag_verified_tree ssd "$sid" "$(service_paths_json books)")
    [[ -n $verified_id ]] || fail "the books snapshot was not tagged verified: $sid"
    seed_state ssd "$unit" success "$verified_id"

    verify_plane --no-ping
    assert_not_equal "$rc" 0
    assert_contains "$out" "ssd/$unit: snapshot $verified_id fails checks"
}

@test "a recorded snapshot the repository does not hold fails" {
    template_repository ssd
    seed_state ssd "$unit" success "$(printf 'deadbeef%.0s' {1..8})"

    verify_plane --no-ping
    assert_not_equal "$rc" 0
    assert_contains "$out" "ssd/$unit: recorded snapshot deadbeef"
    assert_contains "$out" "is not in $RESTIC_BASE/ssd/restic"
}

@test "a run that never completed expires" {
    seed_state ssd "$unit" success "$(printf 'deadbeef%.0s' {1..8})"
    jq '.last_attempt = {n: 2, result: "running",
        start: "2000-01-01T00:00:00Z", end: null, exit: null,
        reason: "", snapshot: null}' "$state/state/ssd-$unit.json" \
        >"$state/state/ssd-$unit.json.tmp" &&
        mv "$state/state/ssd-$unit.json.tmp" "$state/state/ssd-$unit.json"

    verify_plane --no-ping
    assert_contains "$out" "ssd/$unit: run started 2000-01-01T00:00:00Z never completed"
}

@test "a first upload inside its own window is not called dead" {
    seed_state ssd "$unit" success "$(printf 'deadbeef%.0s' {1..8})"
    jq --arg start "$(date -u -d "@$(($(date -u +%s) - 6000))" +%Y-%m-%dT%H:%M:%SZ)" '
        .last_attempt = {n: 2, result: "running", start: $start, end: null,
                         exit: null, reason: "", snapshot: null}
        | .last_success = null | .final = null' "$state/state/ssd-$unit.json" \
        >"$state/state/ssd-$unit.json.tmp" &&
        mv "$state/state/ssd-$unit.json.tmp" "$state/state/ssd-$unit.json"

    verify_plane --no-ping
    if grep -q "ssd/$unit: run started .* never completed" <<<"$out"; then
        fail "a legal first upload was called dead" "$out"
    fi
}

@test "missing status state fails closed" {
    verify_plane --no-ping
    assert_not_equal "$rc" 0
    assert_contains "$out" "no status state at $state/state/ssd-$unit.json"
}

@test "an absent local repository is unusable while the other keeps answering" {
    template_repository hdd

    verify_local
    assert_equal "$rc" 0
    assert_equal "$(jq -r '.ssd.usable' <<<"$out")" false
    assert_equal "$(jq -r '.ssd.services.photos.fresh' <<<"$out")" false
    assert_equal "$(jq -r '.ssd.services.photos.reason' <<<"$out")" repository-unusable
    assert_equal "$(jq -r '.hdd.usable' <<<"$out")" true
    assert_equal "$(jq -r '.hdd.services.photos.fresh' <<<"$out")" true
}

@test "an uncreatable cache is a verdict, not a crash" {
    template_repository ssd

    rc=0
    out=$(RESTIC_CACHE_DIR=/proc/restic-cache "$verify" --local --json \
        2>"$work/cache-stderr") || rc=$?
    assert_equal "$rc" 0
    # The verdict stays the JSON document a consumer parses.
    assert_equal "$(jq -r '.ssd.usable' <<<"$out")" false
    assert_equal "$(jq -r '.ssd.services.photos.reason' <<<"$out")" repository-unusable
    assert_contains "$(cat "$work/cache-stderr")" 'cannot create the restic cache'
}

@test "the local query cannot answer without a state tree" {
    template_repository ssd
    export RESTIC_STATE_ROOT=$work/absent

    verify_local
    assert_not_equal "$rc" 0
    assert_contains "$(cat "$work/verify-stderr")" 'cannot answer the gate'
}

@test "the two modes' flags are exclusive" {
    run "$verify" --local
    assert_equal "$status" 2
    run "$verify" --json
    assert_equal "$status" 2
}

# Mail and calendar pages are raw datasets; the collector's ledgers stay in
# the feeds dataset. The unit restores all three to one point in time
# (design #1204, #1267).
@test "feeds is the feeds dataset's own restore unit" {
    assert_equal "$(service_paths feeds)" $'/raw/email\n/raw/calendar\n/state/agent/feeds'
}

# A unit is only in the plane if the driver waits for its dataset and a timer
# drives the driver. The timers are per backend, so all three cover the new unit.
@test "the backup driver and every timer carry the feeds readiness instance" {
    service_unit=hosts/server/units/systemd/restic-backup@.service
    for key in After Wants; do
        for instance in raw-email raw-calendar state cache; do
            assert_contains "$(unit_directive "$service_unit" "$key")" \
                "zfs-ready@$instance.service"
        done
    done
    assert_contains "$(grep '^ExecStartPre=' "$service_unit")" \
        '/usr/libexec/run-lifecycle begin %i'
    assert_contains "$(grep '^ExecStopPost=' "$service_unit")" \
        '/usr/libexec/run-lifecycle stop %i'
    assert_contains "$(grep '^ExecStart=' "$service_unit")" \
        '/usr/libexec/restic-backup %i'

    for backend in ssd hdd r2; do
        timer=hosts/server/units/systemd/restic-backup-$backend.timer
        assert_equal "$(grep -cE "^Unit=restic-backup@${backend}\\.service$" "$timer")" 1
    done
}

# The verifier judges each unit from the `unit:` tag on its snapshots. A feeds
# snapshot tagged like another unit, or holding another unit's paths, is not a
# recovery point for the feed the agent reads.
@test "the verifier judges a verified feeds snapshot fresh" {
    feeds_backup
    seed_state ssd feeds success "$verified_id"

    verify_local
    assert_equal "$rc" 0
    assert_equal "$(jq -r '.ssd.services.feeds.fresh' <<<"$out")" true
    assert_equal "$(jq -r '.ssd.services.feeds.snapshot' <<<"$out")" "$verified_id"
}

# The runbook drill is the only place an operator restores a feed by hand. It
# must restore the feeds unit first and then read the restored tree with the
# assertions this suite drives, not a paragraph claiming the marks survive.
@test "the runbook's feeds drill restores the unit before it reads it" {
    runbook=hosts/server/runbook.md
    assert grep -qF 'restic-restore-drill ssd feeds' "$runbook"
    assert grep -qF 'restic-feeds-drill' "$runbook"
}

# (a) A page the provider stopped listing keeps its bytes and its marks, in the
# raw dataset beside the ledger that marks it. The drill proves a restore of the
# feeds unit still carries absent_since and one of the three reasons, and that
# the page in raw/calendar still matches the ledger.
@test "the feeds drill reads a carried page's absence markers" {
    feeds_snapshot

    run bash "$feeds_drill" "$drill_root"
    assert_success
    assert_output --partial "calendar/events/evt-2.ics: present, absent_since 2026-11-30T00:00:00Z"
    assert_output --partial "provider-supplies-no-tombstone"

    # The drill bites: an empty absent_since is not a mark a reader can trust.
    jq '.pages["events/evt-2.ics"].absent_since = ""' \
        "$drill_root/state/agent/feeds/calendar/state.json" >"$work/broken.json" &&
        mv "$work/broken.json" "$drill_root/state/agent/feeds/calendar/state.json"
    run bash "$feeds_drill" "$drill_root"
    assert_failure
    assert_output --partial "calendar/events/evt-2.ics"
}

# (a2) The marks are the ledger's; the bytes are the raw dataset's. A restore
# that kept one and lost the other is not a recovery point, so a page whose
# bytes moved out from under the ledger fails the same drill.
@test "the feeds drill reads the carried page's bytes from raw/calendar" {
    feeds_snapshot

    printf 'BEGIN:VCALENDAR\r\nVERSION:2.0\r\nUID:evt-2\r\nSUMMARY:edited\r\nEND:VCALENDAR\r\n' \
        >"$drill_root/raw/calendar/events/evt-2.ics"
    run bash "$feeds_drill" "$drill_root"
    assert_failure
    assert_output --partial "does not match the ledger"
}

# (b) A folder ledger speaks for its folder and the mailbox document speaks for
# the mailbox, so one alone proves nothing about the other. The drill requires
# them to agree on objects and uid for the folder it checks, and reads the
# folder's page bytes out of raw/email.
@test "the feeds drill requires the mail folder ledger to agree with the mailbox document" {
    feeds_snapshot

    run bash "$feeds_drill" "$drill_root"
    assert_success
    assert_output --partial "mail/INBOX/2025/20250603T080000Z-1111111111111111.eml: bytes"
    assert_output --partial "matches the folder ledger"
    assert_output --partial "mail/INBOX: folder ledger and mailbox document agree on objects 2, uid 2"

    # The drill bites: a mailbox document that counts differently is a restore
    # whose two truths disagree.
    jq '.folders.INBOX.objects = 3' "$drill_root/state/agent/feeds/mail/state.json" >"$work/broken.json" &&
        mv "$work/broken.json" "$drill_root/state/agent/feeds/mail/state.json"
    run bash "$feeds_drill" "$drill_root"
    assert_failure
    assert_output --partial "counts.objects 2, mailbox document 3"

    jq '.folders.INBOX.objects = 2 | .folders.INBOX.uid = 9' \
        "$drill_root/state/agent/feeds/mail/state.json" >"$work/broken.json" &&
        mv "$work/broken.json" "$drill_root/state/agent/feeds/mail/state.json"
    run bash "$feeds_drill" "$drill_root"
    assert_failure
    assert_output --partial "watermark.uid 2, mailbox document 9"
}

# (b2) The mail ledger names each page by the provider's key and records the
# address its bytes live at; the bytes are the raw dataset's. A page the ledger
# records but the raw tree lost is the same fault as a calendar page that changed.
@test "the feeds drill reads the mail folder's page bytes from raw/email" {
    feeds_snapshot

    printf 'From: one@example.invalid\r\nSubject: edited\r\n\r\nbody one\r\n' \
        >"$drill_root/raw/email/2025/20250603T080000Z-1111111111111111.eml"
    run bash "$feeds_drill" "$drill_root"
    assert_failure
    assert_output --partial "mail/INBOX/2025/20250603T080000Z-1111111111111111.eml"
}
