#!/usr/bin/env bats
# bats file_tags=materia
# apps/immich/immich.pkl is the one source for the photo stack's four
# containers, shared network, storage and staged backup profiles. These run the
# Pkl tests, prove the committed Materia repository is its output, and hand the
# generated units to the tools the host would use.
#
# The static payload rows still ship until the retirement build; the parity
# tests below hold the generated units to those exact sources in the meantime.
# The database dump units stay static and are deliberately not component files.
#
#   bats apps/immich/tests/immich-pkl.bats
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

@test "the rendered repository has the Immich component" {
    assert [ -f "$materia/components/immich/MANIFEST.toml" ]
    assert [ -f "$materia/components/immich/immich-server.container" ]
    assert [ -f "$materia/components/immich/immich-postgres.container" ]
    assert [ -f "$materia/components/immich/immich-valkey.container" ]
    assert [ -f "$materia/components/immich/immich-machine-learning.container" ]
    assert [ -f "$materia/components/immich/immich.network" ]
    assert [ -f "$materia/components/immich/profiles.toml" ]
    grep -qF 'Image=ghcr.io/immich-app/immich-server:release' \
        "$materia/components/immich/immich-server.container"
    grep -qF 'Image=ghcr.io/immich-app/postgres:17-vectorchord1.5.0' \
        "$materia/components/immich/immich-postgres.container"
    grep -qF 'Image=docker.io/valkey/valkey:latest' \
        "$materia/components/immich/immich-valkey.container"
    grep -qF 'Image=ghcr.io/immich-app/immich-machine-learning:release' \
        "$materia/components/immich/immich-machine-learning.container"
    grep -qF 'PublishPort=127.0.0.1:2283:2283' \
        "$materia/components/immich/immich-server.container"
    grep -qF 'Components = ["opdshelf", "beszel", "navidrome", "syncthing", "immich"]' \
        "$materia/MANIFEST.toml"
}

@test "the generated units match the static source until the retirement build" {
    for name in immich-server.container immich-postgres.container \
        immich-valkey.container immich-machine-learning.container immich.network; do
        run diff -u "$repo_root/hosts/server/units/quadlet/$name" \
            "$materia/components/immich/$name"
        assert_success
    done
}

@test "systemd-analyze accepts the generated units" {
    command -v systemd-analyze >/dev/null 2>&1 ||
        skip "systemd-analyze is not on PATH (CI installs systemd)"
    run systemd-analyze verify --recursive-errors=no \
        "$materia/components/immich/immich-backup-ssd.service" \
        "$materia/components/immich/immich-backup-hdd.service" \
        "$materia/components/immich/immich-backup-r2.service" \
        "$materia/components/immich"/*.timer
    assert_success
}

@test "resticprofile renders the photos profile" {
    command -v resticprofile >/dev/null 2>&1 && command -v restic >/dev/null 2>&1 ||
        skip "resticprofile or restic is not on PATH (CI installs them)"
    run resticprofile --config "$materia/components/immich/profiles.toml" profiles
    assert_success
    assert_output --partial "immich-ssd"
    assert_output --partial "immich-hdd"
    assert_output --partial "immich-r2"

    run resticprofile --config "$materia/components/immich/profiles.toml" \
        --name immich-ssd show
    assert_success
    assert_output --partial "/srv/photos"
    assert_output --partial "/var/lib/state/immich"
}

@test "the host policy allows the Immich images" {
    for image in ghcr.io/immich-app/immich-server \
        ghcr.io/immich-app/immich-machine-learning \
        ghcr.io/immich-app/postgres docker.io/valkey/valkey; do
        run jq -r --arg image "$image" '.[$image][0].type' \
            "$repo_root/infra/lib/containers/policy.d/server.json"
        assert_success
        assert_output "insecureAcceptAnything"
    done
}

@test "the generated images are table references" {
    for name in immich-server immich-postgres immich-valkey immich-machine-learning; do
        image=$(sed -n 's/^Image=//p' "$materia/components/immich/$name.container")
        run bash -c 'source "$1"; app_image_matches "$2"' _ \
            "$repo_root/infra/scripts/quadlet-images.sh" "$image"
        assert_success
    done
}

# The config-only slice keeps the static rows for one release. The component
# shadows them by basename, and the parity tests above prove the generated
# units are the same bytes. The retirement build removes the rows and files;
# this test is deleted with them. The dump units stay static on purpose.
@test "the static payload still ships until the retirement build" {
    for name in immich-server.container immich-postgres.container \
        immich-valkey.container immich-machine-learning.container immich.network; do
        grep -qF "hosts/server/units/quadlet/$name" \
            "$repo_root/hosts/server/sysext/payload.tsv"
    done
    assert [ -f "$repo_root/hosts/server/units/systemd/immich-dump.service" ]
    assert [ -f "$repo_root/hosts/server/units/systemd/immich-dump.timer" ]
    grep -qF 'Network=immich.network' \
        "$repo_root/hosts/server/units/quadlet/agent-media.container"
}
