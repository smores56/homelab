#!/usr/bin/env bats
# bats file_tags=core
# The cache project-quota applier (SDLC #1380 T2): the table's cache rows are the
# only input, each path gets a stable project id with the inherit flag, and the
# quota lands as `projectquota@<id>` on `tank/cache`. No pool is needed: the fake
# `zfs` keeps its state under $BATS_TEST_TMPDIR, and CACHE_ROOT roots the live
# tree beside it.
#
#   bats hosts/server/tests/cache-quota.bats
load ../../../tests/helpers

script=hosts/server/scripts/apply-cache-quota.sh

setup() {
    [ -r "$script" ]
    work=$BATS_TEST_TMPDIR
    log=$work/log
    cache=$work/cache
    state=$work/state
    mkdir -p "$cache" "$state/project" "$state/quota"
    : >"$log"
    install_zfs
}

install_zfs() {
    cat >"$work/zfs" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
printf '%s\n' "$*" >>"$FAKE_LOG"
state=$FAKE_STATE
key() { printf '%s' "${1//\//_}"; }
exact=false
for arg in "$@"; do [[ $arg == -p ]] && exact=true; done
case $1 in
    list)
        printf '%s\n' "$FAKE_DATASET" ;;
    project)
        shift
        id= dir= check=false list=false
        for arg in "$@"; do
            case $arg in
                -p) id=next ;;
                -r | -s) ;;
                -c) check=true ;;
                -d) list=true ;;
                *) if [[ ${id:-} == next ]]; then id=$arg; else dir=$arg; fi ;;
            esac
        done
        current=$(cat "$state/project/$(basename "$dir")" 2>/dev/null || echo "0 -")
        if $list; then
            printf '%s %s\n' ${current} "$dir"
        elif $check; then
            [[ ${current%% *} == "$id" ]] || printf '%s\n' "$dir"
        else
            printf '%s P\n' "$id" >"$state/project/$(basename "$dir")"
        fi ;;
    set)
        prop=$2 target=$3
        case $prop in
            projectquota@*) pid=${prop#projectquota@}; pid=${pid%%=*}
                printf '%s\n' "${prop#*=}" >"$state/quota/$(key "$target").projectquota@$pid" ;;
            *) echo "fake zfs: unsupported property $prop" >&2; exit 2 ;;
        esac ;;
    get)
        args=("$@")
        prop=${args[${#args[@]}-2]}
        target=${args[${#args[@]}-1]}
        f=$state/quota/$(key "$target").$prop
        if [[ ! -f $f ]]; then
            if $exact; then printf '0\n'; else printf -- '-\n'; fi
        elif $exact; then
            cat "$f"
        else
            printf '1G\n'
        fi ;;
    *)
        echo "fake zfs: unsupported command: $*" >&2
        exit 2 ;;
esac
EOF
    chmod +x "$work/zfs"
}

# shellcheck disable=SC2120  # the --check callers pass an argument
quota_run() {
    FAKE_LOG=$log FAKE_STATE=$state FAKE_DATASET=tank/cache \
        CACHE_ROOT=$cache CACHE_DATASET=tank/cache ZFS=$work/zfs \
        bash "$script" "$@" >"$work/stdout" 2>"$work/stderr"
}

quota_of() { cat "$state/quota/tank_cache.projectquota@$1" 2>/dev/null; }
project_of() { cat "$state/project/$1" 2>/dev/null; }

@test "apply creates the cache directories private to their owners" {
    quota_run || { cat "$work/stderr" >&2; return 1; }
    [ -d "$cache/immich/media" ]
    [ -d "$cache/mbx-cache" ]
    [ ! -e "$cache/apps" ]
    assert_equal "$(stat -c %a "$cache/immich/media")" 750
    assert_equal "$(stat -c %a "$cache/mbx-cache")" 750
}

@test "apply stamps a stable project id with the inherit flag" {
    quota_run
    assert_equal "$(project_of media)" '7001 P'
    assert_equal "$(project_of mbx-cache)" '7003 P'
}

@test "apply sets the quotas in exact bytes on the cache dataset" {
    quota_run
    assert_equal "$(quota_of 7001)" $((100 * 1024 ** 3))
    assert_equal "$(quota_of 7003)" $((50 * 1024 ** 3))
}

@test "the mbx-cache bound is a 50G project quota without a reservation" {
    quota_run
    assert_equal "$(quota_of 7003)" 53687091200
    run grep -q 'reservation' "$log"
    assert_failure
}

@test "the project command is recursive" {
    quota_run
    grep -q -- '-p 7001 -r -s' "$log"
    grep -q -- '-p 7003 -r -s' "$log"
}

@test "a second apply is a no-op" {
    quota_run
    : >"$log"
    quota_run
    run grep -q '^project -p ' "$log"
    assert_failure
    run grep -q '^set ' "$log"
    assert_failure
}

@test "check passes on a clean tree" {
    quota_run
    run quota_run --check
    assert_success
    grep -q 'all 2 cache paths match' "$work/stdout"
}

@test "check reports a wrong quota" {
    quota_run
    printf '1\n' >"$state/quota/tank_cache.projectquota@7001"
    run quota_run --check
    assert_failure
    grep -q 'project quota is 1' "$work/stderr"
    printf '%s\n' $((100 * 1024 ** 3)) >"$state/quota/tank_cache.projectquota@7001"
    printf '1\n' >"$state/quota/tank_cache.projectquota@7003"
    run quota_run --check
    assert_failure
    grep -q 'mbx-cache: project quota is 1' "$work/stderr"
}

@test "check reports a missing directory without creating it" {
    run quota_run --check
    assert_failure
    grep -q 'directory is missing' "$work/stderr"
    [ ! -e "$cache/immich/media" ]
    [ ! -e "$cache/mbx-cache" ]
}
