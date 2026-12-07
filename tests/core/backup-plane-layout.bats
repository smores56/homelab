#!/usr/bin/env bats
# bats file_tags=core
# The backup plane's shared layout contract (SDLC #1380 T8).
#
# T1 landed the authoritative declarations on main: the lifecycle datasets, the
# path classes, the cache boundary, the service table and the stable
# snapshot-path mapping. T2, T3 and T4 move the host onto exactly those
# declarations; T5 opens the run; T6 stages the three run roots and tags one
# Restic snapshot per service; T7 names the reader's view after the same
# services. This file pins the declarations those branches implement so a
# rebase cannot drift one of them: it reads hosts/server/scripts/storage-layout.sh
# and asserts the plan, never prose.
#
#   bats tests/core/backup-plane-layout.bats
load ../helpers

layout=hosts/server/scripts/storage-layout.sh

# layout_fn <function> [args...]: call one declaration and print its result.
layout_fn() {
    bash -c 'set -euo pipefail; source "$1"; shift; "$@"' _ "$layout" "$@"
}

# layout_array <name>: every element of a declared array, one per line.
layout_array() {
    bash -c 'set -euo pipefail; source "$1"; declare -n a="$2"; printf "%s\n" "${a[@]}"' \
        _ "$layout" "$1"
}

# layout_keys <name>: every key of a declared associative array, one per line.
layout_keys() {
    bash -c 'set -euo pipefail; source "$1"; declare -n a="$2"; printf "%s\n" "${!a[@]}"' \
        _ "$layout" "$1"
}

# layout_assoc <name> <key>: one associative-array value.
layout_assoc() {
    bash -c 'set -euo pipefail; source "$1"; declare -n a="$2"; printf "%s" "${a[$3]}"' \
        _ "$layout" "$1" "$2"
}

@test "the lifecycle plan is the four datasets T2, T3 and T4 migrate onto" {
    run layout_fn lifecycle_plan
    assert_success
    assert_output "tank/raw /var/srv raw
tank/state /var/lib/state state
tank/state/apps /var/lib/state/apps state
tank/cache /var/lib/cache cache"
}

@test "only the tenant boundary nests inside a lifecycle dataset" {
    assert_equal "$(layout_keys lifecycle_parent)" "state/apps"
    assert_equal "$(layout_assoc lifecycle_parent state/apps)" "state"
    root=$(layout_assoc lifecycle_mount state)
    child=$(layout_assoc lifecycle_mount state/apps)
    [[ $child == "$root"/* ]] || fail "$child is not under $root"
}

@test "every operative dataset lands under the lifecycle class its target declares" {
    while IFS= read -r key; do
        target=$(layout_fn dataset_target_for "$key") ||
            fail "no target path for dataset $key"
        class=$(layout_fn path_class_for "$target") ||
            fail "target $target for $key is outside every lifecycle root"
        case $key in
        raw/*) want=raw ;;
        # T2 moves the rebuildable state trees onto the cache root.
        state/immich-media | state/agent-model) want=cache ;;
        state | state/*) want=state ;;
        *) fail "unexpected dataset key $key" ;;
        esac
        assert_equal "$class" "$want"
        case $want in
        raw) [[ $target == /var/srv/* ]] || fail "$key lands outside raw: $target" ;;
        state) [[ $target == /var/lib/state || $target == /var/lib/state/* ]] ||
            fail "$key lands outside state: $target" ;;
        cache) [[ $target == /var/lib/cache/* ]] || fail "$key lands outside cache: $target" ;;
        esac
    done < <(layout_array dataset_order)
}

@test "the T2 cache, T3 state and T4 raw migration targets are exact" {
    assert_equal "$(layout_fn dataset_target_for state/agent-model)" \
        "/var/lib/cache/agent/model"
    assert_equal "$(layout_fn dataset_target_for state/immich-media)" \
        "/var/lib/cache/immich/media"
    assert_equal "$(layout_fn dataset_target_for state/navidrome)" \
        "/var/lib/state/navidrome"
    assert_equal "$(layout_fn dataset_target_for raw/photos)" "/var/srv/photos"
    assert_equal "$(layout_fn dataset_target_for raw/repo-archive)" "/var/srv/repo-archive"
    # T2's tenant Podman storage is a quota'd cache subdirectory, not a backup
    # root and not a dataset.
    assert_equal "$(layout_fn project_quota_for /var/lib/cache/apps/containers)" 100G
    assert_equal "$(layout_fn project_quota_for /var/lib/cache/immich/media)" 100G
}

@test "the migration map covers every operative dataset exactly once" {
    assert_equal "$(layout_keys dataset_target_path | sort)" \
        "$(layout_array dataset_order | sort)"
}

@test "cache is a lifecycle root and never a backup root" {
    assert_equal "$(layout_array backup_roots)" "/var/srv
/var/lib/state"
    assert_equal "$(layout_array cache_roots)" "/var/lib/cache"

    run layout_fn path_backed_up /var/lib/cache/apps/containers
    assert_failure
    run layout_fn path_backed_up /var/lib/cache/immich/media
    assert_failure
    run layout_fn path_backed_up /var/srv/photos
    assert_success
    run layout_fn path_backed_up /var/lib/state/apps
    assert_success
}

# T6's verifier judges the services this table names, and its freshness budget
# comes from the same cadence T5 uses to open a run. The target set is the
# current restore-unit set: the migration must not lose a recovery point.
@test "the verifier's service set is the restore-unit set, one recovery point per service" {
    assert_equal "$(layout_array services | sort)" "$(layout_array units | sort)"
    while IFS= read -r service; do
        paths=$(layout_fn service_paths_for "$service") ||
            fail "service $service has no snapshot paths"
        [[ -n $paths ]] || fail "service $service has an empty path set"
    done < <(layout_array services)
}

# The stable paths T6 stages at /raw, /state and /state/apps, and the reader T7
# resolves, are the same paths: every service path maps to a live lifecycle
# path, and no service can name the cache root.
@test "the stager and the reader share stable paths, and no service path reaches cache" {
    while IFS= read -r service; do
        while IFS= read -r path; do
            [[ $path == /raw || $path == /raw/* || $path == /state || $path == /state/* ]] ||
                fail "$service names non-lifecycle path $path"
            live=$(layout_fn snapshot_path_live "$path") ||
                fail "$service path $path has no live mapping"
            case $live in
            /var/srv | /var/srv/* | /var/lib/state | /var/lib/state/*) ;;
            *) fail "$service path $path maps outside raw/state: $live" ;;
            esac
            class=$(layout_fn path_class_for "$live")
            [[ $class != cache ]] || fail "$service path $path maps into the cache root"
        done < <(layout_fn service_paths_for "$service")
    done < <(layout_array services)
}

# The three roots T6 binds are the T1 snapshot roots plus the tenant child T1
# declares. The cache lifecycle root has no staged path, and the reader T7
# exposes the same /raw and /state names.
@test "the staging roots are raw, state and state/apps, with no cache root" {
    assert_equal "$(layout_array lifecycle_snapshot_roots)" "/raw:/var/srv
/state:/var/lib/state"
    assert_equal "$(layout_fn snapshot_path_live /state/apps)" "/var/lib/state/apps"
    assert_equal "$(layout_fn snapshot_path_live /raw/photos)" "/var/srv/photos"
    run layout_fn snapshot_path_live /cache
    assert_failure
}

# T5 selects by cadence and T6 verifies the same set; the two daily services are
# the raw-only scans that do not fit the hourly budget.
@test "the service cadence and hook columns are the run selection inputs" {
    assert_equal "$(layout_fn service_cadence_for music)" daily
    assert_equal "$(layout_fn service_cadence_for repo-archive)" daily
    assert_equal "$(layout_fn service_cadence_for photos)" hourly
    assert_equal "$(layout_fn service_hook_for photos)" /usr/libexec/immich-dump
    assert_equal "$(layout_fn service_hook_for files)" ""
}

@test "the reader's live paths are the state root, not the pre-T3 per-service trees" {
    legacy=(/var/lib/apps /var/lib/immich/postgres /var/lib/immich/dumps
        /var/lib/syncthing/config /var/lib/opdshelf /var/lib/navidrome
        /var/lib/agent/local /var/lib/agent/general /var/lib/agent/feeds
        /var/lib/agent/media)
    while IFS= read -r service; do
        while IFS= read -r path; do
            live=$(layout_fn snapshot_path_live "$path") ||
                fail "$service path $path has no live mapping"
            for old in "${legacy[@]}"; do
                [[ $live != "$old" && $live != "$old"/* ]] ||
                    fail "$service path $path still maps to $old"
            done
        done < <(layout_fn service_paths_for "$service")
    done < <(layout_array services)
}

# T7 exposes one view per service. A service name is a path segment, and the
# view names are exactly the resting service set, not a dataset or a unit name.
@test "every service is one reader view and no service name is a path" {
    while IFS= read -r service; do
        [[ $service != */* ]] || fail "service $service is not one path segment"
        [[ $service != *\ * ]] || fail "service $service carries whitespace"
    done < <(layout_array services)
    assert_equal "$(layout_array services | sort -u | wc -l)" \
        "$(layout_array services | wc -l)"
}
