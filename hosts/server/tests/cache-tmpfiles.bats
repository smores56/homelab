#!/usr/bin/env bats
# bats file_tags=core
# The local mise build-cache filesystem storage (mbx-cache): tmpfiles declares
# its directory owner/mode and culls content-addressed blobs by last access
# (atime) with stale empty hash directories removed safely. The committed rule
# is parsed and exercised on a fixture deterministically; when the real
# systemd-tmpfiles binary is available (SYSTEMD_TMPFILES overrides it), the
# same committed lines run through that binary against the fixture too.
#
#   bats hosts/server/tests/cache-tmpfiles.bats
load ../../../tests/helpers

tmpfiles=hosts/server/rootfs/etc/tmpfiles.d/homelab.conf

layout() {
    PYTHONPATH="${repo_root:-$PWD}/units/tooling/src" python3 -m homelab.tooling.cli storage-layout "$@"
}

mbx_rule() { # path
    grep -E "^d[[:space:]]+$1[[:space:]]" "$tmpfiles" || true
}

mbx_rules() {
    grep -E '^d[[:space:]]+/var/lib/cache/mbx-cache([[:space:]]|/|$)' "$tmpfiles"
}

# Apply the documented tmpfiles age-by semantics the committed rule selects:
# lowercase `a` means files and symlinks age by atime only; uppercase `A` means
# directories age by atime only, checked after contents and removable only when
# empty. Newer mtime/ctime do not save a stale-atime file, and symlinks are
# never followed. Entries are listed deepest-first and timestamped before any
# removal, matching tmpfiles' restore of directory timestamps.
age_cutoff() { # age
    local age=$1
    local unit=${age//[0-9]/} number=${age//[^0-9]/} seconds
    case $unit in
        s) seconds=$number ;;
        m) seconds=$((number * 60)) ;;
        h) seconds=$((number * 3600)) ;;
        d) seconds=$((number * 86400)) ;;
        *) return 1 ;;
    esac
    printf '%s\n' $(($(date +%s) - seconds))
}

fixture_entries() { # root
    local blobs=$1/var/lib/cache/mbx-cache/blobs/blake3
    printf '%s\n' \
        "$blobs/aa/oldhash/123" \
        "$blobs/aa/oldhash" \
        "$blobs/aa" \
        "$blobs/bb/emptyold" \
        "$blobs/bb" \
        "$blobs/cc/hasnew/456" \
        "$blobs/cc/hasnew" \
        "$blobs/cc" \
        "$blobs/dd/oldsymlink/link" \
        "$blobs/dd/oldsymlink" \
        "$blobs/dd"
}

simulate_clean() { # root age-by age
    local root=$1 age_by=$2 age=$3 cutoff
    cutoff=$(age_cutoff "$age") || return 1
    local entry
    local -a entries=()
    local -A atimes=()
    while IFS= read -r entry; do
        entries+=("$entry")
        atimes[$entry]=$(stat -c %X "$entry")
    done < <(fixture_entries "$root")
    for entry in "${entries[@]}"; do
        [[ -d $entry && ! -L $entry ]] && continue
        if [[ $age_by == *a* ]] && ((atimes[$entry] < cutoff)); then
            rm -f -- "$entry"
        fi
    done
    for entry in "${entries[@]}"; do
        [[ -d $entry && ! -L $entry ]] || continue
        if [[ $age_by == *A* ]] && ((atimes[$entry] < cutoff)); then
            rmdir -- "$entry" 2>/dev/null || true
        fi
    done
}

make_fixture() { # root
    local root=$1
    local blobs=$root/var/lib/cache/mbx-cache/blobs/blake3
    rm -rf "$root"
    mkdir -p "$blobs/aa/oldhash" "$blobs/bb/emptyold" \
        "$blobs/cc/hasnew" "$blobs/dd/oldsymlink" "$root/outside"
    printf 'old atime, fresh mtime and ctime\n' >"$blobs/aa/oldhash/123"
    touch -a -d '40 days ago' "$blobs/aa/oldhash/123"
    touch -m -d '1 hour ago' "$blobs/aa/oldhash/123"
    printf 'fresh atime, old mtime\n' >"$blobs/cc/hasnew/456"
    touch -a -d '1 hour ago' "$blobs/cc/hasnew/456"
    touch -m -d '40 days ago' "$blobs/cc/hasnew/456"
    printf 'precious\n' >"$root/outside/target"
    ln -s "$root/outside/target" "$blobs/dd/oldsymlink/link"
    touch -h -a -d '40 days ago' "$blobs/dd/oldsymlink/link"
    touch -a -d '40 days ago' \
        "$root/var/lib/cache/mbx-cache" \
        "$root/var/lib/cache/mbx-cache/blobs" \
        "$root/var/lib/cache/mbx-cache/blobs/blake3" \
        "$blobs/aa" "$blobs/aa/oldhash" \
        "$blobs/bb" "$blobs/bb/emptyold" \
        "$blobs/cc" "$blobs/cc/hasnew" \
        "$blobs/dd" "$blobs/dd/oldsymlink"
}

assert_fixture_result() { # root
    local root=$1
    local blobs=$root/var/lib/cache/mbx-cache/blobs/blake3
    assert [ ! -e "$blobs/aa/oldhash/123" ]
    assert [ ! -e "$blobs/aa/oldhash" ]
    assert [ ! -e "$blobs/bb/emptyold" ]
    assert [ -f "$blobs/cc/hasnew/456" ]
    assert [ -d "$blobs/cc/hasnew" ]
    assert [ ! -L "$blobs/dd/oldsymlink/link" ]
    assert [ ! -e "$blobs/dd/oldsymlink" ]
    assert [ -f "$root/outside/target" ]
    assert_equal "$(cat "$root/outside/target")" precious
    assert [ -d "$root/var/lib/cache/mbx-cache/blobs" ]
}

@test "tmpfiles declares the mbx-cache data and blobs directories for uid 65532" {
    read -r kind path mode owner group age argument <<<"$(mbx_rule /var/lib/cache/mbx-cache)"
    assert_equal "$kind" d
    assert_equal "$path" /var/lib/cache/mbx-cache
    assert_equal "$mode" 0750
    assert_equal "$owner" 65532
    assert_equal "$group" 65532
    assert_equal "$age" -
    assert_equal "$argument" ""

    read -r kind path mode owner group age argument <<<"$(mbx_rule /var/lib/cache/mbx-cache/blobs)"
    assert_equal "$kind" d
    assert_equal "$path" /var/lib/cache/mbx-cache/blobs
    assert_equal "$mode" 0750
    assert_equal "$owner" 65532
    assert_equal "$group" 65532
    assert_equal "$age" aA:30d
    assert_equal "$argument" -
    assert_equal "$(mbx_rules | wc -l | tr -d ' ')" 2
}

@test "the storage table and tmpfiles agree on mbx-cache ownership and bound" {
    assert_equal "$(layout path_owner_for /var/lib/cache/mbx-cache)" 65532:65532
    assert_equal "$(layout path_mode_for /var/lib/cache/mbx-cache)" 0750
    assert_equal "$(layout project_quota_for /var/lib/cache/mbx-cache)" 50G
    assert_equal "$(layout project_id_for /var/lib/cache/mbx-cache)" 7003
}

@test "tmpfiles contains no retired SSD cache or CA directory rows" {
    run grep -nE '^d[[:space:]]+/var/lib/restic/ssd/' "$tmpfiles"
    assert_failure
    run grep -nE '^d[[:space:]]+/var/lib/step' "$tmpfiles"
    assert_failure
}

@test "the committed cleanup rule culls stale-atime blobs and stale empty hash dirs" {
    read -r kind path mode owner group age argument \
        <<<"$(mbx_rule /var/lib/cache/mbx-cache/blobs)"
    assert_equal "$kind" d
    assert_equal "$mode" 0750
    [[ $age == *:* ]] || fail "age selector is missing: $age"
    age_by=${age%%:*}
    age=${age#*:}
    assert_equal "$age_by" aA
    assert_equal "$age" 30d

    root=$BATS_TEST_TMPDIR/sim
    make_fixture "$root"
    simulate_clean "$root" "$age_by" "$age"
    assert_fixture_result "$root"
}

@test "systemd-tmpfiles applies the committed rule to a fixture when available" {
    tmpfiles_bin=${SYSTEMD_TMPFILES:-}
    if [[ -z $tmpfiles_bin ]]; then
        tmpfiles_bin=$(command -v systemd-tmpfiles 2>/dev/null || true)
    fi
    if [[ -z $tmpfiles_bin ]]; then
        # The deterministic test above covers the same committed rule; the
        # image carries systemd-tmpfiles and the runbook records the live
        # --clean --dry-run verification.
        return 0
    fi

    root=$BATS_TEST_TMPDIR/real
    make_fixture "$root"
    mkdir -p "$root/etc/tmpfiles.d"
    mbx_rules >"$root/etc/tmpfiles.d/mbx-cache.conf"
    run "$tmpfiles_bin" --clean --root="$root"
    assert_success
    assert_fixture_result "$root"
}
