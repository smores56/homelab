#!/usr/bin/env bats
# bats file_tags=materia
# apps/syncthing/syncthing.pkl is the one source for the file service's image,
# storage and host-check metadata. These run the Pkl tests, prove the committed
# Materia repository is its output, and hand the generated units to the tools
# the host would use.
#
# The static payload rows still ship until the retirement build; the parity
# tests below hold the generated units to those exact sources in the meantime.
# Remove them with the static rows, not before.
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
    grep -qF 'Components = ["opdshelf", "beszel", "navidrome", "syncthing", "immich"]' \
        "$materia/MANIFEST.toml"
}

@test "the generated units match the static source until the retirement build" {
    run diff -u "$repo_root/hosts/server/units/quadlet/syncthing.container" \
        "$materia/components/syncthing/syncthing.container"
    assert_success
    run diff -u "$repo_root/hosts/server/units/quadlet/syncthing-hostcheck.container" \
        "$materia/components/syncthing/syncthing-hostcheck.container"
    assert_success
    run diff -u "$repo_root/hosts/server/units/systemd/syncthing-gui-proxy.service" \
        "$materia/components/syncthing/syncthing-gui-proxy.service"
    assert_success
}

@test "systemd-analyze accepts the generated units" {
    command -v systemd-analyze >/dev/null 2>&1 ||
        skip "systemd-analyze is not on PATH (CI installs systemd)"
    run systemd-analyze verify --recursive-errors=no \
        "$materia/components/syncthing/syncthing-backup-ssd.service" \
        "$materia/components/syncthing/syncthing-backup-hdd.service" \
        "$materia/components/syncthing/syncthing-backup-r2.service" \
        "$materia/components/syncthing"/*.timer
    assert_success
}

@test "resticprofile renders the file profile" {
    command -v resticprofile >/dev/null 2>&1 && command -v restic >/dev/null 2>&1 ||
        skip "resticprofile or restic is not on PATH (CI installs them)"
    run resticprofile --config "$materia/components/syncthing/profiles.toml" profiles
    assert_success
    assert_output --partial "syncthing-ssd"
    assert_output --partial "syncthing-hdd"
    assert_output --partial "syncthing-r2"

    run resticprofile --config "$materia/components/syncthing/profiles.toml" \
        --name syncthing-ssd show
    assert_success
    assert_output --partial "/srv/files"
    assert_output --partial "/var/lib/state/syncthing"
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

# The config-only slice keeps the static rows for one release. The component
# shadows them by basename, and the parity tests above prove the generated
# units are the same bytes. The retirement build removes both rows and files;
# this test is deleted with them.
@test "the static payload still ships until the retirement build" {
    grep -qF 'hosts/server/units/quadlet/syncthing.container' \
        "$repo_root/hosts/server/sysext/payload.tsv"
    grep -qF 'hosts/server/units/quadlet/syncthing-hostcheck.container' \
        "$repo_root/hosts/server/sysext/payload.tsv"
    grep -qF 'Requires=syncthing-hostcheck.service' \
        "$repo_root/hosts/server/units/systemd/syncthing-gui-proxy.service"
}
