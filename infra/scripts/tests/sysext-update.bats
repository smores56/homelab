#!/usr/bin/env bats
# bats file_tags=deploy
# The sysext updater (SDLC #1234, T4): one release asset is the runtime plane.
#
# The host trusts the sha256 published beside the image, installs it atomically,
# and lets systemd-sysext verify the verity signature at merge. A merge that
# fails pages and leaves the previous image beside the new one. A merge that
# reports success is read back once: systemd ignores a mismatched extension at
# log_debug, so the merged release file is the only proof /usr moved.
#
# Applying the plane is a pass of its own (SDLC #1246): the reload, the verify and
# the start of the units the extension ships run on a night the digest did not
# move, and at boot through `--boot`, which merges what the timer installed and
# fetches nothing.
#
#   bats infra/scripts/tests/sysext-update.bats
load ../../../tests/helpers

updater=infra/scripts/sysext-update.sh

setup() {
    stub=$BATS_TEST_TMPDIR/stub
    install -d "$stub" "$BATS_TEST_TMPDIR/ext" "$BATS_TEST_TMPDIR/release"
    install -d "$BATS_TEST_TMPDIR/state"/{enabled,active,fail,stopfail,disablefail,verifyfail,triggered,requiredby,loadstate,loaded}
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
rc=${STUB_MERGE_RC:-0}
# A merge replaces what is under /usr, so a test that says what the release
# ships has this stub land those manifests: the lists the run read before the
# merge are the payload that is going away.
[[ -n ${STUB_MERGED_UNITS:-} ]] && cp -- "$STUB_MERGED_UNITS" "$SYSEXT_UNITS_FILE"
# The merge replaces /usr: a test sets the digest manifest the refresh lands at
# the same path the pass read before it.
if ((rc == 0)) && [[ -n ${STUB_MERGE_DIGESTS:-} ]]; then
    cp -- "$STUB_MERGE_DIGESTS" "$SYSEXT_QUADLET_DIGESTS_FILE"
fi
exit "$rc"
EOF
    # The fetch pre-check mounts the downloaded DDI read-only and reads its
    # extension-release. The stub copies what the test published; the default is
    # this host's own release, so an unrelated test changes no behaviour.
    cat >"$stub/systemd-dissect" <<'EOF'
#!/usr/bin/env bash
printf 'systemd-dissect %s\n' "${*}" >>"$STUB_LOG"
dir=${@: -1}
install -d "$dir/usr/lib/extension-release.d"
[[ -n ${STUB_DISSECT_RELEASE:-} ]] && cp -- "$STUB_DISSECT_RELEASE" \
    "$dir/usr/lib/extension-release.d/extension-release.${SYSEXT_NAME:-server}"
exit 0
EOF
    cat >"$stub/umount" <<'EOF'
#!/usr/bin/env bash
printf 'umount %s\n' "${*}" >>"$STUB_LOG"
[[ -d ${1:-} ]] && find "$1" -mindepth 1 -delete
exit 0
EOF
    # systemd state is a directory per answer: a file named for the unit is that
    # answer. Nothing else is enabled, running, or broken.
    cat >"$stub/systemctl" <<'EOF'
#!/usr/bin/env bash
printf 'systemctl %s\n' "${*}" >>"$STUB_LOG"
verb=$1
shift
[[ $verb == --user ]] && { verb=$1; shift; }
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
    [[ $prop == RequiredBy && -f $STUB_UNIT_STATE/requiredby/$unit ]] &&
        cat "$STUB_UNIT_STATE/requiredby/$unit"
    # A name PID 1 could not load answers with its state; everything else is a
    # unit the generator and the merged tree produced.
    if [[ $prop == LoadState ]]; then
        if [[ -f $STUB_UNIT_STATE/loadstate/$unit ]]; then
            cat "$STUB_UNIT_STATE/loadstate/$unit"
        else
            printf 'loaded\n'
        fi
    fi
    exit 0
fi
# `list-units` answers the loaded units a glob names, one row per unit as the
# host prints them. The pattern is the last argument; the flags carry no values.
if [[ $verb == list-units ]]; then
    pattern=''
    while (($#)); do
        case $1 in
            -*) shift ;;
            *) pattern=$1; shift ;;
        esac
    done
    for unit in "$STUB_UNIT_STATE"/loaded/*; do
        unit=${unit##*/}
        [[ -e $STUB_UNIT_STATE/loaded/$unit ]] || continue
        [[ -z $pattern || $unit == $pattern ]] || continue
        printf '%s loaded active running %s\n' "$unit" "$unit"
    done
    exit 0
fi
while (($#)) && [[ $1 == -* ]]; do
    shift
done
case $verb in
    is-enabled) [[ -e $STUB_UNIT_STATE/enabled/${1:-} ]] ;;
    is-active) [[ -e $STUB_UNIT_STATE/active/${1:-} ]] ;;
    is-failed) [[ -e $STUB_UNIT_STATE/fail/${1:-} ]] ;;
    start)
        # A test can force the transaction's exit without marking any unit
        # failed: the shape of a client whose bound ran out.
        if [[ -n ${STUB_START_RC:-} ]]; then exit "$STUB_START_RC"; fi
        # One transaction, as on the host: a failing unit does not keep the
        # others from starting, and only the ones it started read active.
        rc=0
        for unit; do
            if [[ -e $STUB_UNIT_STATE/fail/$unit ]]; then
                rc=1
            else
                : >"$STUB_UNIT_STATE/active/$unit"
            fi
        done
        exit "$rc"
        ;;
    stop)
        for unit; do
            if [[ -e $STUB_UNIT_STATE/stopfail/$unit ]]; then exit 1; fi
        done
        exit 0
        ;;
    disable)
        # 3, not 1: `disable` answers a unit it cannot load with 1, which the
        # updater treats as "no link to remove", so only a real refusal counts.
        for unit; do
            if [[ -e $STUB_UNIT_STATE/disablefail/$unit ]]; then exit 3; fi
        done
        exit 0
        ;;
    restart | try-restart)
        for unit; do
            if [[ -e $STUB_UNIT_STATE/fail/$unit ]]; then exit 1; fi
        done
        exit 0
        ;;

    *) exit 0 ;;
esac
EOF
    # systemd-analyze parses a unit the way PID 1 would; a file named for the
    # unit is a unit that does not verify, and nothing else does.
    cat >"$stub/podman" <<'EOF'
#!/usr/bin/env bash
printf 'podman %s\n' "${*}" >>"$STUB_LOG"
[[ ${1:-} == network && ${2:-} == rm ]] && exit "${STUB_NETWORK_RM_RC:-0}"
exit 0
EOF
    cat >"$stub/systemd-analyze" <<'EOF'
#!/usr/bin/env bash
printf 'systemd-analyze %s\n' "${*}" >>"$STUB_LOG"
[[ $1 == verify ]] || exit 0
shift
for unit; do [[ -e $STUB_UNIT_STATE/verifyfail/$unit ]] && exit 1; done
exit 0
EOF
    cat >"$stub/runuser" <<'EOF'
#!/usr/bin/env bash
printf 'runuser %s\n' "${*}" >>"$STUB_LOG"
while (($#)); do
    case $1 in
        -u | --user) shift 2 ;;
        --) shift; break ;;
        *) shift ;;
    esac
done
exec "$@"
EOF
    chmod +x "$stub"/*
    unset STUB_MERGE_DIGESTS STUB_NETWORK_RM_RC
    export STUB_LOG=$log STUB_RELEASE=$BATS_TEST_TMPDIR/release
    export STUB_UNIT_STATE=$BATS_TEST_TMPDIR/state
    export PATH=$stub:$PATH
    export SYSEXT_NAME=server SYSEXT_REPO=smores56/homelab
    export SYSEXT_DIR=$BATS_TEST_TMPDIR/ext
    # The merged manifest inside the extension; a test that names no units
    # leaves it absent, which is what a host whose extension ships none sees.
    export SYSEXT_UNITS_FILE=$BATS_TEST_TMPDIR/units.txt
    export SYSEXT_QUADLETS_FILE=$BATS_TEST_TMPDIR/quadlets.txt
    export SYSEXT_QUADLET_DIGESTS_FILE=$BATS_TEST_TMPDIR/digests.txt
    # No image baseline unless a test stages one: a build with no signing key
    # ships none, and the boot path then falls back to what is on disk.
    export SYSEXT_BASELINE=$BATS_TEST_TMPDIR/baseline.raw
    # No retirement list and no host /etc unless a test stages one.
    export SYSEXT_RETIRE_FILE=$BATS_TEST_TMPDIR/retire.txt
    export SYSEXT_SYSTEMD_ETC=$BATS_TEST_TMPDIR/etc/systemd/system
    export SYSEXT_USER_UNITS_FILE=$BATS_TEST_TMPDIR/user-units.txt
    export SYSEXT_LINGER_DIR=$BATS_TEST_TMPDIR/linger
    export SYSEXT_RUNTIME_DIR=$BATS_TEST_TMPDIR/run
    # The merged plane's release file is what the post-merge probe reads. The
    # fixture is this host's own stream unless a test says the merge was ignored.
    export SYSEXT_PLANE_ROOT=$BATS_TEST_TMPDIR/plane
    plane_release=$BATS_TEST_TMPDIR/plane/usr/lib/extension-release.d/extension-release.server
    install -d "$(dirname -- "$plane_release")"
    host_release "$plane_release"
    export STUB_DISSECT_RELEASE=$plane_release
}

# host_release <file>: the extension-release the updater's pre-check matches
# against /etc/os-release. Both fields come from the host, so the fixture is the
# host's own stream on a Fedora box and on the Ubuntu CI runner alike.
host_release() {
    local id version
    id=$(. /etc/os-release && printf '%s' "${ID:-}")
    version=$(. /etc/os-release && printf '%s' "${VERSION_ID:-}")
    printf 'ID=%s\nVERSION_ID=%s\n' "$id" "$version" >"$1"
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

# required_by <unit> <dependent>...: units that Requires= this one, the reverse
# dependency the manifest cannot see.
required_by() {
    local unit=$1
    shift
    printf '%s\n' "$*" >"$STUB_UNIT_STATE/requiredby/$unit"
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

# loadstate <state> <unit>...: what PID 1 answers for the name. Only a name that
# is not `loaded` needs it; every other name answers `loaded`.
loadstate() {
    local st=$1 unit
    shift
    for unit; do printf '%s\n' "$st" >"$STUB_UNIT_STATE/loadstate/$unit"; done
}

publish() {
    printf 'extension %s\n' "$1" >"$BATS_TEST_TMPDIR/release/server.sysext.raw"
    (cd "$BATS_TEST_TMPDIR/release" &&
        sha256sum server.sysext.raw >server.sysext.raw.sha256)
}

# digests <path> <sha>...: the manifest the installed extension carries, as
# path/hash pairs. The merge swaps the file at the same path for the release's.
digests() {
    while (($#)); do
        printf '%s\t%s\n' "$1" "$2"
        shift 2
    done >"$SYSEXT_QUADLET_DIGESTS_FILE"
}

# merged <manifest>: what the refresh lands at the digest path, the way a merge
# replaces /usr.
merged() {
    export STUB_MERGE_DIGESTS=$1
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
    ships restic-backup-hdd.timer
    state enabled restic-backup-hdd.timer

    run "$updater"
    assert_success
    assert_output --partial 'already at'
    refute grep -q 'systemd-sysext' "$log"
    grep -qxF 'systemctl daemon-reload' "$log"
    grep -qxF 'systemd-analyze verify --recursive-errors=no restic-backup-hdd.timer' "$log"
    grep -qxF 'systemctl start restic-backup-hdd.timer' "$log"
    assert_output --partial 'units: 1 started, 0 failed'
}

@test "every host that merges an extension verifies it, at boot and on a timer" {
    local host
    for host in server laptop; do
        run grep -qF 'refresh --image-policy=root=signed' \
            "hosts/$host/rootfs/usr/lib/systemd/system/systemd-sysext.service.d/10-signed.conf"
        assert_success
    done
    # The drop-in adds the policy to the unit's own ExecStart, which is `refresh`;
    # the updater itself unmerges and merges, so its policy names `merge`.
    run grep -qF 'refresh --always-refresh=yes --image-policy=root=signed' "$updater"
    assert_success
}

# `verity` in the policy is the hole: a signature the host cannot verify is not
# fatal there, because systemd falls back to the root hash and exits 0 -- the
# 2026-12-05 smortress boot logged `Required key not available` and merged. The
# `signed` bit alone leaves no verity-only alternative, so an image the trust
# store does not cover fails dissection. The policy string is the gate, and
# systemd's own parser is what says how the merge reads it.
@test "the merge policy admits only an extension the key signed" {
    # The suite's own PATH shadows systemd-analyze with a stub, so the parser
    # asked here is the machine's own -- on CI, the systemd the job installed.
    local analyze=/usr/bin/systemd-analyze
    if [[ ! -x $analyze ]]; then
        # A missing parser is a local tool gap, never a pass where it is required.
        if [[ -n ${CI:-} ]]; then
            echo 'no /usr/bin/systemd-analyze to ask' >&2
            return 1
        fi
        skip "systemd-analyze is absent; CI installs systemd"
    fi
    if ! "$analyze" image-policy 'root=signed' >/dev/null 2>&1; then
        if [[ -n ${CI:-} ]]; then
            echo 'this systemd has no image-policy verb' >&2
            return 1
        fi
        skip "systemd-analyze image-policy needs systemd 254"
    fi

    # Every merge in the tree passes a policy the parser reads as `signed`, with
    # no verity-only alternative...
    local file policy
    for file in "$updater" hosts/*/rootfs/usr/lib/systemd/system/systemd-sysext.service.d/10-signed.conf; do
        policy=$(grep -o -- '--image-policy=[^ ]*' "$file" | head -1)
        policy=${policy#--image-policy=}
        assert_equal "$("$analyze" image-policy "$policy" |
            awk '$1 == "root" { print $2 }')" signed
    done
    # ...while the string they replaced still admits a verity-only image, so the
    # policy string, not the presence of a policy, is the fix.
    assert_equal "$("$analyze" image-policy 'root=verity+signed' |
        awk '$1 == "root" { print $2 }')" verity+signed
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

    grep -qxF 'systemd-sysext refresh --always-refresh=yes --image-policy=root=signed' "$log"
    refute grep -qxF 'systemd-sysext refresh --image-policy=root=signed' "$log"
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
    grep -qxF 'systemd-sysext refresh --always-refresh=yes --image-policy=root=signed' "$log"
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
    ships prune.timer
    state enabled prune.timer

    run "$updater"
    assert_success
    grep -qxF 'systemctl is-enabled --quiet prune.timer' "$log"
    grep -qxF 'systemctl is-active --quiet prune.timer' "$log"
    grep -qxF 'systemctl start prune.timer' "$log"
    # The unit has to be visible before it is started, so the reload comes first.
    assert [ "$(grep -nxF 'systemctl daemon-reload' "$log" | cut -d: -f1)" \
        -lt "$(grep -nxF 'systemctl start prune.timer' "$log" | cut -d: -f1)" ]
    assert_output --partial 'units: 1 started, 0 failed'
}

@test "an active unit is not restarted and a unit the image did not enable is not started" {
    publish two
    ships dump.timer fresh.service
    state enabled dump.timer
    state active dump.timer

    run "$updater"
    assert_success
    grep -qxF 'systemctl is-enabled --quiet fresh.service' "$log"
    refute grep -q 'systemctl is-active --quiet fresh.service' "$log"
    refute grep -q 'systemctl start' "$log"
    assert_output --partial 'units: 0 started, 0 failed'
}

@test "a unit that will not start is reported and does not stop the others" {
    publish one
    install -m 0644 "$BATS_TEST_TMPDIR/release/server.sysext.raw" \
        "$SYSEXT_DIR/server.sysext.raw"
    publish two
    ships broken.timer fine.timer
    state enabled broken.timer fine.timer
    state fail broken.timer

    run "$updater"
    # The merge verified, so the run fails to page and rolls nothing back: the
    # plane is in place and the operator has the previous image in hand.
    assert_failure
    assert_output --partial 'broken.timer'
    grep -qxF 'systemctl start fine.timer' "$log"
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
    ships_next prune.timer
    state active legacy.service
    state enabled prune.timer

    run "$updater"
    assert_success
    grep -qxF 'systemctl stop legacy.service' "$log"
    assert_output --partial 'legacy.service is no longer shipped; stopped'
    # The list has to be read before the merge replaces it, and the stop has to
    # happen while PID 1 still knows the unit the merge deleted.
    assert [ "$(grep -nxF 'systemd-sysext refresh --always-refresh=yes --image-policy=root=signed' "$log" | cut -d: -f1)" \
        -lt "$(grep -nxF 'systemctl stop legacy.service' "$log" | cut -d: -f1)" ]
    assert [ "$(grep -nxF 'systemctl stop legacy.service' "$log" | cut -d: -f1)" \
        -lt "$(grep -nxF 'systemctl daemon-reload' "$log" | cut -d: -f1)" ]
    # The start pass is unchanged: the surviving unit is still started.
    grep -qxF 'systemctl start prune.timer' "$log"
}

@test "a unit both payloads ship is not stopped" {
    publish one
    install -m 0644 "$BATS_TEST_TMPDIR/release/server.sysext.raw" \
        "$SYSEXT_DIR/server.sysext.raw"
    publish two
    ships legacy.service prune.timer
    ships_next legacy.service prune.timer
    state active legacy.service
    state enabled prune.timer

    run "$updater"
    assert_success
    refute grep -q 'systemctl stop' "$log"
    grep -qxF 'systemctl start prune.timer' "$log"
}

# A stop that fails counts like a failed start: the merge is in place, `.prev`
# stays beside it, and the nonzero exit is what runs OnFailure and pages.
@test "a unit that will not stop is counted and pages" {
    publish one
    install -m 0644 "$BATS_TEST_TMPDIR/release/server.sysext.raw" \
        "$SYSEXT_DIR/server.sysext.raw"
    publish two
    ships legacy.service
    ships_next prune.timer
    state active legacy.service
    state stopfail legacy.service

    run "$updater"
    assert_failure
    grep -qxF 'systemctl stop legacy.service' "$log"
    assert_output --partial 'legacy.service is no longer shipped and did not stop'
    assert_output --partial 'units: 0 started, 1 failed'
    assert [ -s "$SYSEXT_DIR/server.sysext.raw.prev" ]
}

# SDLC #1335, §4: a name the tree retired still has the /etc link the image wrote
# for it, and the image's enable list is additive, so nothing else removes it. The
# updater stops, disables and unlinks each name and counts a refusal like a failed
# start.
retire() { # <unit> [date]
    printf '%s\t%s\n' "$1" "${2:-2026-12-04}" >"$SYSEXT_RETIRE_FILE"
}

@test "a retired name is stopped, disabled and unlinked" {
    install -d "$SYSEXT_SYSTEMD_ETC/timers.target.wants"
    ln -s /usr/lib/systemd/system/old.timer "$SYSEXT_SYSTEMD_ETC/timers.target.wants/old.timer"
    retire old.timer

    run "$updater" --boot
    assert_success
    grep -qxF 'systemctl stop old.timer' "$log"
    grep -qxF 'systemctl disable old.timer' "$log"
    # -L, not -e: the link's target is gone, so -e is false either way.
    assert [ ! -L "$SYSEXT_SYSTEMD_ETC/timers.target.wants/old.timer" ]
    assert_output --partial 'old.timer (retired 2026-12-04) is stopped'
    assert_output --partial 'removed the retired link'
    assert_output --partial 'retired names checked: 1'
}

# The tree retired a name; the extension on disk may not have caught up. Retiring
# one the merged plane still lists would unlink a unit the live plane needs.
@test "a retired name the merged plane still ships is left alone" {
    ships old.timer
    retire old.timer

    run "$updater" --boot
    assert_success
    refute grep -q 'systemctl disable old.timer' "$log"
    assert_output --partial 'still shipped; not touched'
}

@test "a retired name that will not stop is counted and pages" {
    retire old.timer
    state stopfail old.timer

    run "$updater" --boot
    assert_failure
    assert_output --partial 'old.timer (retired 2026-12-04) did not stop'
}

@test "a retired name that will not disable is counted and pages" {
    retire old.timer
    state disablefail old.timer

    run "$updater" --boot
    assert_failure
    assert_output --partial 'old.timer (retired 2026-12-04) did not disable'
}

# A template's own name is not a unit: systemd answers it "missing the instance
# name" for both a stop and a disable, and the run counted each refusal, so a
# retired template failed the boot unit on every host that ever had the tenant
# (2026-12-08, apps-ingress@.service, live on smortress).
@test "a retired template with no instances is not stopped or disabled by name" {
    retire apps-ingress@.service 2026-12-07

    run "$updater" --boot
    assert_success
    refute grep -q 'systemctl stop apps-ingress@.service' "$log"
    refute grep -q 'systemctl disable apps-ingress@.service' "$log"
    assert_output --partial 'apps-ingress@.service (retired 2026-12-07) is a template with no instances'
    assert_output --partial 'retired names checked: 1'
}

@test "a retired template stops and disables the instances it has" {
    retire apps-ingress@.service 2026-12-07
    state loaded apps-ingress@personal-site.service
    state active apps-ingress@personal-site.service

    run "$updater" --boot
    assert_success
    grep -qxF 'systemctl stop apps-ingress@personal-site.service' "$log"
    grep -qxF 'systemctl disable apps-ingress@personal-site.service' "$log"
    refute grep -q 'systemctl stop apps-ingress@.service' "$log"
    assert_output --partial 'apps-ingress@personal-site.service (retired 2026-12-07) is stopped'
}

# Expanding a template keeps the run's one page per run: an instance that refuses
# its stop is still a failure.
@test "a retired template's instance that will not stop is counted and pages" {
    retire apps-ingress@.service 2026-12-07
    state loaded apps-ingress@personal-site.service
    state stopfail apps-ingress@personal-site.service

    run "$updater" --boot
    assert_failure
    assert_output --partial 'apps-ingress@personal-site.service (retired 2026-12-07) did not stop'
}

@test "a listed unit is verified before the reload starts it" {
    publish two
    ships prune.timer
    state enabled prune.timer

    run "$updater"
    assert_success
    grep -qxF 'systemd-analyze verify --recursive-errors=no prune.timer' "$log"
    assert [ "$(grep -nxF 'systemd-analyze verify --recursive-errors=no prune.timer' "$log" | cut -d: -f1)" \
        -lt "$(grep -nxF 'systemctl start prune.timer' "$log" | cut -d: -f1)" ]
}

# A unit the extension ships may Require= a Quadlet's generated unit, and the
# analyzer cannot see /run/systemd/generator; without the flag that made the
# whole pass refuse to start anything, which is what a live host did.
@test "a dependency only a generator can resolve does not fail the check" {
    local analyze=$BATS_TEST_TMPDIR/analyze
    publish two
    ships immich-dump.service
    state enabled immich-dump.service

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
    ships a.timer b.timer
    state enabled a.timer b.timer
    state verifyfail b.timer

    run "$updater"
    # `a` verifies, `b` does not: the check is on the whole list before the
    # first start, so `a` is not started on the strength of its own result.
    assert_failure
    grep -qxF 'systemd-analyze verify --recursive-errors=no a.timer' "$log"
    grep -qxF 'systemd-analyze verify --recursive-errors=no b.timer' "$log"
    refute grep -q 'systemctl start' "$log"
    assert_output --partial 'b.timer does not verify'
    assert_output --partial 'starting none of them'
    # Validated and paged, not rolled back: the merge and the previous image
    # stay exactly where the run left them.
    assert [ -s "$SYSEXT_DIR/server.sysext.raw" ]
    assert [ -s "$SYSEXT_DIR/server.sysext.raw.prev" ]
}

# The live 2026-12-03 finding (extension af338d0a): the list named the restic
# template, the start pass handed that name to `systemctl start`, and systemd
# answered `Unit name restic-backup@.service is missing the instance
# name` -- a counted failure that exited the boot unit nonzero into its page. A
# template is started only through an instance, so the pass refuses the name; the
# file is still verified, because that check is about the unit file it ships.
@test "a template the list still names is verified and never started" {
    publish two
    ships 'restic-backup@.service'
    state enabled 'restic-backup@.service'

    run "$updater"
    assert_success
    grep -qxF 'systemd-analyze verify --recursive-errors=no restic-backup@.service' "$log"
    refute grep -q 'systemctl is-enabled' "$log"
    refute grep -q 'systemctl start' "$log"
    assert_output --partial 'restic-backup@.service is a template'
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
    ships prune.timer
    state enabled prune.timer

    run "$updater" --boot
    assert_success
    refute grep -q '^curl' "$log"
    # Nothing is fetched, so nothing is installed: the extension directory is
    # exactly as the timer left it, with no `.new` and no `.prev`.
    assert [ -z "$(ls -A "$SYSEXT_DIR")" ]
    refute grep -qF 'server.sysext.raw' "$log"
    grep -qxF 'systemd-sysext refresh --always-refresh=yes --image-policy=root=signed' "$log"
    grep -qxF 'systemctl daemon-reload' "$log"
    grep -qxF 'systemd-analyze verify --recursive-errors=no prune.timer' "$log"
    grep -qxF 'systemctl start prune.timer' "$log"
    assert [ "$(grep -nxF 'systemd-sysext refresh --always-refresh=yes --image-policy=root=signed' "$log" | cut -d: -f1)" \
        -lt "$(grep -nxF 'systemctl start prune.timer' "$log" | cut -d: -f1)" ]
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
    grep -qxF 'systemd-sysext refresh --always-refresh=yes --image-policy=root=signed' "$log"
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
    ships prune.timer prune.service
    state enabled prune.timer prune.service
    triggered prune.service prune.timer

    run "$updater" --boot
    assert_success
    grep -qxF 'systemctl start prune.timer' "$log"
    refute grep -qxF 'systemctl start prune.service' "$log"
    assert_output --partial 'prune.service is started by prune.timer'
}

# SDLC #1345: at boot a bad runtime unit is a page, not a boot that starts
# nothing. The timer can refuse the whole list -- the host is already running --
# but the boot path is what fills the machine, so it starts what it can and the
# one counted failure is what OnFailure pages.
@test "a boot unit that does not verify pages and does not hold the others back" {
    ships a.timer b.timer
    state enabled a.timer b.timer
    state verifyfail b.timer

    run "$updater" --boot
    assert_failure
    grep -qxF 'systemctl start a.timer' "$log"
    refute grep -qxF 'systemctl start b.timer' "$log"
    assert_output --partial 'b.timer does not verify'
    assert_output --partial 'starting the rest'
    assert_output --partial 'units: 1 started, 1 failed'
    # Validated and paged, not rolled back: a boot path installs nothing, so there
    # is nothing to revert either.
    assert [ -z "$(ls -A "$SYSEXT_DIR")" ]
}

# The live 2026-12-05 finding: a Quadlet's unit exists only after the generator
# runs, so the analyzer never saw those names and a listed name the generator did
# not write reached `systemctl start`. LoadState answers for both kinds, the set
# starts in one transaction, and the missing name is one page.
@test "a boot starts the loadable set in one transaction without the name the generator did not write" {
    printf '%s\n' a.timer immich-server.service gone.service >"$SYSEXT_UNITS_FILE"
    printf '%s\n' immich-server.service gone.service >"$SYSEXT_QUADLETS_FILE"
    state enabled a.timer immich-server.service gone.service
    loadstate not-found gone.service

    run "$updater" --boot
    assert_failure
    assert_output --partial 'gone.service is not loaded'
    assert [ "$(grep -c '^systemctl start ' "$log" || true)" -eq 1 ]
    grep -qxF 'systemctl start a.timer immich-server.service' "$log"
    refute grep -q 'systemctl start .*gone.service' "$log"
    assert_output --partial 'units: 2 started, 1 failed'
}

# A transaction fails as a whole, so the units systemd marked failed are the
# counted ones: asking is-active would miscount a oneshot that already finished.
@test "a boot whose start fails counts the transaction and names the unit systemd marked" {
    ships a.timer b.timer
    state enabled a.timer b.timer
    state fail b.timer

    run "$updater" --boot
    assert_failure
    grep -qxF 'systemctl start a.timer b.timer' "$log"
    grep -qxF 'systemctl is-failed --quiet b.timer' "$log"
    assert_output --partial 'starting the set failed'
    assert_output --partial 'b.timer did not start'
    refute grep -q 'a.timer did not start' "$log"
    assert_output --partial 'units: 0 started, 1 failed'
}

# The other shape of a failed transaction: the client's bound runs out while the
# jobs are still queued, so no unit is `failed` and only the exit status says the
# set did not come up. That still pages.
@test "a boot whose start transaction does not complete pages" {
    ships a.timer b.timer
    state enabled a.timer b.timer

    STUB_START_RC=124 run "$updater" --boot
    assert_failure
    assert_output --partial 'starting the set failed'
    assert_output --partial 'units: 0 started, 1 failed'
}

# A mask is the operator's decision, the same skip `is-enabled` gives a unit the
# image did not enable: not a name that failed to load.
@test "a masked payload unit is not started and is not a failure" {
    ships quiet.timer live.timer
    state enabled quiet.timer live.timer
    loadstate masked quiet.timer

    run "$updater" --boot
    assert_success
    assert_output --partial 'quiet.timer is masked'
    grep -qxF 'systemctl start live.timer' "$log"
    assert_output --partial 'units: 1 started, 0 failed'
}

# The page is the boot unit's OnFailure, not greenboot's verdict: neither the
# pass nor a runtime unit it starts is in the list greenboot requires.
@test "greenboot's verdict does not include the pass or the runtime units it starts" {
    local list=hosts/server/rootfs/usr/share/homelab/deploy-units.txt
    assert [ -f "$list" ]
    refute grep -qxF 'sysext-boot.service' "$list"
    refute grep -qxF 'sysext-update.timer' "$list"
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
    unit=infra/lib/systemd/units/sysext-boot.service.in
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
@test "every host that runs an extension enables the boot unit and asserts the symlink" {
    local host
    for host in server laptop; do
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
    run infra/scripts/check/publish-scope.sh infra/lib/systemd/units/sysext-boot.service.in
    assert_equal "$output" "$(printf 'boot\tinfra/lib/systemd/units/sysext-boot.service.in')"
    refute grep -q 'sysext-boot' hosts/server/sysext/payload.tsv \
        hosts/laptop/sysext/payload.tsv
}

# A payload can carry a config a running service has already read, so a host may
# name the program that applies its payload in its own facts, and the shared
# updater runs it on a night the merge replaced the image -- never on a night
# that published nothing, which would restart a working service for no reason.
# No host names one today (the edge moved to Materia), but the generic hook is
# still exercised here against a synthetic hook.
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
    ships prune.timer
    state enabled prune.timer
    hook 0

    run "$updater"
    assert_success
    grep -qxF 'apply' "$log"
    assert [ "$(grep -nxF 'systemctl start prune.timer' "$log" | cut -d: -f1)" \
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

# The hook is the host's, not the updater's: the edge used to name one for its
# Caddyfile, and since it moved to Materia no host names one. The template keeps
# the fact-gated block for a future payload with a live config, and both hosts
# that still carry an extension state the empty value so the renderer stays
# strict about the block key.
@test "no host names an apply program and the template keeps the fact-gated hook" {
    for host in server laptop; do
        run grep -qxF 'SYSEXT_APPLY=0' "infra/lib/hosts.d/$host.env"
        assert_success
        refute grep -q '^SYSEXT_APPLY_HOOK=' "infra/lib/hosts.d/$host.env"
    done
    run grep -qE '^SYSEXT_' infra/lib/hosts.d/edge.env
    assert_failure
    for template in sysext-update.service.in sysext-first-boot.service.in; do
        run grep -qF '{{#if SYSEXT_APPLY}}' "infra/lib/systemd/units/$template"
        assert_success
        run grep -qF 'Environment=SYSEXT_APPLY_HOOK={{SYSEXT_APPLY_HOOK}}' \
            "infra/lib/systemd/units/$template"
        assert_success
    done
}

# A changed Quadlet definition is invisible to the start pass, which starts
# inactive units only: a merged definition on a running container would be a
# silent no-op. The digest the stager wrote is the release's baseline; the pass
# copies it before the refresh and recreates exactly the units whose files moved.
@test "a changed Quadlet restarts only the units whose files changed" {
    publish two
    local new=$BATS_TEST_TMPDIR/new-digests
    printf '%s\tnew\n%s\tsame\n' \
        /usr/share/containers/systemd/immich-server.container \
        /usr/share/containers/systemd/immich-valkey.container >"$new"
    digests /usr/share/containers/systemd/immich-server.container old \
        /usr/share/containers/systemd/immich-valkey.container same
    merged "$new"
    ships_quadlets immich-server.service immich-valkey.service
    state enabled immich-server.service immich-valkey.service
    state active immich-server.service immich-valkey.service

    run "$updater"
    assert_success
    assert_output --partial 'restarted units (1)'
    grep -qxF 'systemctl restart immich-server.service' "$log"
    refute grep -q 'systemctl restart immich-valkey.service' "$log"
    # The reload has to make the new definition visible before the restart.
    assert [ "$(grep -nxF 'systemctl daemon-reload' "$log" | cut -d: -f1)" \
        -lt "$(grep -nxF 'systemctl restart immich-server.service' "$log" | cut -d: -f1)" ]
}

# A changed .network is only half the change: every container on it has an
# endpoint attached, and netavark refuses a teardown under them. One transaction
# lets systemd stop the containers before the network and start them after it,
# so the release's own files say which containers ride along.
@test "a changed network takes its containers with it in one transaction" {
    publish two
    local dir=$BATS_TEST_TMPDIR/quadlets
    install -d "$dir"
    printf '[Container]\nNetwork=immich.network\n' >"$dir/immich-server.container"
    printf '[Container]\nNetwork=immich.network:ip=10.89.73.9\n' >"$dir/immich-valkey.container"
    printf '[Container]\nNetwork=other.network\n' >"$dir/other.container"
    local new=$BATS_TEST_TMPDIR/new-digests
    printf '%s\tnew\n%s\tsame\n%s\tsame\n%s\tsame\n' \
        "$dir/immich.network" "$dir/immich-server.container" \
        "$dir/immich-valkey.container" "$dir/other.container" >"$new"
    digests "$dir/immich.network" old "$dir/immich-server.container" same \
        "$dir/immich-valkey.container" same "$dir/other.container" same
    merged "$new"
    ships_quadlets immich-network.service immich-server.service \
        immich-valkey.service other.service
    state enabled immich-server.service immich-valkey.service other.service
    state active immich-network.service immich-server.service \
        immich-valkey.service other.service

    run "$updater"
    assert_success
    assert_output --partial 'recreated units (3)'
    grep -qxF 'systemctl stop immich-server.service immich-valkey.service immich-network.service' "$log"
    grep -qxF 'podman network rm --ignore systemd-immich' "$log"
    grep -qxF 'systemctl start immich-network.service immich-server.service immich-valkey.service' "$log"
    refute grep -q 'systemctl restart' "$log"
    refute grep -q 'systemctl stop .*other.service' "$log"
}

# A changed definition for a unit that is not running is the start pass's: a
# restart here would start something the host never had running.
@test "a changed Quadlet that is not running is left to the start pass" {
    publish two
    local new=$BATS_TEST_TMPDIR/new-digests
    printf '%s\tnew\n' /usr/share/containers/systemd/immich-server.container >"$new"
    digests /usr/share/containers/systemd/immich-server.container old
    merged "$new"
    ships_quadlets immich-server.service
    state enabled immich-server.service

    run "$updater"
    assert_success
    refute grep -q 'systemctl restart' "$log"
    grep -qxF 'systemctl start immich-server.service' "$log"
}

# A night that published nothing merged nothing, so no definition moved and
# nothing runs again.
@test "a night that publishes nothing restarts no Quadlet" {
    publish one
    install -m 0644 "$BATS_TEST_TMPDIR/release/server.sysext.raw" \
        "$SYSEXT_DIR/server.sysext.raw"
    digests /usr/share/containers/systemd/immich-server.container same
    ships_quadlets immich-server.service
    state enabled immich-server.service
    state active immich-server.service

    run "$updater"
    assert_success
    assert_output --partial 'already at'
    refute grep -q 'systemctl restart' "$log"
}

# At boot nothing is running yet: the start pass is the apply, so the boot path
# never recreates a unit.
@test "the boot path restarts no Quadlet" {
    digests /usr/share/containers/systemd/immich-server.container new
    ships_quadlets immich-server.service
    state enabled immich-server.service

    run "$updater" --boot
    assert_success
    refute grep -q 'systemctl restart' "$log"
}

# A restart that fails leaves the verified merge in place and pages: the plane is
# what the release published, and the operator has the previous image in hand.
@test "a restart that fails is counted and pages" {
    publish two
    local new=$BATS_TEST_TMPDIR/new-digests
    printf '%s\tnew\n' /usr/share/containers/systemd/immich-server.container >"$new"
    digests /usr/share/containers/systemd/immich-server.container old
    merged "$new"
    ships_quadlets immich-server.service
    state enabled immich-server.service
    state active immich-server.service
    state fail immich-server.service

    run "$updater"
    assert_failure
    assert_output --partial 'immich-server.service'
    assert_output --partial 'Quadlet'
}

# The stager names the unit a row generates (infra/lib/sysext/stage.sh); the pass maps
# a changed row back to that name. Staging a payload and handing its manifest to
# the updater keeps the two rules from drifting apart.
@test "the unit a changed row maps to is the one the stager named" {
    publish two
    local authored=$BATS_TEST_TMPDIR/authored
    install -d "$authored"
    printf '[Container]\nImage=scratch\n' >"$authored/work.container"
    printf '[Container]\nImage=scratch\n' >"$authored/work.volume"
    {
        printf '%s\t/usr/share/containers/systemd/work.container\n' "$authored/work.container"
        printf '%s\t/usr/share/containers/systemd/work.volume\n' "$authored/work.volume"
    } >"$BATS_TEST_TMPDIR/payload.tsv"
    local out=$BATS_TEST_TMPDIR/staged
    run infra/lib/sysext/stage.sh --manifest "$BATS_TEST_TMPDIR/payload.tsv" --out "$out"
    assert_success
    local new=$BATS_TEST_TMPDIR/new-digests
    cp -- "$out/usr/share/homelab/sysext-quadlet-digests.txt" "$new"
    local csum
    csum=$(grep -F '/work.container' "$new" | cut -f2)
    digests /usr/share/containers/systemd/work.container "$csum" \
        /usr/share/containers/systemd/work.volume old
    merged "$new"
    ships_quadlets work.service work-volume.service
    state enabled work.service work-volume.service
    state active work.service work-volume.service

    run "$updater"
    assert_success
    local expected
    expected=$(grep -x 'work-volume.service' "$out/usr/share/homelab/sysext-quadlets.txt")
    assert [ -n "$expected" ]
    grep -qxF "systemctl restart $expected" "$log"
    refute grep -q 'systemctl restart .*work.service' "$log"
}

# A unit that Requires= a changed one stops with it and a restart does not bring
# it back: systemd's reverse dependency is the authority, and it sees units the
# image ships that no manifest row names.
@test "a changed unit takes the units that require it into the transaction" {
    publish two
    local new=$BATS_TEST_TMPDIR/new-digests
    printf '%s\tnew\n%s\tsame\n' \
        /usr/share/containers/systemd/agent-config.container \
        /usr/share/containers/systemd/immich-server.container >"$new"
    digests /usr/share/containers/systemd/agent-config.container old \
        /usr/share/containers/systemd/immich-server.container same
    merged "$new"
    ships_quadlets agent-config.service immich-server.service
    state enabled agent-config.service agent-local.service
    state active agent-config.service agent-local.service
    required_by agent-config.service agent-local.service

    run "$updater"
    assert_success
    assert_output --partial 'restarted units (2)'
    grep -qxF 'systemctl restart agent-config.service agent-local.service' "$log"
}

# A changed network's containers are often the image's, so they are not in the
# manifest at all; the generator still makes them Require= the network unit.
@test "a changed network takes the image's containers from systemd" {
    publish two
    local new=$BATS_TEST_TMPDIR/new-digests
    printf '%s\tnew\n' /usr/share/containers/systemd/immich.network >"$new"
    digests /usr/share/containers/systemd/immich.network old
    merged "$new"
    ships_quadlets immich-network.service
    state enabled immich-network.service immich-server.service
    state active immich-network.service immich-server.service
    required_by immich-network.service immich-server.service

    run "$updater"
    assert_success
    assert_output --partial 'recreated units (2)'
    grep -qxF 'systemctl stop immich-server.service immich-network.service' "$log"
    grep -qxF 'podman network rm --ignore systemd-immich' "$log"
    grep -qxF 'systemctl start immich-network.service immich-server.service' "$log"
}

# An extension from before the manifest existed has no comparable state: the
# first run after this ships must not restart every running container.
@test "a release that lands before any baseline restarts nothing" {
    publish two
    local new=$BATS_TEST_TMPDIR/new-digests
    printf '%s\tnew\n' /usr/share/containers/systemd/immich-server.container >"$new"
    merged "$new"
    ships_quadlets immich-server.service
    state enabled immich-server.service
    state active immich-server.service

    run "$updater"
    assert_success
    assert_output --partial 'no Quadlet baseline'
    refute grep -q 'systemctl restart' "$log"
}

# A network the host cannot remove leaves the containers restarted on the old
# one and pages: the merge stays, the operator restarts the container pipeline by
# hand.
@test "a changed network that cannot be removed is counted and pages" {
    publish two
    local dir=$BATS_TEST_TMPDIR/quadlets
    install -d "$dir"
    printf '[Container]\nNetwork=immich.network\n' >"$dir/immich-server.container"
    local new=$BATS_TEST_TMPDIR/new-digests
    printf '%s\tnew\n%s\tsame\n' "$dir/immich.network" \
        "$dir/immich-server.container" >"$new"
    digests "$dir/immich.network" old "$dir/immich-server.container" same
    merged "$new"
    ships_quadlets immich-network.service immich-server.service
    state enabled immich-server.service
    state active immich-network.service immich-server.service
    export STUB_NETWORK_RM_RC=1

    run "$updater"
    assert_failure
    grep -qxF 'podman network rm --ignore systemd-immich' "$log"
    # The containers come back even though the network could not be recreated.
    grep -qxF 'systemctl start immich-network.service immich-server.service' "$log"
    assert_output --partial 'could not be recreated'
}

# ships_users <unit>...: the user units the extension ships, in their own list.
ships_users() {
    printf '%s\n' "$@" >"$SYSEXT_USER_UNITS_FILE"
}

# A user unit is started by the owner's manager, not PID 1: a merge under a live
# host reloads that manager and starts the unit the way the tmpfiles link would
# have at boot. The runner is stubbed, so the pass is proven without a session.
@test "a merge reloads the owner's manager and starts the user units" {
    publish one
    install -m 0644 "$BATS_TEST_TMPDIR/release/server.sysext.raw" \
        "$SYSEXT_DIR/server.sysext.raw"
    publish two
    ships_users zellij-web.service
    user=$(id -un)
    uid=$(id -u)
    install -d "$SYSEXT_LINGER_DIR" "$SYSEXT_RUNTIME_DIR/$uid/systemd"
    : >"$SYSEXT_LINGER_DIR/$user"

    run "$updater"
    assert_success
    grep -q 'systemctl --user daemon-reload' "$log"
    grep -q 'systemctl --user start zellij-web.service' "$log"
    state active zellij-web.service
}

# A merge that replaced the running plane must restart the unit, or the web
# server keeps serving the binary it started with until the next boot.
@test "a replaced merge restarts the user unit that is already running" {
    publish one
    install -m 0644 "$BATS_TEST_TMPDIR/release/server.sysext.raw" \
        "$SYSEXT_DIR/server.sysext.raw"
    publish two
    ships_users zellij-web.service
    user=$(id -un)
    uid=$(id -u)
    install -d "$SYSEXT_LINGER_DIR" "$SYSEXT_RUNTIME_DIR/$uid/systemd"
    : >"$SYSEXT_LINGER_DIR/$user"
    state active zellij-web.service

    run "$updater"
    assert_success
    grep -q 'systemctl --user try-restart zellij-web.service' "$log"
}

# A manager that is not up yet is not a failure: the wants link starts it, and
# the unit with it. The boot path runs before logind's managers in that window.
@test "a user manager that is not up is left to the wants link" {
    publish one
    install -m 0644 "$BATS_TEST_TMPDIR/release/server.sysext.raw" \
        "$SYSEXT_DIR/server.sysext.raw"
    publish two
    ships_users zellij-web.service
    user=$(id -un)
    install -d "$SYSEXT_LINGER_DIR"
    : >"$SYSEXT_LINGER_DIR/$user"

    run "$updater"
    assert_success
    ! grep -q 'systemctl --user' "$log"
}

# systemd-sysext ignores an extension whose extension-release does not match
# /etc/os-release at log_debug: the merge command succeeds, the plane does not
# move, and the run would report the digest it installed. The pre-check catches
# it before .prev moves, so the host keeps its rollback copy.
@test "a release built for another stream is refused before .prev moves" {
    publish one
    printf 'old\n' >"$SYSEXT_DIR/server.sysext.raw"
    printf 'ID=fedora\nVERSION_ID=99\n' >"$BATS_TEST_TMPDIR/other-release"
    export STUB_DISSECT_RELEASE=$BATS_TEST_TMPDIR/other-release

    run "$updater"
    assert_failure
    assert_output --partial 'release-moved'
    assert_equal "$(cat "$SYSEXT_DIR/server.sysext.raw")" old
    refute [ -e "$SYSEXT_DIR/server.sysext.raw.prev" ]
}

# The pre-check passed and the merge ran, but the plane the probe reads back is
# not the release: a systemd that ignored the extension must fail the run, not
# leave the host serving the old flatcar version and report success.
@test "a merge that lands no release file fails the run" {
    publish one
    host_release "$BATS_TEST_TMPDIR/matching-release"
    export STUB_DISSECT_RELEASE=$BATS_TEST_TMPDIR/matching-release
    printf 'old\n' >"$SYSEXT_DIR/server.sysext.raw"
    rm -f "$SYSEXT_PLANE_ROOT/usr/lib/extension-release.d/extension-release.server"

    run "$updater"
    assert_failure
    assert_output --partial 'the merge did not land'
    assert [ -e "$SYSEXT_DIR/server.sysext.raw.prev" ]
}

# A host with no extension and no baseline is the laptop's normal first state.
# `systemd-sysext refresh` over nothing succeeds, and there is no plane to read
# back; demanding a release file would page every boot until the first fetch.
@test "the boot path with nothing to merge does not probe a plane" {
    rm -f "$SYSEXT_PLANE_ROOT/usr/lib/extension-release.d/extension-release.server"

    run "$updater" --boot
    assert_success
    assert_output --partial 'boot:'
}

# The pre-check passed and the merge ran, but the plane the probe reads back
# carries a different release: a systemd that ignored the new image leaves the
# old version, which must fail the run.
@test "a merge that leaves another version fails the run" {
    publish one
    host_release "$BATS_TEST_TMPDIR/matching-release"
    export STUB_DISSECT_RELEASE=$BATS_TEST_TMPDIR/matching-release
    printf 'ID=%s\nVERSION_ID=44\n' \
        "$(. /etc/os-release && printf '%s' "${ID:-}")" \
        >"$SYSEXT_PLANE_ROOT/usr/lib/extension-release.d/extension-release.server"

    run "$updater"
    assert_failure
    assert_output --partial "the merged plane is version '44'"
}
