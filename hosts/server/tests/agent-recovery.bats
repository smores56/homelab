#!/usr/bin/env bats
# bats file_tags=core
# The personal agent's recovery shape after the general deployment was retired.
#
# The two-deployment authority split is gone: one agent state tree, one media
# sidecar tree, and no repo or general dataset on the host. These checks hold the
# remaining datasets to their restore units and keep the retired paths from
# coming back; the backup plane's snapshot and restore behaviour belongs to the
# resticprofile suite.
#
#   bats hosts/server/tests/agent-recovery.bats
load ../../../tests/helpers

layout() {
    PYTHONPATH="${repo_root:-$PWD}/units/tooling/src" python3 -m homelab.tooling.cli storage-layout "$@"
}

# The datasets the personal side owns, and their restore units.
personal_datasets=(state/agent-local state/agent-media raw/files raw/photos raw/music
    raw/wallpapers raw/github state/syncthing-config state/immich-postgres
    state/immich-dumps state/opdshelf)

@test "the personal datasets each belong to one restore unit" {
    local key owners unit path live
    mapfile -t declared_units < <(layout array units)
    for key in "${personal_datasets[@]}"; do
        owners=()
        for unit in "${declared_units[@]}"; do
            while IFS= read -r path; do
                live=$(layout snapshot_path_live "$path") || continue
                mountpoint=$(layout mountpoint_for "$key")
                [[ $live == "$mountpoint" || $mountpoint == "$live"/* ]] && owners+=("$unit")
            done < <(layout service_paths_for "$unit")
        done
        ((${#owners[@]} == 1)) || {
            printf '%s is restored by %d units: %s\n' "$key" "${#owners[@]}" "${owners[*]}" >&2
            return 1
        }
    done
}

@test "the personal agent state is one restore unit" {
    assert_equal "$(layout service_paths_for agent-local)" /state/agent/local
    assert_equal "$(layout service_paths_for agent-media)" /state/agent/media
    assert_equal "$(layout array units | grep -cx agent-local)" 1
    assert_equal "$(layout array units | grep -cx agent-media)" 1
}

@test "the retired datasets and restore units are gone" {
    run layout dataset_for_path /var/srv/git
    assert_failure
    # The state root still covers the path, but no dataset row may name it.
    run layout dataset_for_path /var/lib/state/agent/general
    assert_output state
    run layout service_paths_for git
    assert_failure
    run layout service_paths_for agent-general
    assert_failure
}

@test "no agent unit mounts the retired repo or general tree" {
    local unit
    for unit in apps/materia/components/agent/agent-*.container; do
        ! grep -qE 'Volume=/(var/)?srv/git|Volume=/var/lib/state/agent/general' "$unit"
    done
}

@test "the model server stays read-only" {
    grep -qxF 'ReadOnly=true' apps/materia/components/agent/agent-model.container
}

@test "the retired general units and configs are not in the tree" {
    for path in hosts/server/units/quadlet/agent-general.container \
        hosts/server/units/quadlet/agent-general.network \
        hosts/server/units/quadlet/agent-proxy.container \
        apps/materia/components/agent/agent-general.container \
        apps/materia/components/agent/agent-general.network \
        hosts/server/rootfs/usr/share/homelab/agent/general-config.json; do
        test ! -e "$path"
    done
}
