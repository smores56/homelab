#!/usr/bin/env bats
# bats file_tags=materia
# apps/materia/components/navidrome is the hand-maintained native Materia
# source for the music server's image, network, port, storage and backup
# metadata. These assert the committed component and hand its units to the
# tools the host would use.
#
#   bats apps/materia/tests/navidrome-materia.bats
#
# resticprofile and systemd-analyze are not host tools; a host without one
# reports a skip that names it, and CI installs both.
load ../../../tests/helpers

load ../../../tests/helpers-systemd
# shellcheck disable=SC2154 # helpers.bash assigns repo_root when it is loaded
materia=$repo_root/apps/materia

@test "the Navidrome component has its resources" {
    assert [ -f "$materia/components/navidrome/MANIFEST.toml" ]
    assert [ -f "$materia/components/navidrome/navidrome.container" ]
    assert [ -f "$materia/components/navidrome/navidrome.network" ]
    assert [ -f "$materia/components/navidrome/profiles.toml" ]
    grep -qF 'Image=docker.io/navidrome/navidrome:latest' \
        "$materia/components/navidrome/navidrome.container"
    grep -qF 'PublishPort=127.0.0.1:4533:4533' \
        "$materia/components/navidrome/navidrome.container"
    grep -qF 'NetworkName=navidrome' "$materia/components/navidrome/navidrome.network"
    grep -qF 'Components = ["opdshelf", "beszel", "navidrome", "syncthing", "immich", "agent", "zot", "host-jobs", "build-cache"]' "$materia/MANIFEST.toml"
}

@test "systemd-analyze accepts the generated units" {
    command -v systemd-analyze >/dev/null 2>&1 ||
        skip "systemd-analyze is not on PATH (CI installs systemd)"
    run verify_systemd_units \
        "$materia/components/navidrome"/*.service \
        "$materia/components/navidrome"/*.timer
    assert_success
}

@test "resticprofile renders the music profile" {
    command -v resticprofile >/dev/null 2>&1 && command -v restic >/dev/null 2>&1 ||
        skip "resticprofile or restic is not on PATH (CI installs them)"
    run resticprofile --config "$materia/components/navidrome/profiles.toml" profiles
    assert_success
    assert_output --partial "music-ssd"
    assert_output --partial "music-hdd"
    assert_output --partial "music-r2"

    run resticprofile --config "$materia/components/navidrome/profiles.toml" \
        --name music-ssd show
    assert_success
    assert_output --partial "/raw/music"
    assert_output --partial "/state/navidrome"
    assert_output --partial "unit:music"
}

@test "the host policy allows the Navidrome image" {
    run jq -r '.["docker.io/navidrome/navidrome"][0].type' \
        "$repo_root/units/platform/state/containers/policy.d/server.json"
    assert_success
    assert_output "insecureAcceptAnything"
}

@test "the generated image is a table reference" {
    image=$(sed -n 's/^Image=//p' "$materia/components/navidrome/navidrome.container")
    assert_equal "$image" "docker.io/navidrome/navidrome:latest"
    run env PYTHONPATH="$repo_root/units/tooling/src" python3 -m homelab.tooling.cli quadlet-images app-image-matches "$image"
    assert_success
}

# The component owns the unit and the network now. A leftover static copy beside
# it would be re-exposed by removing the component, because the /etc copy only
# shadows /usr by basename.
@test "the component is the only Navidrome source" {
    refute [ -e "$repo_root/hosts/server/units/quadlet/navidrome.container" ]
    refute [ -e "$repo_root/hosts/server/units/quadlet/navidrome.network" ]
    assert [ -f "$materia/components/navidrome/navidrome.container" ]
    assert [ -f "$materia/components/navidrome/navidrome.network" ]
}
