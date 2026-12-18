#!/usr/bin/env bats
# bats file_tags=materia
# apps/syncthing/syncthing.pkl is the one source for the file service's image,
# storage and host-check metadata. These run the Pkl tests, prove the committed
# Materia repository is its output, and hand the generated units to the tools
# the host would use.
#
# The component is the only source: the static payload rows and unit files are
# retired, and the tests below refuse to let them return.
#
#   bats apps/syncthing/tests/syncthing-pkl.bats
#
# pkl, resticprofile and systemd-analyze are not host tools; a host without one
# reports a skip that names it, and CI installs all three.
load ../../../tests/helpers

# shellcheck disable=SC2154 # helpers.bash assigns repo_root when it is loaded
materia=$repo_root/apps/materia

@test "the Pkl model passes its facts and pinned examples" {
    command -v pkl >/dev/null 2>&1 ||
        skip "pkl is not on PATH (mise installs it; CI installs the pinned binary)"
    run bash -c 'cd "$1" && pkl test' _ "$repo_root/apps"
    assert_success
    assert_output --partial "100.0% tests pass"
}

@test "the committed Materia repository is the rendered tree" {
    command -v pkl >/dev/null 2>&1 ||
        skip "pkl is not on PATH (mise installs it; CI installs the pinned binary)"
    run "$repo_root/apps/render.sh" --check
    assert_success
    assert_output --partial "matches apps/materia.pkl"
}

@test "the rendered repository has the Syncthing component" {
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
    grep -qF 'Components = ["opdshelf", "beszel", "navidrome", "syncthing", "immich", "agent", "zot", "host-jobs", "nativelink"]' \
        "$materia/MANIFEST.toml"
}

@test "systemd-analyze accepts the generated units" {
    command -v systemd-analyze >/dev/null 2>&1 ||
        skip "systemd-analyze is not on PATH (CI installs systemd)"
    run systemd-analyze verify --recursive-errors=no \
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
        "$repo_root/infra/lib/containers/policy.d/server.json"
    assert_success
    assert_output "insecureAcceptAnything"
}

@test "the generated images are table references" {
    for name in syncthing syncthing-hostcheck; do
        image=$(sed -n 's/^Image=//p' "$materia/components/syncthing/$name.container")
        run bash -c 'source "$1"; app_image_matches "$2"' _ \
            "$repo_root/infra/scripts/quadlet-images.sh" "$image"
        assert_success
    done
}

@test "the static payload no longer ships the component" {
    for row in syncthing.container syncthing-hostcheck.container; do
        run grep -qF "hosts/server/units/quadlet/$row" \
            "$repo_root/hosts/server/sysext/payload.tsv"
        assert_failure
    done
    run grep -qF 'hosts/server/units/systemd/syncthing-gui-proxy.service' \
        "$repo_root/hosts/server/sysext/payload.tsv"
    assert_failure
}
