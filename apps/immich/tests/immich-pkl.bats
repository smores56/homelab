#!/usr/bin/env bats
# bats file_tags=materia
# apps/immich/immich.pkl is the one source for the photo stack's four
# containers, shared network, storage and per-repository backup profiles. These run the
# Pkl tests, prove the committed Materia repository is its output, and hand the
# generated units to the tools the host would use.
#
# The component is the only source: the static payload rows and unit files are
# retired. The database dump script and units are component resources too, and
# agent-media keeps only the shared network trigger.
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
    grep -qF 'Components = ["opdshelf", "beszel", "navidrome", "syncthing", "immich", "agent", "zot", "host-jobs", "nativelink"]' \
        "$materia/MANIFEST.toml"
}

@test "systemd-analyze accepts the generated units" {
    command -v systemd-analyze >/dev/null 2>&1 ||
        skip "systemd-analyze is not on PATH (CI installs systemd)"
    run systemd-analyze verify --recursive-errors=no \
        "$materia/components/immich/photos-backup-ssd.service" \
        "$materia/components/immich/photos-backup-hdd.service" \
        "$materia/components/immich/photos-backup-r2.service" \
        "$materia/components/immich"/*.timer
    assert_success
}

@test "resticprofile renders the photos profile" {
    command -v resticprofile >/dev/null 2>&1 && command -v restic >/dev/null 2>&1 ||
        skip "resticprofile or restic is not on PATH (CI installs them)"
    run resticprofile --config "$materia/components/immich/profiles.toml" profiles
    assert_success
    assert_output --partial "photos-ssd"
    assert_output --partial "photos-hdd"
    assert_output --partial "photos-r2"

    run resticprofile --config "$materia/components/immich/profiles.toml" \
        --name photos-ssd show
    assert_success
    assert_output --partial "/raw/photos"
    assert_output --partial "/state/immich"
    assert_output --partial "unit:photos"
    assert_output --partial "keep-daily:    14"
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

@test "the static payload no longer ships the component" {
    for name in immich-server.container immich-postgres.container \
        immich-valkey.container immich-machine-learning.container immich.network; do
        run grep -qF "hosts/server/units/quadlet/$name" \
            "$repo_root/hosts/server/sysext/payload.tsv"
        assert_failure
    done
}

@test "the dump units are component resources and agent-media keeps the shared network" {
    assert [ -f "$materia/components/immich/immich-dump.sh" ]
    assert [ -f "$materia/components/immich/immich-dump.service" ]
    assert [ -f "$materia/components/immich/immich-dump.timer" ]
    grep -qF 'Scripts = ["immich-dump.sh"]' "$materia/components/immich/MANIFEST.toml"
    grep -qxF 'ExecStart=/var/lib/materia/scripts/immich-dump.sh' \
        "$materia/components/immich/immich-dump.service"
    grep -qF 'Network=immich.network' \
        "$materia/components/agent/agent-media.container"
    refute [ -e "$repo_root/hosts/server/units/systemd/immich-dump.service" ]
    refute [ -e "$repo_root/hosts/server/units/systemd/immich-dump.timer" ]
    refute [ -e "$repo_root/hosts/server/scripts/immich-dump.sh" ]
}
