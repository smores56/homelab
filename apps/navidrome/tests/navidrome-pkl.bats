#!/usr/bin/env bats
# bats file_tags=materia
# apps/navidrome/navidrome.pkl is the one source for the music server's image,
# network, port, storage and backup metadata. These run the Pkl tests, prove the
# committed Materia repository is its output, and hand the generated units to
# the tools the host would use.
#
#   bats apps/navidrome/tests/navidrome-pkl.bats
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

@test "the rendered repository has the Navidrome component" {
    assert [ -f "$materia/components/navidrome/MANIFEST.toml" ]
    assert [ -f "$materia/components/navidrome/navidrome.container" ]
    assert [ -f "$materia/components/navidrome/navidrome.network" ]
    assert [ -f "$materia/components/navidrome/profiles.toml" ]
    grep -qF 'Image=docker.io/navidrome/navidrome:latest' \
        "$materia/components/navidrome/navidrome.container"
    grep -qF 'PublishPort=127.0.0.1:4533:4533' \
        "$materia/components/navidrome/navidrome.container"
    grep -qF 'NetworkName=navidrome' "$materia/components/navidrome/navidrome.network"
    grep -qF 'Components = ["opdshelf", "beszel", "navidrome", "syncthing", "immich", "agent", "zot", "host-jobs", "nativelink"]' "$materia/MANIFEST.toml"
}

@test "systemd-analyze accepts the generated units" {
    command -v systemd-analyze >/dev/null 2>&1 ||
        skip "systemd-analyze is not on PATH (CI installs systemd)"
    run systemd-analyze verify --recursive-errors=no \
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
        "$repo_root/infra/lib/containers/policy.d/server.json"
    assert_success
    assert_output "insecureAcceptAnything"
}

@test "the generated image is a table reference" {
    image=$(sed -n 's/^Image=//p' "$materia/components/navidrome/navidrome.container")
    assert_equal "$image" "docker.io/navidrome/navidrome:latest"
    run bash -c 'source "$1"; app_image_matches "$2"' _ \
        "$repo_root/infra/scripts/quadlet-images.sh" "$image"
    assert_success
}

# The component owns the unit and the network now. A leftover static copy in the
# payload would be re-exposed by removing the component, because the /etc copy
# only shadows /usr by basename.
@test "the extension no longer ships a second Navidrome source" {
    refute [ -e "$repo_root/hosts/server/units/quadlet/navidrome.container" ]
    refute [ -e "$repo_root/hosts/server/units/quadlet/navidrome.network" ]
    run grep -qF 'hosts/server/units/quadlet/navidrome.container' \
        "$repo_root/hosts/server/sysext/payload.tsv"
    assert_failure
    run grep -qF 'hosts/server/units/quadlet/navidrome.network' \
        "$repo_root/hosts/server/sysext/payload.tsv"
    assert_failure
}
