#!/usr/bin/env bats
# bats file_tags=materia
# apps/materia/components/syncthing is the hand-maintained native Materia
# source for the file service's image, storage and host-check metadata. These
# assert the committed component and hand its units to the tools the host would
# use.
#
# The component is the only source: the static unit files are retired, and the
# tests below refuse to let them return.
#
#   bats apps/materia/tests/syncthing-materia.bats
#
# resticprofile and systemd-analyze are not host tools; a host without one
# reports a skip that names it, and CI installs both.
load ../../../tests/helpers

load ../../../tests/helpers-systemd
# shellcheck disable=SC2154 # helpers.bash assigns repo_root when it is loaded
materia=$repo_root/apps/materia

@test "the Syncthing component has its resources" {
    assert [ -f "$materia/components/syncthing/MANIFEST.toml" ]
    assert [ -f "$materia/components/syncthing/syncthing.container" ]
    assert [ -f "$materia/components/syncthing/syncthing-hostcheck.container" ]
    assert [ -f "$materia/components/syncthing/syncthing-gui-proxy.service" ]
    assert [ -f "$materia/components/syncthing/profiles.toml" ]
    grep -qF 'Image=docker.io/syncthing/syncthing:latest' \
        "$materia/components/syncthing/syncthing.container"
    grep -qF 'Image=ghcr.io/smores56/homelab/agent-runtime:latest' \
        "$materia/components/syncthing/syncthing-hostcheck.container"
    grep -qF 'Requires=syncthing-hostcheck.service' \
        "$materia/components/syncthing/syncthing-gui-proxy.service"
    grep -qF 'Network=host' "$materia/components/syncthing/syncthing.container"
    grep -qF 'Components = ["opdshelf", "beszel", "navidrome", "syncthing", "immich", "agent", "zot", "host-jobs", "build-cache"]' \
        "$materia/MANIFEST.toml"
}

@test "systemd-analyze accepts the generated units" {
    command -v systemd-analyze >/dev/null 2>&1 ||
        skip "systemd-analyze is not on PATH (CI installs systemd)"
    run verify_systemd_units \
        "$materia/components/syncthing/files-backup-ssd.service" \
        "$materia/components/syncthing/files-backup-hdd.service" \
        "$materia/components/syncthing/files-backup-r2.service" \
        "$materia/components/syncthing"/*.timer
    assert_success
}

@test "resticprofile renders the file profile" {
    command -v resticprofile >/dev/null 2>&1 && command -v restic >/dev/null 2>&1 ||
        skip "resticprofile or restic is not on PATH (CI installs them)"
    run resticprofile --config "$materia/components/syncthing/profiles.toml" profiles
    assert_success
    assert_output --partial "files-ssd"
    assert_output --partial "files-hdd"
    assert_output --partial "files-r2"

    run resticprofile --config "$materia/components/syncthing/profiles.toml" \
        --name files-ssd show
    assert_success
    assert_output --partial "/raw/files"
    assert_output --partial "/state/syncthing"
    assert_output --partial "unit:files"
}

@test "the host policy allows the Syncthing image" {
    run jq -r '.["docker.io/syncthing/syncthing"][0].type' \
        "$repo_root/units/platform/state/containers/policy.d/server.json"
    assert_success
    assert_output "insecureAcceptAnything"
}

@test "the generated images are table references" {
    for name in syncthing syncthing-hostcheck; do
        image=$(sed -n 's/^Image=//p' "$materia/components/syncthing/$name.container")
        run env PYTHONPATH="$repo_root/units/tooling/src" python3 -m homelab.tooling.cli quadlet-images app-image-matches "$image"
        assert_success
    done
}

@test "the static component files are retired" {
    for row in syncthing.container syncthing-hostcheck.container; do
        refute [ -e "$repo_root/hosts/server/units/quadlet/$row" ]
    done
    refute [ -e "$repo_root/hosts/server/units/systemd/syncthing-gui-proxy.service" ]
}
