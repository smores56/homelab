#!/usr/bin/env bats
# bats file_tags=core
# Offline checks for the storage table (SDLC #701, data plane).
#
# The host half — real devices, a real pool, real mounts — is the install in
# hosts/server/runbook.md. This proves the half that does not need root: the table
# is the single source of truth, every mountpoint is in the two allowed roots,
# every raw dataset belongs to exactly one restore unit, readiness maps an
# instance back to its dataset, and --print-plan has no side effects.
load ../../../tests/helpers

# bats sources a test file, and runs setup, inside a function, so the table's
# `declare -A` arrays would be local to it and gone by the test body. Every test
# sources the table itself, which also names the dependency it exercises.

@test "the pool is tank" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "$pool" tank
}

@test "every dataset in the table is in the creation order" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "${#dataset_order[@]}" "${#dataset_mount[@]}"
}

@test "the operator owns the data plane and the assistant owns its state" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "$(dataset_owner_for raw/files)" smores:smores
    assert_equal "$(dataset_owner_for state/agent-local)" assistant:assistant
    assert_equal "$(dataset_owner_for state/immich-postgres)" 1000:1000
}

@test "the data plane root is smores-owned and traversable" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "$(dataset_owner_for raw)" smores:smores
    assert_equal "$(dataset_mode_for raw)" 0751
}

@test "the assistant reads the data plane and writes only its two targets" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "$(dataset_acl_for raw/files)" "u:assistant:rX,u:core:rwX,u:smores:rwX"
    assert_equal "$(path_acl_for /var/srv/files/todos)" \
        "u:assistant:rwX,u:core:rwX,u:smores:rwX"
    assert_equal "$(path_acl_for /var/srv/files/notes)" \
        "u:assistant:rwX,u:core:rwX,u:smores:rwX"
    assert_equal "$(dataset_acl_for raw/books)" "u:assistant:rX,u:core:rwX,u:smores:rX"
}

@test "core datasets are unreadable by the tenant" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "$(dataset_mode_for raw/files)" 0750
}

@test "raw datasets are immutable except the user-facing trees" {
    # Every dataset defaults to immutable, so a mount of a tree nothing claims
    # would be read-only by default. The user-mutable trees are the ones an
    # application writes user-facing content into (SDLC #1213).
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "$(dataset_mutability_for raw/files)" user-mutable
    assert_equal "$(dataset_mutability_for raw/photos)" user-mutable
    assert_equal "$(dataset_mutability_for raw/books)" user-mutable
    assert_equal "$(dataset_mutability_for raw/email)" user-mutable
    assert_equal "$(dataset_mutability_for raw/calendar)" user-mutable
    assert_equal "$(dataset_mutability_for raw/github)" user-mutable
    assert_equal "$(dataset_mutability_for raw/music)" immutable
    assert_equal "$(dataset_mutability_for raw/wallpapers)" immutable
}

@test "a mount path resolves to the dataset that contains it" {
    # The mount rule reads a Quadlet Volume source, which is usually the
    # mountpoint but may be a subdirectory of it, in either /srv spelling.
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "$(dataset_for_path /srv/photos)" raw/photos
    assert_equal "$(dataset_for_path /var/srv/photos/2024)" raw/photos
    assert_equal "$(dataset_for_path /srv/files/todos)" raw/files
    assert_equal "$(dataset_for_path /srv/email/INBOX)" raw/email
    assert_equal "$(dataset_for_path /var/srv/calendar/primary)" raw/calendar
    assert_equal "$(dataset_for_path /var/lib/state/immich/postgres)" state/immich-postgres
    assert_equal "$(dataset_for_path /var/lib/state/agent/local)" state/agent-local
    run dataset_for_path /srv/not-a-dataset
    assert_failure
    # A shared prefix is not a match: /srv/files-extra is nobody's tree.
    run dataset_for_path /srv/files-extra
    assert_failure
}

@test "the longest mountpoint wins when datasets nest" {
    # No shipped dataset nests inside another mountpoint, but the resolver is
    # written for one; prove the branch rather than leaving it unreachable.
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    dataset_order=(raw/files state/nested)
    dataset_mount=(["raw/files"]=/var/srv/files ["state/nested"]=/var/srv/files/nested)
    assert_equal "$(dataset_for_path /srv/files/nested/x)" state/nested
    assert_equal "$(dataset_for_path /srv/files/other)" raw/files
}

@test "an immutable dataset is mounted only read-only" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    run dataset_volume_allowed 'Volume=/srv/music:/music:ro,z'
    assert_success
    run dataset_volume_allowed 'Volume=/srv/music:/music:z'
    assert_failure
    run dataset_volume_allowed 'Volume=/srv/wallpapers:/data:rw'
    assert_failure
    # raw/github carries a capture's originals, so a read-write mount is
    # allowed; raw/music stays a finding in either spelling.
    run dataset_volume_allowed 'Volume=/var/srv/github:/archive:rw,z'
    assert_success
    run dataset_volume_allowed 'Volume=/var/srv/music:/music:rw,z'
    assert_failure
    # user-mutable datasets may be written, and a non-dataset cache passes.
    run dataset_volume_allowed 'Volume=/srv/photos:/data/library:z'
    assert_success
    run dataset_volume_allowed 'Volume=/srv/files/todos:/workspace/todos:rw'
    assert_success
    run dataset_volume_allowed 'Volume=/var/lib/immich/ml-cache:/cache:z'
    assert_success
    # A state dataset is application state by definition, so it is writable.
    run dataset_volume_allowed 'Volume=/var/lib/state/agent/local:/opt/data:z'
    assert_success
    # An unclean source is nobody's dataset and must not read as allowed.
    run dataset_volume_allowed 'Volume=/var/./srv/music:/m:z'
    assert_failure
}

@test "every table-breaking mount in a quadlet directory is reported" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    dir=$BATS_TEST_TMPDIR/quadlets
    mkdir -p "$dir"
    cat >"$dir/bad.container" <<'EOF'
[Container]
Volume=/srv/music:/music:z
Volume=/srv/wallpapers/2019:/walls:rw
Volume=/var/./srv/files:/files:rw
Volume=/srv/not-a-dataset:/x:z
PodmanArgs=--volume /srv/music:/m:z
EOF
    run dataset_mount_findings "$dir"
    assert_success
    assert_output --partial "raw/music is immutable"
    assert_output --partial "raw/wallpapers is immutable"
    assert_output --partial "the source path is not clean"
    assert_output --partial "no dataset row covers it"
    assert_output --partial "volumes must use Volume="
}

@test "a quadlet that obeys the table has no findings" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    dir=$BATS_TEST_TMPDIR/clean
    mkdir -p "$dir"
    cat >"$dir/good.container" <<'EOF'
[Container]
Volume=/srv/music:/music:ro,z
Volume=/srv/photos:/data/library:z
Volume=/srv/files/todos:/workspace/todos:rw
Volume=/var/lib/immich/ml-cache:/cache:z
PodmanArgs=--memory=640m
EOF
    run dataset_mount_findings "$dir"
    assert_success
    assert_output ""
}

@test "a chmod cannot discard an operator ACL" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "${dataset_acl_mode:-}" passthrough
}

@test "init-zpool applies the ACL after the chmod that would cap it" {
    # chmod re-derives the ACL mask, so a grant applied before it survives as an
    # entry with `#effective:r-x` -- which is exactly how the general plane lost
    # its write access. The line order is the property under test.
    chmod_line=$(grep -n 'chmod "$(dataset_mode_for' hosts/server/scripts/init-zpool.sh | head -n1 | cut -d: -f1)
    acl_line=$(grep -n 'setfacl -R -P -m "$acl"' hosts/server/scripts/init-zpool.sh | head -n1 | cut -d: -f1)
    [[ -n $chmod_line && -n $acl_line ]]
    [[ $acl_line -gt $chmod_line ]]
}

@test "init-zpool applies the access and default ACLs in one pass" {
    run grep -qF 'setfacl -R -P -m "$acl" -d -m "$def"' \
        hosts/server/scripts/init-zpool.sh
    assert_success
}

@test "every path with an access ACL also declares a default" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    for path in "${!path_acl[@]}"; do
        [[ -n $(path_acl_default_for "$path") ]] || {
            printf 'no default ACL declared for %s\n' "$path" >&2
            return 1
        }
    done
}

@test "every dataset with an access ACL also declares a default" {
    # Without it, a repo the operator clones after boot is unwritable until the
    # next pass, which reads as a flaky agent rather than a missing grant.
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    for key in "${!dataset_root_acl[@]}"; do
        [[ -n $(dataset_acl_default_for "$key") ]] || {
            printf 'no default ACL declared for %s\n' "$key" >&2
            return 1
        }
    done
}

@test "the operator owns the GitHub archive" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "$(dataset_owner_for raw/github)" smores:smores
}

@test "the operator owns the wallpapers" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "$(dataset_owner_for raw/wallpapers)" smores:smores
}

@test "the retired tenant dataset is gone from every table" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    run test -z "${dataset_mount[state/apps]:-}"
    assert_success
    run test -z "${dataset_quota[state/apps]:-}"
    assert_success
    run test -z "${dataset_root_owner[state/apps]:-}"
    assert_success
}

@test "the datasets the fold left behind are retired from every table" {
    # The writers moved to /var/lib/cache, so a row here would create, mount,
    # chmod and quota a tree nothing reads.
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    for key in state/immich-media state/agent-model; do
        run test -z "${dataset_mount[$key]:-}"
        assert_success
        printf '%s\n' "${dataset_order[@]}" | grep -qxF "$key" && fail "$key is still in dataset_order"
        printf '%s\n' "${dataset_roots[@]}" | grep -qxF "$key" && fail "$key is still a dataset root"
        printf '%s\n' "${dataset_unrestored[@]}" | grep -qxF "$key" && fail "$key is still declared unrestored"
        run test -z "${dataset_quota[$key]:-}"
        assert_success
    done
}

@test "every ownership override names a known dataset" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    orphans=''
    for key in "${!dataset_root_owner[@]}" "${!dataset_root_mode[@]}"; do
        [[ -n ${dataset_mount[$key]:-} ]] && continue
        [[ " ${dataset_roots[*]} " == *" $key "* ]] && continue
        orphans="$orphans $key"
    done
    [[ -z $orphans ]] || printf 'override on an unknown dataset:%s\n' "$orphans" >&2
    assert_equal "$orphans" ""
}

@test "every dataset quota is on a known dataset and well formed" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    orphans=''
    for key in "${!dataset_quota[@]}"; do
        [[ -n ${dataset_mount[$key]:-} ]] || orphans="$orphans $key(unknown)"
        [[ ${dataset_quota[$key]} =~ ^[0-9]+[KMGT]$ ]] || orphans="$orphans $key(${dataset_quota[$key]})"
    done
    [[ -z $orphans ]] || printf 'bad quota:%s\n' "$orphans" >&2
    assert_equal "$orphans" ""
}


# The one writer whose size nobody chooses: a capture that outgrows its quota must
# fail a clone the unit reports, not fill the pool the whole host lives on. After
# T4 the archive is a directory inside tank/raw, so the bound is a project quota.
@test "the GitHub archive directory carries a project quota" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "${project_quota[/var/srv/github]:-}" 50G
    assert_equal "$(project_id_for /var/srv/github)" 7010
}

# The table names the operator rather than an id, so init-zpool resolves it when
# it chowns. That only works if the account exists by then, and the pool unit
# sets DefaultDependencies=no, so the ordering has to be explicit.
@test "the pool unit is ordered after the account owner exists" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    run grep -E '^After=.*systemd-sysusers.service' hosts/server/units/systemd/zpool.service
    assert_success
    run grep -E '^Wants=.*systemd-sysusers.service' hosts/server/units/systemd/zpool.service
    assert_success
}

@test "every mountpoint is under /var/srv or /var/lib" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    foreign=''
    for key in "${dataset_order[@]}"; do
        mountpoint=$(mountpoint_for "$key")
        case $mountpoint in
            /var/srv/* | /var/lib/*) ;;
            *) foreign="$foreign $key->$mountpoint" ;;
        esac
        [[ $key == raw/* || $key == state || $key == state/* ]] || foreign="$foreign $key"
    done
    [[ -z $foreign ]] || printf 'outside both roots:%s\n' "$foreign" >&2
    assert_equal "$foreign" ""
}

@test "every actual dataset has a declared parent dataset" {
    # A direct pool child has no slash; every nested dataset names its parent.
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    orphans=''
    for key in "${dataset_roots[@]}"; do
        [[ $key == */* ]] || continue
        parent=${key%%/*}
        [[ " ${dataset_parents[*]} " == *" $parent "* ]] || orphans="$orphans $key"
    done
    [[ -z $orphans ]] || printf 'no declared parent:%s\n' "$orphans" >&2
    assert_equal "$orphans" ""
}

# One live tree, one unit: a path restored by two units would be snapshotted
# twice with two retention histories.
@test "no live restore path belongs to two units" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    declare -A seen=()
    duplicates=''
    for unit in "${units[@]}"; do
        while IFS= read -r path; do
            live=$(snapshot_path_live "$path") || continue
            [[ -z ${seen[$live]:-} ]] || duplicates="$duplicates $live"
            seen[$live]=$unit
        done < <(service_paths_for "$unit")
    done
    [[ -z $duplicates ]] || printf 'in two units:%s\n' "$duplicates" >&2
    assert_equal "$duplicates" ""
}

# A dataset covered by no service path is a declared decision, not an omission:
# the state root is a container whose service directories are restored by their
# services. It must be listed in dataset_unrestored and nowhere else.
@test "every dataset is covered by a service path or declared unrestorable" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    missing=''
    for key in "${dataset_order[@]}"; do
        [[ " ${dataset_unrestored[*]:-} " == *" $key "* ]] && continue
        mountpoint=$(mountpoint_for "$key")
        covered=0
        for unit in "${units[@]}"; do
            while IFS= read -r path; do
                live=$(snapshot_path_live "$path") || continue
                [[ $mountpoint == "$live" || $mountpoint == "$live"/* ]] && {
                    covered=1
                    break 2
                }
            done < <(service_paths_for "$unit")
        done
        ((covered)) || missing="$missing $key"
    done
    [[ -z $missing ]] || printf 'no unit restores:%s\n' "$missing" >&2
    assert_equal "$missing" ""
}

@test "an unrestorable dataset is mounted and covered by no service path" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    orphans=''
    for key in "${dataset_unrestored[@]}"; do
        [[ -n ${dataset_mount[$key]:-} ]] || orphans="$orphans $key"
        mountpoint=$(mountpoint_for "$key")
        for unit in "${units[@]}"; do
            while IFS= read -r path; do
                live=$(snapshot_path_live "$path") || continue
                [[ $mountpoint == "$live" || $mountpoint == "$live"/* ]] && orphans="$orphans $key"
            done < <(service_paths_for "$unit")
        done
    done
    [[ -z $orphans ]] || printf 'unrestorable but restored or unmounted:%s\n' "$orphans" >&2
    assert_equal "$orphans" ""
}

@test "the state root carries no restore unit" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "${dataset_unrestored[*]:-}" state
}

@test "files pairs the vault with Syncthing state" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "$(service_paths_for files)" $'/raw/files\n/state/syncthing'
}

@test "photos pairs the library with the Immich state tree" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "$(service_paths_for photos)" $'/raw/photos\n/state/immich'
}

@test "Beszel backs up the hub state and not the agent cache" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "$(service_paths_for beszel)" /state/beszel
    assert_equal "$(dataset_for_path /var/lib/state/beszel)" state/beszel
    run path_backed_up /var/lib/cache/beszel-agent
    assert_failure
}

@test "Beszel's state is root-owned for the capability-dropped hub" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "$(dataset_owner_for state/beszel)" root:root
    assert_equal "$(dataset_mode_for state/beszel)" 0750
    # Every other state service keeps the shared application owner.
    assert_equal "$(dataset_owner_for state/opdshelf)" 1000:1000
}

@test "github restores without state" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "$(service_paths_for github)" /raw/github
}

@test "home restores the capture directory as a service" {
    # `/var/home` is a reserved stage path and no dataset row covers it, so the
    # capture is a directory inside the pooled state root. The unit key is the
    # service row the backup profiles walk.
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "$(service_paths_for home)" /state/home
    assert_equal "$(printf '%s\n' "${units[@]}" | grep -cx home)" 1
    assert_equal "$(printf '%s\n' "${services[@]}" | grep -cx home)" 1
}

@test "email and calendar pages are raw datasets" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "$(mountpoint_for raw/email)" /var/srv/email
    assert_equal "$(mountpoint_for raw/calendar)" /var/srv/calendar
}

# Mail and calendar pages are portable content in raw datasets; the collector's
# ledgers stay in state/agent-feeds. The feeds unit still restores one point in
# time (design #1204, #1267).
@test "state/agent-feeds is a feed dataset with its own restore unit" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "$(mountpoint_for state/agent-feeds)" /var/lib/state/agent/feeds
    assert_equal "$(printf '%s\n' "${dataset_order[@]}" | grep -cx state/agent-feeds)" 1
    assert_equal "$(printf '%s\n' "${units[@]}" | grep -cx feeds)" 1
    assert_equal "$(service_paths_for feeds)" $'/raw/email\n/raw/calendar\n/state/agent/feeds'
    assert_equal "$(readiness_instance state/agent-feeds)" state
}

# Readiness instances are reversible, because a unit file cannot carry a slash.
@test "readiness instance names map back to their dataset" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    mapping=''
    for key in "${dataset_roots[@]}"; do
        instance=$(readiness_instance "$key")
        [[ $(readiness_key "$instance") == "$key" ]] || mapping="$mapping $key"
    done
    [[ -z $mapping ]] || printf 'does not map back:%s\n' "$mapping" >&2
    assert_equal "$mapping" ""
}

# The image enables one unit per raw group (`zfs-ready@raw-photos`), and the
# table's roots name only `raw`, so a group's instance must resolve from the
# full order rather than from the roots.
@test "every raw group's readiness instance maps back to its key" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    mapping=''
    for key in "${dataset_order[@]}"; do
        [[ $key == raw/* ]] || continue
        instance=$(readiness_instance "$key")
        [[ $(readiness_key "$instance") == "$key" ]] || mapping="$mapping $key"
    done
    [[ -z $mapping ]] || printf 'does not map back:%s\n' "$mapping" >&2
    assert_equal "$mapping" ""
}

@test "a slashless instance is rejected" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    run readiness_key 'photos'
    assert_output ""
}

@test "an unknown kind is rejected" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    run readiness_key 'data-files'
    assert_output ""
}

# The old layout is gone from everything the image ships or the tests read. The
# retired `apps/data_plane` tests keep their historical wording. Only the old
# mount root is refused: `tank/` is a dataset name again now that the pool is
# named `tank`.
@test "no script, unit, image file, test or doc names /var/tank" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    leftover=$(grep -rl -- '/var/tank' \
        scripts hosts/server/units image docs 2>/dev/null || true)
    leftover+=$(grep -rl --exclude=storage-layout.bats -- '/var/tank' \
        tests/core tests/apps 2>/dev/null || true)
    assert_equal "$leftover" ""
}

# The declared ACL mode must reach both pool-creation paths, or it is decorative.
@test "init-zpool creates the pool with the declared ACL mode" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    run grep -cF -- '-O aclmode="$dataset_acl_mode"' hosts/server/scripts/init-zpool.sh
    assert_output "1"
}

@test "init-zpool re-asserts the ACL mode on an imported pool" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    run grep -cF 'zfs set "aclmode=$dataset_acl_mode" "$pool"' hosts/server/scripts/init-zpool.sh
    assert_output "1"
}

# --print-plan is the plan init-zpool executes, and it must stay side-effect
# free: stub zfs/zpool/blkid fail loudly if anything runs them.
@test "--print-plan matches the table and runs nothing" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    for bin in zfs zpool blkid; do
        printf '#!/bin/sh\necho "unexpected %s called" >&2\nexit 99\n' "$bin" >"$BATS_TEST_TMPDIR/$bin"
        chmod 0755 "$BATS_TEST_TMPDIR/$bin"
    done
    expected=$(for key in "${dataset_roots[@]}"; do
        printf '%s %s\n' "$(dataset_name "$key")" "$(dataset_root_mountpoint "$key")"
    done)
    run env PATH="$BATS_TEST_TMPDIR:$PATH" ZPOOL_DEVICE=/nonexistent \
        hosts/server/scripts/init-zpool.sh --print-plan
    assert_success
    assert_output "$expected"
}

# The cache root is a lifecycle root that init-zpool creates from dataset_roots.
# It has no dataset_mount row: its mountpoint, owner and mode come from the
# lifecycle and path tables, and it is never staged or restored.
@test "the cache root is created from dataset_roots, not a dataset row" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    printf '%s\n' "${dataset_roots[@]}" | grep -qxF cache || fail "cache is not a dataset root"
    assert_equal "$(dataset_root_mountpoint cache)" /var/lib/cache
    assert_equal "${dataset_mount[cache]:-}" ''
    # The shared cache root is root:root 0755 in path_owner/path_mode, not the
    # tenant-owned 1000:1000 0750 dataset default.
    assert_equal "$(dataset_owner_for cache)" root:root
    assert_equal "$(dataset_mode_for cache)" 0755
}

@test "cache is not a stageable dataset" {
    # A dataset_mount row would give cache a stage path and force it into
    # dataset_unrestored, changing the answer for every "is this a dataset"
    # reader. The root stays out of all three tables.
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    printf '%s\n' "${dataset_order[@]}" | grep -qxF cache && fail "cache is in dataset_order"
    for key in "${dataset_order[@]}"; do
        [[ $(dataset_stage_path "$key") == /lib/cache ]] && fail "$key stages at /lib/cache"
    done
    run dataset_for_stage_path /lib/cache
    assert_failure
}

@test "init-zpool creates the cache lifecycle root with atime tracking on" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    mkdir -p "$BATS_TEST_TMPDIR/bin"
    touch "$BATS_TEST_TMPDIR/device"
    cat >"$BATS_TEST_TMPDIR/bin/zfs" <<'SH'
#!/bin/sh
echo "zfs $*" >>"$STUB_LOG"
case $1 in
  list) exit 1 ;;
  *) exit 0 ;;
esac
SH
    cat >"$BATS_TEST_TMPDIR/bin/zpool" <<'SH'
#!/bin/sh
echo "zpool $*" >>"$STUB_LOG"
case $1 in
  list) exit 1 ;;
  *) exit 0 ;;
esac
SH
    for bin in blkid install chown chmod setfacl; do
        printf '#!/bin/sh\nexit 0\n' >"$BATS_TEST_TMPDIR/bin/$bin"
    done
    printf '#!/bin/sh\nexit 0\n' >"$BATS_TEST_TMPDIR/bin/mountpoint"
    chmod 0755 "$BATS_TEST_TMPDIR/bin"/*

    run env STUB_LOG="$BATS_TEST_TMPDIR/log" PATH="$BATS_TEST_TMPDIR/bin:$PATH" \
        ZPOOL_DEVICE="$BATS_TEST_TMPDIR/device" hosts/server/scripts/init-zpool.sh
    assert_success
    run grep -F 'zfs create -o canmount=on -o mountpoint=/var/lib/cache -o atime=on tank/cache' "$BATS_TEST_TMPDIR/log"
    assert_success
    run grep -F 'zfs set atime=on tank/cache' "$BATS_TEST_TMPDIR/log"
    assert_success
}

@test "init-zpool reasserts atime on an existing cache dataset" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    mkdir -p "$BATS_TEST_TMPDIR/bin"
    touch "$BATS_TEST_TMPDIR/device"
    cat >"$BATS_TEST_TMPDIR/bin/zfs" <<'SH'
#!/bin/sh
echo "zfs $*" >>"$STUB_LOG"
exit 0
SH
    cat >"$BATS_TEST_TMPDIR/bin/zpool" <<'SH'
#!/bin/sh
echo "zpool $*" >>"$STUB_LOG"
exit 0
SH
    for bin in blkid install chown chmod setfacl; do
        printf '#!/bin/sh\nexit 0\n' >"$BATS_TEST_TMPDIR/bin/$bin"
    done
    printf '#!/bin/sh\nexit 0\n' >"$BATS_TEST_TMPDIR/bin/mountpoint"
    chmod 0755 "$BATS_TEST_TMPDIR/bin"/*

    run env STUB_LOG="$BATS_TEST_TMPDIR/log" PATH="$BATS_TEST_TMPDIR/bin:$PATH" \
        ZPOOL_DEVICE="$BATS_TEST_TMPDIR/device" hosts/server/scripts/init-zpool.sh
    assert_success
    run grep -F 'zfs set atime=on tank/cache' "$BATS_TEST_TMPDIR/log"
    assert_success
    run grep -F 'zfs create' "$BATS_TEST_TMPDIR/log"
    assert_failure
}

# The four cache writers mount rebuildable paths. They pass because cache is
# rebuildable and outside every dataset row, not because a row claims them.
@test "the cache volumes still obey the mount rule" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    for path in /var/lib/cache/agent/model /var/lib/cache/immich/ml-cache \
        /var/lib/cache/immich/media /var/lib/cache/immich/valkey /var/lib/cache/mbx-cache; do
        run dataset_volume_allowed "Volume=$path:/data:z"
        assert_success
    done
}

# init-zpool must create the collection datasets before any child: a child
# cannot exist without its parent, and the failure is a bare
# "parent does not exist" on a host that is already in the window.
@test "init-zpool creates the roots before any child" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    mkdir -p "$BATS_TEST_TMPDIR/bin"
    touch "$BATS_TEST_TMPDIR/device"
    cat >"$BATS_TEST_TMPDIR/bin/zfs" <<'SH'
#!/bin/sh
echo "zfs $*" >>"$STUB_LOG"
case $1 in
  list) exit 1 ;;
  *) exit 0 ;;
esac
SH
    cat >"$BATS_TEST_TMPDIR/bin/zpool" <<'SH'
#!/bin/sh
echo "zpool $*" >>"$STUB_LOG"
case $1 in
  list) exit 1 ;;
  *) exit 0 ;;
esac
SH
    for bin in blkid install chown chmod setfacl; do
        printf '#!/bin/sh\nexit 0\n' >"$BATS_TEST_TMPDIR/bin/$bin"
    done
    printf '#!/bin/sh\nexit 0\n' >"$BATS_TEST_TMPDIR/bin/mountpoint"
    chmod 0755 "$BATS_TEST_TMPDIR/bin"/*

    run env STUB_LOG="$BATS_TEST_TMPDIR/log" PATH="$BATS_TEST_TMPDIR/bin:$PATH" \
        ZPOOL_DEVICE="$BATS_TEST_TMPDIR/device" hosts/server/scripts/init-zpool.sh
    assert_success
    raw_root=$(grep -n '^zfs create -o canmount=on -o mountpoint=/var/srv tank/raw$' "$BATS_TEST_TMPDIR/log" | cut -d: -f1)
    state_root=$(grep -n '^zfs create -o canmount=on -o mountpoint=/var/lib/state tank/state$' "$BATS_TEST_TMPDIR/log" | cut -d: -f1)
    if [[ -n $raw_root && -n $state_root ]] && ((raw_root < state_root)); then
        ordered=true
    else
        cat "$BATS_TEST_TMPDIR/log" >&2
        ordered=false
    fi
    assert "$ordered"
    run grep -F 'tank/state/apps' "$BATS_TEST_TMPDIR/log"
    assert_failure
    # A raw group is a directory now; init-zpool must not create its dataset.
    run grep -F 'tank/raw/files' "$BATS_TEST_TMPDIR/log"
    assert_failure
}

@test "raw datasets are staged at the root and state under /lib" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "$(dataset_stage_path raw/photos)" /photos
    assert_equal "$(dataset_stage_path raw/github)" /github
    assert_equal "$(dataset_stage_path state/immich-postgres)" /lib/state/immich/postgres
    assert_equal "$(dataset_stage_path state/opdshelf)" /lib/state/opdshelf
    assert_equal "$(dataset_for_stage_path /photos)" raw/photos
    assert_equal "$(dataset_for_stage_path /lib/state/immich/postgres)" state/immich-postgres
}

@test "stage paths are unique" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    local key path seen_paths=' '
    for key in "${dataset_order[@]}"; do
        path=$(dataset_stage_path "$key") || fail "no stage path for $key"
        if [[ $seen_paths == *" $path "* ]]; then fail "duplicate stage path $path"; fi
        seen_paths+="$path "
    done
}

@test "the state root owns every state service" {
    # SDLC #1380 T3 folded the per-service state datasets into tank/state. The
    # cache-bound two are T2's rows.
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "$(mountpoint_for state)" /var/lib/state
    assert_equal "$(dataset_name state)" tank/state
    assert_equal "$(dataset_root_for state/immich-postgres)" state
    assert_equal "$(dataset_name state/immich-postgres)" tank/state
    assert_equal "$(dataset_mount_for state/immich-postgres)" /var/lib/state
    assert_equal "$(dataset_relative_for state/immich-postgres)" immich/postgres
    assert_equal "$(readiness_instance state/immich-postgres)" state
    bad=''
    for key in "${dataset_order[@]}"; do
        case $key in
            state) continue ;;
            state/*) ;;
            *) continue ;;
        esac
        [[ $(dataset_root_for "$key") == state ]] || bad="$bad $key"
        [[ $(mountpoint_for "$key") == /var/lib/state/* ]] || bad="$bad $key(path)"
    done
    [[ -z $bad ]] || printf 'not in the state root:%s\n' "$bad" >&2
    assert_equal "$bad" ""
}

@test "the state root and its services share one readiness unit" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "$(readiness_instance state)" state
    assert_equal "$(readiness_key state)" state
    assert_equal "$(readiness_instance state/agent-feeds)" state
    run readiness_key state-apps
    assert_failure
    run readiness_key state-agent-feeds
    assert_failure
}

@test "the state root and its services are staged under /lib/state" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "$(dataset_stage_path state)" /lib/state
    assert_equal "$(dataset_stage_path state/navidrome)" /lib/state/navidrome
}

@test "every plain directory the boot creates sits inside the state root" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert test "${#state_plain_dirs[@]}" -gt 0
    for path in "${state_plain_dirs[@]}"; do
        [[ $path == /var/lib/state/* ]] || {
            printf 'plain state directory outside the root: %s\n' "$path" >&2
            return 1
        }
    done
}

@test "the state root is declared as a migration target" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "$(dataset_target_for state)" /var/lib/state
}

# ---------------------------------------------------------------------------
# Target lifecycle layout (SDLC #1380, T1). These tests describe the layout
# T2..T4 migrate onto; the operative per-dataset tests above still prove the
# host that boots today.
# ---------------------------------------------------------------------------

@test "the lifecycle layout is raw, state and cache" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "${lifecycle_order[*]}" "raw state cache"
    assert_equal "${lifecycle_mount[raw]}" /var/srv
    assert_equal "${lifecycle_mount[state]}" /var/lib/state
    assert_equal "${lifecycle_mount[cache]}" /var/lib/cache
    assert_equal "${lifecycle_class[raw]}" raw
    assert_equal "${lifecycle_class[state]}" state
    assert_equal "${lifecycle_class[cache]}" cache
    assert_equal "${#lifecycle_parent[@]}" 0
}

@test "the lifecycle plan is deterministic and names each dataset once" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "$(lifecycle_plan)" \
        $'tank/raw /var/srv raw\ntank/state /var/lib/state state\ntank/cache /var/lib/cache cache'
}

@test "sourcing the table twice reproduces the plans byte for byte" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    lifecycle_before=$(lifecycle_plan)
    service_plan_before=$(service_plan)
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "${#lifecycle_order[@]}" 3
    assert_equal "$(lifecycle_plan)" "$lifecycle_before"
    assert_equal "$(service_plan)" "$service_plan_before"
}

@test "a path resolves to its lifecycle class by the longest root" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "$(path_class_for /var/srv)" raw
    assert_equal "$(path_class_for /var/srv/photos/2024)" raw
    assert_equal "$(path_class_for /srv/files/todos)" raw
    assert_equal "$(path_class_for /srv)" raw
    assert_equal "$(path_class_for /var/lib/state)" state
    assert_equal "$(path_class_for /var/lib/state/immich/site)" state
    assert_equal "$(path_class_for /var/lib/state/immich/postgres)" state
    assert_equal "$(path_class_for /var/lib/cache)" cache
    assert_equal "$(path_class_for /var/lib/cache/immich/media)" cache
    run path_class_for /var/lib/other
    assert_failure
    run path_class_for /srv-extra
    assert_failure
}

@test "mutability follows the path class and the user content rule" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "$(path_mutability_for /var/srv/files)" user-mutable
    assert_equal "$(path_mutability_for /srv/photos)" user-mutable
    assert_equal "$(path_mutability_for /var/srv/books/title/x.epub)" user-mutable
    assert_equal "$(path_mutability_for /var/srv/email)" user-mutable
    assert_equal "$(path_mutability_for /var/srv/calendar)" user-mutable
    assert_equal "$(path_mutability_for /var/srv/github)" user-mutable
    assert_equal "$(path_mutability_for /var/srv/music)" immutable
    assert_equal "$(path_mutability_for /var/srv/wallpapers)" immutable
    assert_equal "$(path_mutability_for /var/lib/state/agent/feeds)" mutable
    assert_equal "$(path_mutability_for /var/lib/cache/immich/media)" rebuildable
}

@test "the dataset and path mutability tables agree on every shared key" {
    # Two tables describe what an application may write and nothing cross-checks
    # them, so a row added to one and forgotten in the other would be a silent
    # contradiction. A dataset's mountpoint is the key they share.
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    for key in "${!dataset_mutability[@]}"; do
        path=${dataset_mount[$key]:-}
        [[ -n $path ]] || continue
        assert_equal "$(path_mutability_for "$path")" "${dataset_mutability[$key]}" \
            "dataset_mutability[$key] disagrees with path_mutability[$path]"
    done
}

@test "the target ownership keeps the operator and tenant boundaries" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "$(path_owner_for /var/srv)" smores:smores
    assert_equal "$(path_mode_for /var/srv)" 0751
    assert_equal "$(path_owner_for /srv/github)" smores:smores
    assert_equal "$(path_owner_for /var/srv/wallpapers)" smores:smores
    assert_equal "$(dataset_owner_for raw/photos)" smores:smores
    assert_equal "$(dataset_mode_for raw/photos)" 0750
    run test -z "${path_owner[/var/lib/state/apps]:-}"
    assert_success
}

@test "every project quota is well formed and on a classified path" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    bad=''
    for path in "${!project_quota[@]}"; do
        [[ ${project_quota[$path]} =~ ^[0-9]+[KMGT]$ ]] || bad="$bad $path(${project_quota[$path]})"
        path_class_for "$path" >/dev/null || bad="$bad $path(no class)"
    done
    [[ -z $bad ]] || printf 'bad project quota:%s\n' "$bad" >&2
    assert_equal "$bad" ""
}

@test "the retired tenant rows are gone from the quota tables" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    run test -z "$(project_quota_for /var/lib/state/apps)"
    assert_success
    run test -z "$(project_quota_for /var/lib/cache/apps/containers)"
    assert_success
    run test -z "$(project_id_for /var/lib/cache/apps/containers)"
    assert_success
}

@test "the bounded writers keep their project quotas" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "$(project_quota_for /var/srv/github)" 50G
    assert_equal "$(project_quota_for /var/lib/cache/immich/media)" 100G
    assert_equal "$(project_quota_for /var/lib/cache/mbx-cache)" 50G
}

@test "the mbx-cache tree is owned by uid 65532 and carries its own hard quota" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "$(path_class_for /var/lib/cache/mbx-cache)" cache
    assert_equal "$(path_mutability_for /var/lib/cache/mbx-cache)" rebuildable
    assert_equal "$(path_owner_for /var/lib/cache/mbx-cache)" 65532:65532
    assert_equal "$(path_mode_for /var/lib/cache/mbx-cache)" 0750
    assert_equal "$(project_quota_for /var/lib/cache/mbx-cache)" 50G
    assert_equal "$(project_id_for /var/lib/cache/mbx-cache)" 7003
    run path_backed_up /var/lib/cache/mbx-cache
    assert_failure
}

@test "every project id is unique and paired with a quota" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    declare -A seen=()
    bad=''
    for path in "${!project_quota[@]}"; do
        id=$(project_id_for "$path")
        [[ $id =~ ^[0-9]+$ ]] || bad="$bad $path(no id)"
        [[ -z ${seen[$id]:-} ]] || bad="$bad $path(duplicate id $id)"
        seen[$id]=$path
    done
    for path in "${!project_id[@]}"; do
        [[ -n ${project_quota[$path]:-} ]] || bad="$bad $path(no quota)"
    done
    [[ -z $bad ]] || printf 'bad project id:%s\n' "$bad" >&2
    assert_equal "$bad" ""
}

@test "every operative dataset has one target path and class" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    declare -A seen=()
    bad=''
    for key in "${dataset_order[@]}"; do
        target=$(dataset_target_for "$key") || {
            bad="$bad $key(no target)"
            continue
        }
        [[ -z ${seen[$target]:-} ]] || bad="$bad $key(duplicate $target)"
        seen[$target]=$key
        class=$(path_class_for "$target") || {
            bad="$bad $key(no class for $target)"
            continue
        }
        case $key in
            raw/*) want=raw ;;
            state) want=state ;;
            state/*) want=state ;;
        esac
        [[ $class == "$want" ]] || bad="$bad $key($class, want $want)"
        mount=''
        for lifecycle in "${lifecycle_order[@]}"; do
            root=${lifecycle_mount[$lifecycle]}
            [[ $target == "$root" || $target == "$root"/* ]] && mount=$lifecycle
        done
        [[ -n $mount ]] || bad="$bad $key($target outside every lifecycle root)"
    done
    for key in "${!dataset_target_path[@]}"; do
        [[ -n ${dataset_mount[$key]:-} ]] || bad="$bad $key(unknown dataset)"
    done
    [[ -z $bad ]] || printf 'bad migration target:%s\n' "$bad" >&2
    assert_equal "$bad" ""
}

@test "cache is a lifecycle root but never a backup root" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "${backup_roots[*]}" "/var/srv /var/lib/state"
    assert_equal "${cache_roots[*]}" "/var/lib/cache"
    for root in "${cache_roots[@]}"; do
        run path_backed_up "$root"
        assert_failure
        run path_backed_up "$root/immich/media"
        assert_failure
    done
    run path_backed_up /srv/photos
    assert_success
    run path_backed_up /var/lib/state/opdshelf
    assert_success
    run path_backed_up /var/lib/other
    assert_failure
}

@test "the restic repository mount is a declared write root and never a backup path" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "$(host_write_root_for /var/lib/restic/ssd/restic)" repository
    run path_backed_up /var/lib/restic/ssd/restic
    assert_failure
    run path_backed_up /var/lib/restic/ssd/restic/data
    assert_failure
}

@test "a service path translates to its live backup path" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "$(snapshot_path_live /raw)" /var/srv
    assert_equal "$(snapshot_path_live /raw/photos)" /var/srv/photos
    assert_equal "$(snapshot_path_live /state)" /var/lib/state
    assert_equal "$(snapshot_path_live /state/immich/postgres)" /var/lib/state/immich/postgres
    run snapshot_path_live /cache/immich/media
    assert_failure
    for entry in "${lifecycle_snapshot_roots[@]}"; do
        [[ ${entry#*:} != /var/lib/cache* ]] || fail "a snapshot root names cache"
    done
}

@test "the cache move table covers every tree the design names" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "${cache_move_order[*]}" "model immich-media valkey ml-cache"
    bad=''
    for key in "${cache_move_order[@]}"; do
        [[ -n ${cache_source_path[$key]:-} ]] || bad="$bad $key(no source)"
        [[ -n ${cache_target_path[$key]:-} ]] || bad="$bad $key(no target)"
        [[ $(path_class_for "$(cache_target_for "$key")") == cache ]] ||
            bad="$bad $key(not cache)"
    done
    [[ -z $bad ]] || printf 'bad cache move:%s\n' "$bad" >&2
    assert_equal "$bad" ""
}

@test "the cache root is traversable" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "$(path_owner_for /var/lib/cache)" root:root
    assert_equal "$(path_mode_for /var/lib/cache)" 0755
    run test -z "${path_owner[/var/lib/cache/apps]:-}"
    assert_success
    run test -z "${path_owner[/var/lib/cache/apps/containers]:-}"
    assert_success
}

@test "every quota'd cache path has a declared project id" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    bad=''
    for path in "${!project_quota[@]}"; do
        [[ $(path_class_for "$path") == cache ]] || continue
        id=$(project_id_for "$path")
        [[ $id =~ ^[0-9]+$ ]] || bad="$bad $path(no id)"
        [[ $(project_quota_for "$path") =~ ^[0-9]+[KMGT]$ ]] || bad="$bad $path(quota)"
    done
    [[ -z $bad ]] || printf 'bad cache project:%s\n' "$bad" >&2
    assert_equal "$bad" ""
    assert_equal "$(project_id_for /var/lib/cache/immich/media)" 7001
    assert_equal "$(project_id_for /var/lib/cache/mbx-cache)" 7003
}

@test "the cache readiness instance is the lifecycle root" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "$(readiness_instance cache)" cache
    assert_equal "$(readiness_key cache)" cache
    assert_equal "$(readiness_mountpoint cache)" /var/lib/cache
    assert_equal "$(readiness_mountpoint raw/files)" /var/srv/files
    run readiness_mountpoint photos
    assert_failure
}

# The image enables `zfs-ready@cache`, and the lifecycle table is the only place
# that names the cache root: a mountpoint resolved from `dataset_mount` alone
# dies on `:?` before the mount is ever checked, so the unit fails on a host
# where `tank/cache` is mounted exactly where the table says it is.
@test "zfs-ready proves the cache lifecycle root from the lifecycle mount" {
    root=$BATS_TEST_TMPDIR/root
    bin=$BATS_TEST_TMPDIR/bin
    mkdir -p "$root/var/lib/cache" "$bin"
    cat >"$bin/zfs" <<'STUB'
#!/usr/bin/env bash
# One dataset exists, is mounted, and reports the lifecycle mountpoint.
case $1 in
list) [[ $* == *tank/cache* ]] ;;
get)
    [[ ${*: -1} == tank/cache ]] || exit 1
    case $5 in
    mounted) printf 'yes\n' ;;
    mountpoint) printf '%s\n' "$ZFS_STUB_MOUNTPOINT" ;;
    canmount) printf 'on\n' ;;
    *) exit 1 ;;
    esac
    ;;
*) exit 1 ;;
esac
STUB
    chmod +x "$bin/zfs"
    printf '1 1 0:1 / %s rw - zfs tank/cache rw\n' "$root/var/lib/cache" >"$BATS_TEST_TMPDIR/mountinfo"
    run env PATH="$bin:$PATH" STORAGE_MOUNT_ROOT=$root \
        ZFS_STUB_MOUNTPOINT=$root/var/lib/cache \
        ZFS_READY_MOUNTINFO=$BATS_TEST_TMPDIR/mountinfo \
        "$repo_root/hosts/server/scripts/zfs-ready.sh" cache
    refute_output --partial "unknown dataset key"
    assert_success
}

@test "the cache targets name the published paths" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "$(cache_target_for model)" /var/lib/cache/agent/model
    assert_equal "$(cache_target_for immich-media)" /var/lib/cache/immich/media
}

@test "the service table replaces the restore units one for one" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "${services[*]}" "${units[*]}"
}

@test "every service path is a backed-up raw or state path" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    bad=''
    for service in "${services[@]}"; do
        count=0
        while IFS= read -r path; do
            count=$((count + 1))
            [[ $path == /raw/* || $path == /state/* ]] || bad="$bad $service:$path(not stable)"
            live=$(snapshot_path_live "$path") || {
                bad="$bad $service:$path(no live path)"
                continue
            }
            path_class_for "$live" >/dev/null || bad="$bad $service:$path(no class)"
            path_backed_up "$live" || bad="$bad $service:$path(cache)"
        done < <(service_paths_for "$service")
        ((count > 0)) || bad="$bad $service(no paths)"
    done
    [[ -z $bad ]] || printf 'bad service path:%s\n' "$bad" >&2
    assert_equal "$bad" ""
}

@test "no snapshot path belongs to two services" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    declare -A seen=()
    bad=''
    for service in "${services[@]}"; do
        while IFS= read -r path; do
            [[ -z ${seen[$path]:-} ]] || bad="$bad $path(${seen[$path]},$service)"
            seen[$path]=$service
        done < <(service_paths_for "$service")
    done
    [[ -z $bad ]] || printf 'shared snapshot path:%s\n' "$bad" >&2
    assert_equal "$bad" ""
}

@test "every service has a cadence and only declared hooks" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    bad=''
    for service in "${services[@]}"; do
        case $(service_cadence_for "$service") in
            hourly | daily) ;;
            *) bad="$bad $service($(service_cadence_for "$service"))" ;;
        esac
    done
    [[ -z $bad ]] || printf 'bad cadence:%s\n' "$bad" >&2
    assert_equal "$bad" ""
    assert_equal "$(service_cadence_for photos)" hourly
    assert_equal "$(service_cadence_for music)" daily
    assert_equal "$(service_cadence_for github)" daily
    assert_equal "$(service_hook_for photos)" /var/lib/materia/scripts/immich-dump.sh
    assert_equal "$(service_hook_for files)" ""
}

@test "the declared hook is shipped at the path the table names" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    hook=$(service_hook_for photos)
    [[ $hook == /var/lib/materia/scripts/immich-dump.sh ]]
    grep -qF 'Scripts = ["immich-dump.sh"]' apps/materia/components/immich/MANIFEST.toml
    grep -qF 'ExecStart=/var/lib/materia/scripts/immich-dump.sh' apps/materia/components/immich/immich-dump.service
    refute [ -e hosts/server/scripts/immich-dump.sh ]
}

@test "the service plan is stable and names every service once" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    plan=$(service_plan)
    assert_equal "$(printf '%s\n' "$plan" | grep -c .)" "${#services[@]}"
    assert_equal "$(printf '%s\n' "$plan" | head -n 1)" \
        "files hourly /raw/files /state/syncthing"
    assert_equal "$(printf '%s\n' "$plan" | grep '^photos ')" \
        "photos hourly /raw/photos /state/immich /var/lib/materia/scripts/immich-dump.sh"
    assert_equal "$(service_plan)" "$plan"
}

# ---------------------------------------------------------------------------
# T4: the raw groups are one dataset, tank/raw, mounted at /var/srv.
# ---------------------------------------------------------------------------

@test "the raw root is the only raw dataset and it holds every group" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "${dataset_roots[0]}" raw
    printf '%s\n' "${dataset_roots[@]}" | grep -qxF raw
    for key in "${dataset_order[@]}"; do
        [[ $key == raw/* ]] || continue
        printf '%s\n' "${dataset_roots[@]}" | grep -qxF "$key" && fail "$key is still a dataset"
        assert_equal "$(dataset_root_for "$key")" raw
        assert_equal "$(dataset_root_name "$key")" tank/raw
        assert_equal "$(dataset_mount_for "$key")" /var/srv
    done
}

@test "the migration order moves the largest raw groups last" {
    # The measured `used` decides; this list is the documented tie-break, so its
    # tail is the expectation the runbook names.
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    assert_equal "${#raw_merge_order[@]}" 8
    assert_equal "${raw_merge_order[-2]}" raw/music
    assert_equal "${raw_merge_order[-1]}" raw/photos
    for key in "${dataset_order[@]}"; do
        [[ $key == raw/* ]] || continue
        printf '%s\n' "${raw_merge_order[@]}" | grep -qxF "$key" || fail "$key is not in the merge order"
    done
}

@test "init-zpool applies a raw project quota only when the root is mounted" {
    # shellcheck source=/dev/null
    source hosts/server/scripts/storage-layout.sh
    run grep -F 'projectquota@$project=$quota' hosts/server/scripts/init-zpool.sh
    assert_success
    run grep -F '! mountpoint -q "$path"' hosts/server/scripts/init-zpool.sh
    assert_success
}

@test "zfs-ready proves the raw root after a group dataset is turned off" {
    run grep -F 'dataset_root_name "$key"' hosts/server/scripts/zfs-ready.sh
    assert_success
    run grep -F "canmount" hosts/server/scripts/zfs-ready.sh
    assert_success
}

@test "the GitHub archive accepts the raw root as its mount after the merge" {
    run grep -F 'GITHUB_CAPTURE_RAW_ROOT:-/var/srv' apps/materia/components/host-jobs/github-capture.sh
    assert_success
    run grep -F 'is_mountpoint "$raw_root"' apps/materia/components/host-jobs/github-capture.sh
    assert_success
}
