#!/usr/bin/env bats
# bats file_tags=deploy
# The sysext updater (SDLC #1234, T4): one release asset is the runtime plane.
#
# The host trusts the sha256 published beside the image, installs it atomically,
# and lets systemd-sysext verify the verity signature at merge. A merge that
# fails pages and leaves the previous image beside the new one; nothing probes
# the plane afterwards, because a boot that is unprepared is the safe failure and
# a half-swapped one is not.
#
# Applying the plane is a pass of its own (SDLC #1246): the reload, the verify and
# the start of the units the extension ships run on a night the digest did not
# move, and at boot through `--boot`, which merges what the timer installed and
# fetches nothing.
#
#   bats tests/deploy/sysext-update.bats
load ../helpers

updater=scripts/sysext-update.sh

setup() {
    stub=$BATS_TEST_TMPDIR/stub
    install -d "$stub" "$BATS_TEST_TMPDIR/ext" "$BATS_TEST_TMPDIR/release"
    install -d "$BATS_TEST_TMPDIR/state"/{enabled,active,fail,stopfail,verifyfail,triggered}
    log=$BATS_TEST_TMPDIR/calls
    : >"$log"
    # curl serves the release directory by path, so a test says what was
    # published and the updater sees a normal fetch.
    cat >"$stub/curl" <<'EOF'
#!/usr/bin/env bash
printf 'curl %s\n' "${*}" >>"$STUB_LOG"
out='' url=''
while (($#)); do
    case $1 in
        -o)
            out=$2
            shift 2
            ;;
        -*)
            shift
            ;;
        *)
            url=$1
            shift
            ;;
    esac
done
file=${url##*/}
[[ -f $STUB_RELEASE/$file ]] || exit 22
cp "$STUB_RELEASE/$file" "$out"
EOF
    cat >"$stub/systemd-sysext" <<'EOF'
#!/usr/bin/env bash
printf 'systemd-sysext %s\n' "${*}" >>"$STUB_LOG"
# A merge replaces what is under /usr, so a test that says what the release
# ships has this stub land that manifest: the list the run read before the merge
# is the payload that is going away.
[[ -n ${STUB_MERGED_UNITS:-} ]] && cp -- "$STUB_MERGED_UNITS" "$SYSEXT_UNITS_FILE"
exit "${STUB_MERGE_RC:-0}"
EOF
    # systemd state is a directory per answer: a file named for the unit is that
    # answer. Nothing else is enabled, running, or broken.
    cat >"$stub/systemctl" <<'EOF'
#!/usr/bin/env bash
printf 'systemctl %s\n' "${*}" >>"$STUB_LOG"
verb=$1
shift
if [[ $verb == show ]]; then
    prop='' unit=''
    while (($#)); do
        case $1 in
            -p) prop=$2; shift 2 ;;
            --value) shift ;;
            *) unit=$1; shift ;;
        esac
    done
    [[ $prop == TriggeredBy && -f $STUB_UNIT_STATE/triggered/$unit ]] &&
        cat "$STUB_UNIT_STATE/triggered/$unit"
    exit 0
fi
while (($#)) && [[ $1 == -* ]]; do
    shift
done
case $verb in
    is-enabled) [[ -e $STUB_UNIT_STATE/enabled/${1:-} ]] ;;
    is-active) [[ -e $STUB_UNIT_STATE/active/${1:-} ]] ;;
    start) [[ ! -e $STUB_UNIT_STATE/fail/${1:-} ]] ;;
    stop) [[ ! -e $STUB_UNIT_STATE/stopfail/${1:-} ]] ;;
    *) exit 0 ;;
esac
EOF
    # systemd-analyze parses a unit the way PID 1 would; a file named for the
    # unit is a unit that does not verify, and nothing else does.
    cat >"$stub/systemd-analyze" <<'EOF'
#!/usr/bin/env bash
printf 'systemd-analyze %s\n' "${*}" >>"$STUB_LOG"
[[ $1 == verify ]] || exit 0
shift
for unit; do [[ -e $STUB_UNIT_STATE/verifyfail/$unit ]] && exit 1; done
exit 0
EOF
    chmod +x "$stub"/*
    export STUB_LOG=$log STUB_RELEASE=$BATS_TEST_TMPDIR/release
    export STUB_UNIT_STATE=$BATS_TEST_TMPDIR/state
    export PATH=$stub:$PATH
    export SYSEXT_NAME=server SYSEXT_REPO=smores56/homelab-platform
    export SYSEXT_DIR=$BATS_TEST_TMPDIR/ext
    # The merged manifest inside the extension; a test that names no units
    # leaves it absent, which is what a host whose extension ships none sees.
    export SYSEXT_UNITS_FILE=$BATS_TEST_TMPDIR/units.txt
    export SYSEXT_QUADLETS_FILE=$BATS_TEST_TMPDIR/quadlets.txt
    # No image baseline unless a test stages one: a build with no signing key
    # ships none, and the boot path then falls back to what is on disk.
    export SYSEXT_BASELINE=$BATS_TEST_TMPDIR/baseline.raw
}

# ships <unit>...: the extension's manifest lists these units. The generated
# subset is a second file, so an updater that predates it still reads the bare
# list; `ships_quadlets` names units in both.
ships() {
    printf '%s\n' "$@" >"$SYSEXT_UNITS_FILE"
}

ships_quadlets() {
    printf '%s\n' "$@" >"$SYSEXT_UNITS_FILE"
    printf '%s\n' "$@" >"$SYSEXT_QUADLETS_FILE"
}

# ships_next <unit>...: the release the timer fetches ships these units, and the
# merge installs that list over the one `ships` wrote. A name in both survives
# the merge; a name only `ships` listed is what the run that drops it stops.
ships_next() {
    printf '%s\n' "$@" >"$BATS_TEST_TMPDIR/units.next"
    export STUB_MERGED_UNITS=$BATS_TEST_TMPDIR/units.next
}

# triggered <unit> <timer>...: a timer starts this job.
triggered() {
    local unit=$1
    shift
    printf '%s\n' "$*" >"$STUB_UNIT_STATE/triggered/$unit"
}

# state <enabled|active|fail|verifyfail> <unit>...: what the stubbed systemd
# answers.
state() {
    local dir=$1 unit
    shift
    for unit; do : >"$STUB_UNIT_STATE/$dir/$unit"; done
}

publish() {
    printf 'extension %s\n' "$1" >"$BATS_TEST_TMPDIR/release/server.sysext.raw"
    (cd "$BATS_TEST_TMPDIR/release" &&
        sha256sum server.sysext.raw >server.sysext.raw.sha256)
}

@test "a host already at the published digest merges nothing" {
    publish one
    install -m 0644 "$BATS_TEST_TMPDIR/release/server.sysext.raw" \
        "$SYSEXT_DIR/server.sysext.raw"

    run "$updater"
    assert_success
    assert_output --partial 'already'
    refute grep -q 'systemd-sysext' "$log"
}

# The first real deploy left every timer the extension ships enabled and
# inactive: the run exited on "already at" before the unit pass, and a file that
# is already installed is the steady state, not a reason to skip applying the
# plane the file names. Nothing is re-merged (the image on disk is the one that
# is already merged), but the reload, the verify and the start still run.
@test "an unchanged digest still verifies and starts the units this host enabled" {
    publish one
    install -m 0644 "$BATS_TEST_TMPDIR/release/server.sysext.raw" \
        "$SYSEXT_DIR/server.sysext.raw"
    ships smortress-restic-backup-hdd.timer
    state enabled smortress-restic-backup-hdd.timer

    run "$updater"
    assert_success
    assert_output --partial 'already at'
    refute grep -q 'systemd-sysext' "$log"
    grep -qxF 'systemctl daemon-reload' "$log"
    grep -qxF 'systemd-analyze verify --recursive-errors=no smortress-restic-backup-hdd.timer' "$log"
    grep -qxF 'systemctl start smortress-restic-backup-hdd.timer' "$log"
    assert_output --partial 'units: 1 started, 0 failed'
}

@test "both hosts merge only what they can vouch for, at boot and on a timer" {
    local host
    for host in server edge; do
        run grep -qF 'refresh --image-policy=root=verity+signed' \
            "hosts/$host/rootfs/usr/lib/systemd/system/systemd-sysext.service.d/10-signed.conf"
        assert_success
    done
    # The drop-in adds the policy to the unit's own ExecStart, which is `refresh`;
    # the updater itself unmerges and merges, so its policy names `merge`.
    run grep -qF 'refresh --always-refresh=yes --image-policy=root=verity+signed' "$updater"
    assert_success
}

# The device behind a merge is bound to the inode it was created from, and
# `refresh` without the flag answers "no change was found" and reuses it -- the
# host kept serving the previous extension while reporting the new digest. The
# cycle must be forced.
@test "every merge is a forced refresh" {
    publish one
    run "$updater"
    assert_success
    publish two
    run "$updater"
    assert_success

    grep -qxF 'systemd-sysext refresh --always-refresh=yes --image-policy=root=verity+signed' "$log"
    refute grep -qxF 'systemd-sysext refresh --image-policy=root=verity+signed' "$log"
}

@test "a shadow copy in a search directory is refused" {
    local shadow=$BATS_TEST_TMPDIR/shadow
    mkdir -p "$shadow"
    printf 'stale' >"$shadow/server.sysext.raw"
    export SYSEXT_SHADOW_DIRS=$shadow

    run "$updater"
    assert_failure
    assert_output --partial 'shadows'
}

@test "a published extension is installed, merged and reloaded" {
    publish two

    run "$updater"
    assert_success
    assert_equal "$(cat "$SYSEXT_DIR/server.sysext.raw")" 'extension two'
    grep -qF 'releases/download/sysext-server-latest/server.sysext.raw' "$log"
    grep -qxF 'systemd-sysext refresh --always-refresh=yes --image-policy=root=verity+signed' "$log"
    grep -qxF 'systemctl daemon-reload' "$log"
}

@test "the previous extension is kept beside the new one" {
    publish one
    install -m 0644 "$BATS_TEST_TMPDIR/release/server.sysext.raw" \
        "$SYSEXT_DIR/server.sysext.raw"
    publish two

    run "$updater"
    assert_success
    assert_equal "$(cat "$SYSEXT_DIR/server.sysext.raw.prev")" 'extension one'
}

@test "a checksum that does not match the image installs nothing" {
    publish three
    printf '%s  server.sysext.raw\n' \
        '0000000000000000000000000000000000000000000000000000000000000000' \
        >"$BATS_TEST_TMPDIR/release/server.sysext.raw.sha256"

    run "$updater"
    assert_failure
    assert [ ! -e "$SYSEXT_DIR/server.sysext.raw" ]
    refute grep -q 'systemd-sysext' "$log"
}

@test "a merge that fails still leaves the image for the operator" {
    publish four
    export STUB_MERGE_RC=1
    run "$updater"
    assert_failure
    assert [ -s "$SYSEXT_DIR/server.sysext.raw" ]
    refute grep -qxF 'systemctl daemon-reload' "$log"
}

@test "an unpublished release fails without touching the extension directory" {
    run "$updater"
    assert_failure
    assert [ -z "$(ls -A "$SYSEXT_DIR")" ]
}

@test "an extension that ships no unit manifest is merged without starting anything" {
    publish two

    run "$updater"
    assert_success
    grep -qxF 'systemctl daemon-reload' "$log"
    assert_output --partial 'nothing to start'
    refute grep -q 'systemd-analyze' "$log"
    refute grep -q 'systemctl is-enabled' "$log"
    refute grep -q 'systemctl start' "$log"
}

@test "a unit the extension ships and the image enabled is started after the reload" {
    publish two
    ships smortress-prune.timer
    state enabled smortress-prune.timer

    run "$updater"
    assert_success
    grep -qxF 'systemctl is-enabled --quiet smortress-prune.timer' "$log"
    grep -qxF 'systemctl is-active --quiet smortress-prune.timer' "$log"
    grep -qxF 'systemctl start smortress-prune.timer' "$log"
    # The unit has to be visible before it is started, so the reload comes first.
    assert [ "$(grep -nxF 'systemctl daemon-reload' "$log" | cut -d: -f1)" \
        -lt "$(grep -nxF 'systemctl start smortress-prune.timer' "$log" | cut -d: -f1)" ]
    assert_output --partial 'units: 1 started, 0 failed'
}

@test "an active unit is not restarted and a unit the image did not enable is not started" {
    publish two
    ships smortress-dump.timer smortress-fresh.service
    state enabled smortress-dump.timer
    state active smortress-dump.timer

    run "$updater"
    assert_success
    grep -qxF 'systemctl is-enabled --quiet smortress-fresh.service' "$log"
    refute grep -q 'systemctl is-active --quiet smortress-fresh.service' "$log"
    refute grep -q 'systemctl start' "$log"
    assert_output --partial 'units: 0 started, 0 failed'
}

@test "a unit that will not start is reported and does not stop the others" {
    publish one
    install -m 0644 "$BATS_TEST_TMPDIR/release/server.sysext.raw" \
        "$SYSEXT_DIR/server.sysext.raw"
    publish two
    ships smortress-broken.timer smortress-fine.timer
    state enabled smortress-broken.timer smortress-fine.timer
    state fail smortress-broken.timer

    run "$updater"
    # The merge verified, so the run fails to page and rolls nothing back: the
    # plane is in place and the operator has the previous image in hand.
    assert_failure
    assert_output --partial 'smortress-broken.timer'
    grep -qxF 'systemctl start smortress-fine.timer' "$log"
    assert [ -s "$SYSEXT_DIR/server.sysext.raw" ]
    assert [ -s "$SYSEXT_DIR/server.sysext.raw.prev" ]
    assert_output --partial 'units: 1 started, 1 failed'
}

# A merge deletes unit files under a live PID 1 (decision:
# the-updater-stops-units-that-vanished). An active timer whose file vanished
# keeps firing into a service that no longer exists, so the run that drops a name
# stops it -- after the merge, while PID 1 still has the old file loaded, and
# before the reload that forgets it.
@test "a payload that drops a unit stops it before the reload" {
    publish one
    install -m 0644 "$BATS_TEST_TMPDIR/release/server.sysext.raw" \
        "$SYSEXT_DIR/server.sysext.raw"
    publish two
    ships legacy.service
    ships_next smortress-prune.timer
    state active legacy.service
    state enabled smortress-prune.timer

    run "$updater"
    assert_success
    grep -qxF 'systemctl stop legacy.service' "$log"
    assert_output --partial 'legacy.service is no longer shipped; stopped'
    # The list has to be read before the merge replaces it, and the stop has to
    # happen while PID 1 still knows the unit the merge deleted.
    assert [ "$(grep -nxF 'systemd-sysext refresh --always-refresh=yes --image-policy=root=verity+signed' "$log" | cut -d: -f1)" \
        -lt "$(grep -nxF 'systemctl stop legacy.service' "$log" | cut -d: -f1)" ]
    assert [ "$(grep -nxF 'systemctl stop legacy.service' "$log" | cut -d: -f1)" \
        -lt "$(grep -nxF 'systemctl daemon-reload' "$log" | cut -d: -f1)" ]
    # The start pass is unchanged: the surviving unit is still started.
    grep -qxF 'systemctl start smortress-prune.timer' "$log"
}

@test "a unit both payloads ship is not stopped" {
    publish one
    install -m 0644 "$BATS_TEST_TMPDIR/release/server.sysext.raw" \
        "$SYSEXT_DIR/server.sysext.raw"
    publish two
    ships legacy.service smortress-prune.timer
    ships_next legacy.service smortress-prune.timer
    state active legacy.service
    state enabled smortress-prune.timer

    run "$updater"
    assert_success
    refute grep -q 'systemctl stop' "$log"
    grep -qxF 'systemctl start smortress-prune.timer' "$log"
}

# A stop that fails counts like a failed start: the merge is in place, `.prev`
# stays beside it, and the nonzero exit is what runs OnFailure and pages.
@test "a unit that will not stop is counted and pages" {
    publish one
    install -m 0644 "$BATS_TEST_TMPDIR/release/server.sysext.raw" \
        "$SYSEXT_DIR/server.sysext.raw"
    publish two
    ships legacy.service
    ships_next smortress-prune.timer
    state active legacy.service
    state stopfail legacy.service

    run "$updater"
    assert_failure
    grep -qxF 'systemctl stop legacy.service' "$log"
    assert_output --partial 'legacy.service is no longer shipped and did not stop'
    assert_output --partial 'units: 0 started, 1 failed'
    assert [ -s "$SYSEXT_DIR/server.sysext.raw.prev" ]
}

@test "a listed unit is verified before the reload starts it" {
    publish two
    ships smortress-prune.timer
    state enabled smortress-prune.timer

    run "$updater"
    assert_success
    grep -qxF 'systemd-analyze verify --recursive-errors=no smortress-prune.timer' "$log"
    assert [ "$(grep -nxF 'systemd-analyze verify --recursive-errors=no smortress-prune.timer' "$log" | cut -d: -f1)" \
        -lt "$(grep -nxF 'systemctl start smortress-prune.timer' "$log" | cut -d: -f1)" ]
}

# A unit the extension ships may Require= a Quadlet's generated unit, and the
# analyzer cannot see /run/systemd/generator; without the flag that made the
# whole pass refuse to start anything, which is what a live host did.
@test "a dependency only a generator can resolve does not fail the check" {
    local analyze=$BATS_TEST_TMPDIR/analyze
    publish two
    ships smortress-immich-dump.service
    state enabled smortress-immich-dump.service

    cat >"$analyze" <<'EOF'
#!/usr/bin/env bash
[[ " $* " == *" --recursive-errors=no "* ]] && exit 0
printf 'Unit immich-postgres.service not found.\n' >&2
exit 1
EOF
    chmod +x "$analyze"
    mv "$analyze" "$stub/systemd-analyze"

    run "$updater"
    assert_success
    assert_output --partial 'units: 1 started, 0 failed'
}

@test "a unit that does not verify pages and starts none of the listed units" {
    publish one
    install -m 0644 "$BATS_TEST_TMPDIR/release/server.sysext.raw" \
        "$SYSEXT_DIR/server.sysext.raw"
    publish two
    ships smortress-a.timer smortress-b.timer
    state enabled smortress-a.timer smortress-b.timer
    state verifyfail smortress-b.timer

    run "$updater"
    # `a` verifies, `b` does not: the check is on the whole list before the
    # first start, so `a` is not started on the strength of its own result.
    assert_failure
    grep -qxF 'systemd-analyze verify --recursive-errors=no smortress-a.timer' "$log"
    grep -qxF 'systemd-analyze verify --recursive-errors=no smortress-b.timer' "$log"
    refute grep -q 'systemctl start' "$log"
    assert_output --partial 'smortress-b.timer does not verify'
    assert_output --partial 'starting none of them'
    # Validated and paged, not rolled back: the merge and the previous image
    # stay exactly where the run left them.
    assert [ -s "$SYSEXT_DIR/server.sysext.raw" ]
    assert [ -s "$SYSEXT_DIR/server.sysext.raw.prev" ]
}

# The live 2026-12-03 finding (extension af338d0a): the list named the restic
# template, the start pass handed that name to `systemctl start`, and systemd
# answered `Unit name smortress-restic-backup@.service is missing the instance
# name` -- a counted failure that exited the boot unit nonzero into its page. A
# template is started only through an instance, so the pass refuses the name; the
# file is still verified, because that check is about the unit file it ships.
@test "a template the list still names is verified and never started" {
    publish two
    ships 'smortress-restic-backup@.service'
    state enabled 'smortress-restic-backup@.service'

    run "$updater"
    assert_success
    grep -qxF 'systemd-analyze verify --recursive-errors=no smortress-restic-backup@.service' "$log"
    refute grep -q 'systemctl is-enabled' "$log"
    refute grep -q 'systemctl start' "$log"
    assert_output --partial 'smortress-restic-backup@.service is a template'
    assert_output --partial 'units: 0 started, 0 failed'
}

@test "a Quadlet row is skipped by kind, not by name, and still started" {
    publish two
    ships_quadlets immich-server.service
    state enabled immich-server.service

    run "$updater"
    assert_success
    assert_output --partial 'immich-server.service is generated from a Quadlet'
    refute grep -q 'systemd-analyze' "$log"
    grep -qxF 'systemctl start immich-server.service' "$log"
    assert_output --partial 'units: 1 started, 0 failed'
}

# The boot unit (SDLC #1246) exists to apply what is already on disk: it is
# ordered before timers.target, so a release download here would hold every timer
# the extension ships behind the network, and a boot must not need the network to
# start the plane it has.
@test "the boot path refreshes what is on disk and downloads nothing" {
    ships smortress-prune.timer
    state enabled smortress-prune.timer

    run "$updater" --boot
    assert_success
    refute grep -q '^curl' "$log"
    # Nothing is fetched, so nothing is installed: the extension directory is
    # exactly as the timer left it, with no `.new` and no `.prev`.
    assert [ -z "$(ls -A "$SYSEXT_DIR")" ]
    refute grep -qF 'server.sysext.raw' "$log"
    grep -qxF 'systemd-sysext refresh --always-refresh=yes --image-policy=root=verity+signed' "$log"
    grep -qxF 'systemctl daemon-reload' "$log"
    grep -qxF 'systemd-analyze verify --recursive-errors=no smortress-prune.timer' "$log"
    grep -qxF 'systemctl start smortress-prune.timer' "$log"
    assert [ "$(grep -nxF 'systemd-sysext refresh --always-refresh=yes --image-policy=root=verity+signed' "$log" | cut -d: -f1)" \
        -lt "$(grep -nxF 'systemctl start smortress-prune.timer' "$log" | cut -d: -f1)" ]
    assert_output --partial 'units: 1 started, 0 failed'
}

# A host that boots with no extension and no network is a machine that waits a
# day for the timer. The image ships this host's payload already signed, so the
# boot path installs it before anything that reads the plane starts.
@test "the boot path installs the image's baseline when no extension is present" {
    printf 'baseline\n' >"$SYSEXT_BASELINE"

    run "$updater" --boot
    assert_success
    assert_equal "$(cat "$SYSEXT_DIR/server.sysext.raw")" baseline
    refute grep -q '^curl' "$log"
    grep -qxF 'systemd-sysext refresh --always-refresh=yes --image-policy=root=verity+signed' "$log"
}

# The baseline is the image's snapshot of this host, and an installed extension is
# the current release: a boot must apply the newer one, never the older.
@test "an installed extension is never replaced by the image baseline" {
    publish one
    install -m 0644 "$BATS_TEST_TMPDIR/release/server.sysext.raw" \
        "$SYSEXT_DIR/server.sysext.raw"
    printf 'baseline\n' >"$SYSEXT_BASELINE"

    run "$updater" --boot
    assert_success
    assert_equal "$(cat "$SYSEXT_DIR/server.sysext.raw")" "extension one"
}

# The timer path is the release plane: it fetches the published asset and the
# baseline is never a substitute for a failed fetch.
@test "the timer path installs the release and ignores the image baseline" {
    publish one
    printf 'baseline\n' >"$SYSEXT_BASELINE"

    run "$updater"
    assert_success
    assert_equal "$(cat "$SYSEXT_DIR/server.sysext.raw")" "extension one"
}

# A baseline this host cannot merge must not stay: its presence is what keeps the
# first-boot unit from fetching a release, so leaving it would fail every boot
# and close the network path at the same time.
@test "a baseline the merge refuses is removed again" {
    printf 'baseline\n' >"$SYSEXT_BASELINE"

    STUB_MERGE_RC=1 run "$updater" --boot
    assert_failure
    assert [ ! -e "$SYSEXT_DIR/server.sysext.raw" ]
}

# The plane starts timers, and the timers start their jobs. Starting a job the
# timer owns here would run it on every update -- the capture is a seven-minute
# clone -- and the pass's two-minute bound then counted a run that finished as a
# failed start: the first unattended merge exited 1 while the capture succeeded.
@test "a timer-driven job is the timer's to start" {
    ships smortress-prune.timer smortress-prune.service
    state enabled smortress-prune.timer smortress-prune.service
    triggered smortress-prune.service smortress-prune.timer

    run "$updater" --boot
    assert_success
    grep -qxF 'systemctl start smortress-prune.timer' "$log"
    refute grep -qxF 'systemctl start smortress-prune.service' "$log"
    assert_output --partial 'smortress-prune.service is started by smortress-prune.timer'
}

# The boot path pages the same way the timer's does: the merge verified, a listed
# unit does not, so the run exits nonzero into OnFailure and starts nothing.
@test "a boot refresh whose units do not verify pages and starts nothing" {
    ships smortress-a.timer smortress-b.timer
    state enabled smortress-a.timer smortress-b.timer
    state verifyfail smortress-b.timer

    run "$updater" --boot
    assert_failure
    refute grep -q 'systemctl start' "$log"
    assert_output --partial 'smortress-b.timer does not verify'
    assert_output --partial 'starting none of them'
    # Validated and paged, not rolled back: a boot path installs nothing, so there
    # is nothing to revert either.
    assert [ -z "$(ls -A "$SYSEXT_DIR")" ]
}

# An argument this program does not take must not be read as "apply nothing and
# exit 0": the unit passes exactly one, and a typo has to fail loudly.
@test "an unknown mode fails instead of applying nothing" {
    run "$updater" --boots
    assert_failure 2
    assert_output --partial 'usage:'
}

# The unit is what makes the pass happen at boot, and its ordering is the whole
# reason it exists: a reload after timers.target has been reached pulls no newly
# enabled timer in, and this path must not wait behind a network it never uses.
@test "the boot unit is ordered after the merge and before the targets it fills" {
    unit=lib/systemd/units/sysext-boot.service.in
    # Default dependencies would order it After=basic.target, and basic.target is
    # only reached once timers.target has started: the Before= below would be an
    # ordering cycle.
    grep -qxF 'DefaultDependencies=no' "$unit"
    grep -qxF 'After=systemd-sysext.service systemd-tmpfiles-setup.service' "$unit"
    grep -qxF 'Before=timers.target multi-user.target shutdown.target' "$unit"
    grep -qxF 'OnFailure=deploy-page@%n.service' "$unit"
    grep -qxF 'ExecStart=/usr/libexec/sysext-update --boot' "$unit"
    grep -qxF 'Type=oneshot' "$unit"
    grep -qxF 'RemainAfterExit=yes' "$unit"
    grep -qxF 'WantedBy=multi-user.target' "$unit"
    refute grep -q 'network-online' "$unit"
    refute grep -q '^Wants=' "$unit"
}

# Enabled the way the timer is enabled, on every host that runs a plane: the
# image ships the unit, so `systemctl enable` is the whole wiring and the build
# asserts the symlink it wrote.
@test "every host that runs a plane enables the boot unit and asserts the symlink" {
    local host
    for host in server edge laptop; do
        run grep -qE "^ *sysext-boot\.service( |\\\\)" "hosts/$host/Containerfile"
        assert_success
        run grep -qF 'test -e /etc/systemd/system/multi-user.target.wants/sysext-boot.service' \
            "hosts/$host/Containerfile"
        assert_success
    done
}

# The unit is the program that applies the extension, so it is boot contract and
# never a payload row: a row would put the thing that starts the plane inside the
# plane it starts.
@test "the boot unit is image machinery and not a payload row" {
    run scripts/check/publish-scope.sh lib/systemd/units/sysext-boot.service.in
    assert_equal "$output" "$(printf 'boot\tlib/systemd/units/sysext-boot.service.in')"
    refute grep -q 'sysext-boot' hosts/server/sysext/payload.tsv \
        hosts/edge/sysext/payload.tsv hosts/laptop/sysext/payload.tsv
}

# The edge's Caddyfile and its two units ride the extension (SDLC #1244), so a
# merge replaces a file caddy.service is running: the reload, the verify and the
# start of a unit are not enough, because nothing re-reads a config. A host names
# the program that applies its payload in its own facts, and the shared updater
# runs it on a night the merge replaced the image -- never on a night that
# published nothing, which would restart a working service for no reason.
hook() { # <rc>: an apply program that records its run and answers <rc>
    hook_bin=$BATS_TEST_TMPDIR/apply
    cat >"$hook_bin" <<EOF
#!/usr/bin/env bash
printf 'apply\n' >>"\$STUB_LOG"
exit $1
EOF
    chmod +x "$hook_bin"
    export SYSEXT_APPLY_HOOK=$hook_bin
}

@test "a merge runs the host's apply program after the units are started" {
    publish two
    ships smortress-prune.timer
    state enabled smortress-prune.timer
    hook 0

    run "$updater"
    assert_success
    grep -qxF 'apply' "$log"
    assert [ "$(grep -nxF 'systemctl start smortress-prune.timer' "$log" | cut -d: -f1)" \
        -lt "$(grep -nxF 'apply' "$log" | cut -d: -f1)" ]
    assert_output --partial 'applied'
}

@test "a night that publishes nothing applies nothing" {
    publish one
    install -m 0644 "$BATS_TEST_TMPDIR/release/server.sysext.raw" \
        "$SYSEXT_DIR/server.sysext.raw"
    hook 0

    run "$updater"
    assert_success
    assert_output --partial 'already at'
    refute grep -qxF 'apply' "$log"
}

@test "a failing apply program is counted and pages" {
    publish two
    hook 1

    run "$updater"
    assert_failure
    grep -qxF 'apply' "$log"
    assert_output --partial 'failed'
}

# The boot path merges before the units that read the plane have started and its
# probe would answer before the network is up: a config the merge landed is read
# by the services starting behind it, so no apply runs here.
@test "the boot path applies nothing" {
    hook 0

    run "$updater" --boot
    assert_success
    refute grep -qxF 'apply' "$log"
}

# The hook is the host's, not the updater's: the edge names one because its
# payload carries a config a running service reads, and the other hosts name
# none. The template carries it in the block the fact gates.
@test "only the host whose payload carries a live config names an apply program" {
    run grep -qxF 'SYSEXT_APPLY=1' lib/hosts.d/edge.env
    assert_success
    run grep -qxF 'SYSEXT_APPLY_HOOK=/usr/libexec/smoresnet-caddy-apply' lib/hosts.d/edge.env
    assert_success
    for host in server laptop; do
        run grep -qxF 'SYSEXT_APPLY=0' "lib/hosts.d/$host.env"
        assert_success
        refute grep -q '^SYSEXT_APPLY_HOOK=' "lib/hosts.d/$host.env"
    done
    run grep -qF '{{#if SYSEXT_APPLY}}' lib/systemd/units/sysext-update.service.in
    assert_success
    run grep -qF 'Environment=SYSEXT_APPLY_HOOK={{SYSEXT_APPLY_HOOK}}' \
        lib/systemd/units/sysext-update.service.in
    assert_success
}
