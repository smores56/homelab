#!/usr/bin/env bats
# bats file_tags=core
# Offline checks for the restore-drill guardrails (SDLC #706, T3). Run by bats.
#
# A drill streams a whole unit into one directory. The root filesystem is 100
# GiB and `photos` restores 116 GiB, so a drill there can only end in ENOSPC.
# The drill now picks a data disk by default and refuses a target without room
# before writing anything; these prove both, with a fake restic and a fake df.
load ../../../tests/helpers

script=hosts/server/scripts/restic-restore-drill.sh

# The unit's own paths come from the layout the drill reads, not a copy here: a
# restore that omits one has to be caught against the same table the backup used.
setup_file() {
    # shellcheck source=/dev/null
    source hosts/server/scripts/restic-plane-common.sh
    book_paths=$(service_paths_for books)
    book_paths_json=$(printf '%s\n' "$book_paths" | jq -R . | jq -s -c .)
    files_paths=$(service_paths_for files)
    files_paths_json=$(printf '%s\n' "$files_paths" | jq -R . | jq -s -c .)
    export book_paths book_paths_json files_paths files_paths_json
}

# Every fixture is per test: each @test runs in its own process, so nothing may
# be left in a global a sibling test would race.
setup() {
    tmp=$BATS_TEST_TMPDIR
    mkdir -p "$tmp/bin" "$tmp/secrets" "$tmp/cache" "$tmp/drill_root" "$tmp/tar"
    : >"$tmp/secrets/restic-password.yaml"
    : >"$tmp/log" "$tmp/podman-log"

    # A one-file tar stands in for the restored tree.
    printf 'known\n' >"$tmp/tar/known.txt"
    tar -cf "$tmp/payload.tar" -C "$tmp/tar" known.txt

    cat >"$tmp/bin/restic" <<'SH'
#!/usr/bin/env bash
set -euo pipefail
printf '%s\n' "$*" >>"$FAKE_LOG"
while (($#)); do
    case $1 in
        -r | --retry-lock) shift 2 ;;
        -*) shift ;;
        *) break ;;
    esac
done
case $1 in
    snapshots)
        printf '[{"id":"snap0001","time":"2026-01-01T00:00:00Z","hostname":"smortress","tags":["unit:books","host:smortress","verified"],"paths":%s}]\n' "${FAKE_SNAPSHOT_PATHS:-[]}" ;;
    stats)
        printf '{"total_size":%s,"total_file_count":1}\n' "${FAKE_RESTORE_SIZE:-1000}" ;;
    dump)
        cat "$FAKE_PAYLOAD" ;;
    restore)
        target=""
        while [ $# -gt 1 ]; do
            case $1 in
                --target) target=$2; shift 2 ;;
                *) shift ;;
            esac
        done
        [ -n "$target" ] || { echo "fake restic: restore without --target" >&2; exit 2; }
        # Real restore writes the snapshot's absolute paths under --target; the
        # suite passes the ones this unit should carry.
        while IFS= read -r p; do
            [ -z "$p" ] && continue
            mkdir -p "$target$p"
            printf 'captured\n' >"$target$p/captured"
        done <<<"${FAKE_STAGING_PATHS:-}"
        printf 'known\n' >"$target/known.txt" ;;
    *) printf 'fake restic: unexpected command: %s\n' "$*" >&2; exit 2 ;;
esac
SH
    chmod +x "$tmp/bin/restic"

    # restic lives in the pinned image, so the engine is started through podman:
    # the shared stub logs the run's flags and execs the restic fake with the
    # arguments the real container would get.
    stub_podman "$tmp/bin/podman"

    # df reports 1K blocks in field 4 of the second line, like df -Pk.
    cat >"$tmp/bin/df" <<'SH'
#!/usr/bin/env bash
cat <<LINE
Filesystem 1024-blocks Used Available Capacity Mounted on
fake ${FAKE_DF_BLOCKS:-100000000} 0 ${FAKE_DF_BLOCKS:-100000000} 1% /
LINE
SH
    chmod +x "$tmp/bin/df"

    df_blocks=100000000
    restore_size=1000
    staging=$book_paths
    snapshot_paths=$book_paths_json
    method=
}

# drill [<args>...]: runs the drill against the fakes, leaving its status in `rc`,
# its stdout in `out` and its stderr in $tmp/stderr.
drill() {
    local -a vars=(
        PATH="$tmp/bin:$PATH"
        RESTIC_BIN="$tmp/bin/restic" PODMAN_BIN="$tmp/bin/podman"
        RESTIC_IMAGE=example.invalid/restic/restic@sha256:test
        PODMAN_LOG="$tmp/podman-log"
        RESTIC_BASE="$tmp/restic"
        RESTIC_STATE_ROOT="$tmp/state"
        RESTIC_CACHE_DIR="$tmp/cache"
        HOMELAB_SECRETS_DIR="$tmp/secrets"
        RESTIC_DRILL_ROOT="$tmp/drill_root"
        FAKE_LOG="$tmp/log" FAKE_PAYLOAD="$tmp/payload.tar"
        FAKE_DF_BLOCKS="$df_blocks"
        FAKE_RESTORE_SIZE="$restore_size"
        FAKE_STAGING_PATHS="$staging"
        FAKE_SNAPSHOT_PATHS="$snapshot_paths"
    )
    if [[ -n $method ]]; then
        vars+=(RESTIC_DRILL_METHOD="$method")
    fi
    rc=0
    out=$(env "${vars[@]}" bash "$script" "$@" 2>"$tmp/stderr") || rc=$?
}

default_target() {
    find "$tmp/drill_root" -mindepth 1 -maxdepth 1 -type d -name 'ssd-books-*' -print -quit
}

# --- the default target is a data disk, not /var/tmp ------------------------

@test "a drill with room succeeds" {
    drill ssd books
    assert_equal "$rc" 0
}

@test "the default target lives under the drill root" {
    drill ssd books
    target=$(default_target)
    if [[ $target != "$tmp/drill_root"/ssd-books-* ]]; then
        printf 'got %q\n' "$target" >&2
        return 1
    fi
}

@test "the restored content lands in the target" {
    drill ssd books
    target=$(default_target)
    if [[ ! -f $target/known.txt ]]; then
        ls -A "$target" >&2 || true
        return 1
    fi
}

# --- the default method is restore; dump stays behind an override -------------

@test "a drill restores through restic restore" {
    drill ssd books
    if ! grep -qE ' restore .*--target' "$tmp/log"; then
        cat "$tmp/log" >&2
        return 1
    fi
}

@test "RESTIC_DRILL_METHOD=dump still drills through dump and tar" {
    method=dump
    drill ssd books
    assert_equal "$rc" 0
}

@test "the override reaches restic" {
    method=dump
    drill ssd books
    if ! grep -q ' dump ' "$tmp/log"; then
        cat "$tmp/log" >&2
        return 1
    fi
}

# A restore writes each node's owner, mode and timestamps back onto the target.
# The engine drops every capability but the read's, so its lchown and utimensat
# fail with EPERM and restic exits 1 having written the bytes: the default
# method could not restore a unit whose content its service account owns
# (feeds, 2026-12-04).
@test "a restore run adds the capabilities that write metadata back" {
    drill ssd books
    assert_equal "$rc" 0
    for cap in CHOWN FOWNER; do
        assert grep -qF -- "--cap-add=$cap" "$tmp/podman-log"
    done
}

@test "dump needs neither capability and gets neither" {
    method=dump
    drill ssd books
    assert_equal "$rc" 0
    for cap in CHOWN FOWNER; do
        refute grep -qF -- "--cap-add=$cap" "$tmp/podman-log"
    done
}

# dump walks one recorded path per call, so a two-path unit is two containers in
# a row. Each call owns its cidfile and scratch directory: when they were
# shared, the first call removed the directory the second still pointed at and a
# multi-path dump drill could not finish.
@test "a dump drill runs one call for each recorded path" {
    method=dump
    drill ssd books
    assert_equal "$rc" 0
    paths=$(printf '%s\n' "$book_paths" | wc -l)
    assert_equal "$(grep -c ' dump ' "$tmp/log")" "$paths"
    # Every call carries the drill's target: the mount set is staged per call.
    target=$(default_target)
    dumps=$(grep ' dump ' "$tmp/podman-log")
    assert_equal "$(grep -c . <<<"$dumps")" "$paths"
    assert_equal "$(grep -vcF -- "--volume $target:$target:rw" <<<"$dumps")" 0
}

# --- the default restore's flags are part of the contract --------------------

@test "the restore target is the drill's writable mount" {
    drill ssd books
    target=$(default_target)
    grep -qF -- "--volume $target:$target:rw" "$tmp/podman-log" || {
        cat "$tmp/podman-log" >&2
        return 1
    }
}

@test "the default restore keeps holes and drops the SELinux label" {
    drill ssd books
    if ! grep -qF -- '--sparse --exclude-xattr security.selinux' "$tmp/log"; then
        cat "$tmp/log" >&2
        return 1
    fi
}

# --- a snapshot that lacks one of the unit's paths is not a drill -----------

@test "a snapshot missing one of the unit paths is refused" {
    staging=${book_paths%%$'\n'*}
    drill ssd books
    [[ $rc -ne 0 ]]
}

@test "the missing path is named" {
    staging=${book_paths%%$'\n'*}
    drill ssd books
    if ! grep -q 'restored an incomplete unit' "$tmp/stderr"; then
        cat "$tmp/stderr" >&2
        return 1
    fi
}

# --- the snapshot's own paths decide the drill and the mapping -------------

@test "each recorded path prints the live mountpoint it belongs to" {
    drill ssd books
    assert_equal "$rc" 0
    grep -qF '/raw/books -> /var/srv/books' "$tmp/stderr" || { cat "$tmp/stderr" >&2; return 1; }
    grep -qF '/state/opdshelf -> /var/lib/state/opdshelf' "$tmp/stderr" || { cat "$tmp/stderr" >&2; return 1; }
}

@test "an explicit legacy snapshot still drills and maps its old paths" {
    snapshot_paths='["/var/srv/books/.zfs/snapshot/ssd","/var/lib/opdshelf/.zfs/snapshot/ssd"]'
    staging=$'/var/srv/books/.zfs/snapshot/ssd\n/var/lib/opdshelf/.zfs/snapshot/ssd'
    drill ssd books --snapshot snap0001
    assert_equal "$rc" 0
    grep -qF '/var/srv/books/.zfs/snapshot/ssd -> /var/srv/books' "$tmp/stderr" || { cat "$tmp/stderr" >&2; return 1; }
}

@test "a snapshot that records no paths is refused" {
    snapshot_paths='[]'
    drill ssd books
    [[ $rc -ne 0 ]]
}

# Syncthing's version history is a plain directory beside its config, both under
# the state root. A restore table keyed by the config dataset names only the
# config, so the history is missing from the restored tree.
@test "the files drill restores Syncthing version history beside its config" {
    version_id=1680000001
    # The staged tree is the unit's recorded paths plus the two children of the
    # Syncthing state directory, when the table names that directory.
    syncthing_dir=$(printf '%s\n' "$files_paths" | grep -x '/state/syncthing' || true)
    staging=$files_paths
    if [[ -n $syncthing_dir ]]; then
        staging+=$'\n'"$syncthing_dir/config"$'\n'"$syncthing_dir/versions/$version_id"
    fi
    snapshot_paths=$files_paths_json
    drill ssd files
    assert_equal "$rc" 0
    target=$(find "$tmp/drill_root" -mindepth 1 -maxdepth 1 -type d -name 'ssd-files-*' -print -quit)
    if [[ ! -d $target/state/syncthing/versions/$version_id ]]; then
        find "$target" -maxdepth 4 >&2 || true
        return 1
    fi
}

# The operator's home state is captured into `/state/home`, one service directory
# holding the resurrection cache and the token store. A drill that names `home`
# returns both captured trees, not one of them.
@test "the home drill restores both captured paths" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    home_paths=$(service_paths_for home)
    home_paths_json=$(printf '%s\n' "$home_paths" | jq -R . | jq -s -c .)
    staging=$(printf '%s\n' "$home_paths/zellij-cache" "$home_paths/zellij-tokens")
    snapshot_paths=$home_paths_json
    drill ssd home
    assert_equal "$rc" 0
    target=$(find "$tmp/drill_root" -mindepth 1 -maxdepth 1 -type d -name 'ssd-home-*' -print -quit)
    for captured in zellij-cache zellij-tokens; do
        if [[ ! -f $target$home_paths/$captured/captured ]]; then
            find "$target" -maxdepth 4 >&2 || true
            return 1
        fi
    done
}

# --- an unknown method is a usage error, not a silent default ---------------

@test "an unknown method is a usage error" {
    method=bogus
    drill ssd books
    assert_equal "$rc" 2
}

# --- a target without room is refused before writing ------------------------

# 1 GiB of free blocks and a 2 GiB restore (plus the 2 GiB margin).
@test "a target without room is refused" {
    df_blocks=1048576
    restore_size=$((2 * 1024 ** 3))
    drill ssd books
    [[ $rc -ne 0 ]]
}

@test "the refusal names the way out" {
    df_blocks=1048576
    restore_size=$((2 * 1024 ** 3))
    drill ssd books
    if ! grep -q 'choose --target' "$tmp/stderr"; then
        cat "$tmp/stderr" >&2
        return 1
    fi
}

@test "nothing is restored when the size does not fit" {
    df_blocks=1048576
    restore_size=$((2 * 1024 ** 3))
    drill ssd books
    if grep -qE ' (dump|restore) ' "$tmp/log"; then
        cat "$tmp/log" >&2
        return 1
    fi
}

# --- a non-empty target is still refused ------------------------------------

@test "a non-empty target is refused" {
    mkdir -p "$tmp/drill_root/busy"
    printf 'x\n' >"$tmp/drill_root/busy/keep"
    drill ssd books --target "$tmp/drill_root/busy"
    [[ $rc -ne 0 ]]
}

# --- an unsizable snapshot is refused ---------------------------------------

@test "an unsizable snapshot is refused" {
    restore_size=not-a-number
    drill ssd books
    [[ $rc -ne 0 ]]
}
