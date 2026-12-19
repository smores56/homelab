#!/usr/bin/env bats
# bats file_tags=materia
# apps/beszel/beszel.pkl is the one source for the hub's image, network, port,
# storage and backup metadata. These run the Pkl tests, prove the committed
# Materia repository is its output, and hand the generated units to the tools
# the host would use.
#
#   bats apps/beszel/tests/beszel-pkl.bats
#
# pkl, resticprofile and systemd-analyze are not host tools; a host without one
# reports a skip that names it, and CI installs all three.
load ../../../tests/helpers

load ../../../tests/helpers-systemd
# shellcheck disable=SC2154 # helpers.bash assigns repo_root when it is loaded
materia=$repo_root/apps/materia
# shellcheck disable=SC2154
module=$repo_root/apps/beszel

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

@test "the rendered repository has the Beszel component" {
    assert [ -f "$materia/components/beszel/MANIFEST.toml" ]
    assert [ -f "$materia/components/beszel/beszel.container" ]
    assert [ -f "$materia/components/beszel/beszel-agent.container" ]
    assert [ -f "$materia/components/beszel/beszel.network" ]
    assert [ -f "$materia/components/beszel/profiles.toml" ]
    grep -qF 'Image=docker.io/henrygd/beszel:latest' \
        "$materia/components/beszel/beszel.container"
    grep -qF 'Image=docker.io/henrygd/beszel-agent:alpine' \
        "$materia/components/beszel/beszel-agent.container"
    grep -qF 'PublishPort=127.0.0.1:8090:8090' \
        "$materia/components/beszel/beszel.container"
    grep -qF 'Environment=APP_URL=https://dashboard.stonecat-jazz.ts.net' \
        "$materia/components/beszel/beszel.container"
    grep -qF 'NetworkName=beszel' "$materia/components/beszel/beszel.network"
    grep -qF 'Components = ["opdshelf", "beszel", "navidrome", "syncthing", "immich", "agent", "zot", "host-jobs", "nativelink", "builder"]' "$materia/MANIFEST.toml"
}

@test "the rendered repository starts the agent" {
    grep -qF 'Service = "beszel-agent.service"' "$materia/components/beszel/MANIFEST.toml"
    grep -qF 'RestartedBy = ["beszel-agent.container"]' "$materia/components/beszel/MANIFEST.toml"
    grep -qF '[Install]' "$materia/components/beszel/beszel-agent.container"
}

@test "systemd-analyze accepts the generated units" {
    command -v systemd-analyze >/dev/null 2>&1 ||
        skip "systemd-analyze is not on PATH (CI installs systemd)"
    run verify_systemd_units \
        "$materia/components/beszel"/*.service \
        "$materia/components/beszel"/*.timer
    assert_success
}

@test "resticprofile renders the hub profiles and not the agent cache" {
    command -v resticprofile >/dev/null 2>&1 && command -v restic >/dev/null 2>&1 ||
        skip "resticprofile or restic is not on PATH (CI installs them)"
    run resticprofile --config "$materia/components/beszel/profiles.toml" profiles
    assert_success
    assert_output --partial "beszel-ssd"
    assert_output --partial "beszel-hdd"
    assert_output --partial "beszel-r2"

    run resticprofile --config "$materia/components/beszel/profiles.toml" \
        --name beszel-ssd show
    assert_success
    assert_output --partial "repository:"
    assert_output --partial "/state/beszel"
    assert_output --partial "unit:beszel"
    refute_output --partial "/var/lib/cache/beszel"
}

@test "the host policy allows the Beszel images" {
    for image in docker.io/henrygd/beszel docker.io/henrygd/beszel-agent; do
        run jq -r --arg image "$image" '.[$image][0].type' \
            "$repo_root/infra/lib/containers/policy.d/server.json"
        assert_success
        assert_output "insecureAcceptAnything"
    done
}

@test "the generated hub image is a table reference" {
    image=$(sed -n 's/^Image=//p' "$materia/components/beszel/beszel.container")
    assert_equal "$image" "docker.io/henrygd/beszel:latest"
    run bash -c 'source "$1"; app_image_matches "$2"' _ \
        "$repo_root/infra/scripts/quadlet-images.sh" "$image"
    assert_success
}

@test "the generated agent image is a table reference" {
    image=$(sed -n 's/^Image=//p' "$materia/components/beszel/beszel-agent.container")
    assert_equal "$image" "docker.io/henrygd/beszel-agent:alpine"
    run bash -c 'source "$1"; app_image_matches "$2"' _ \
        "$repo_root/infra/scripts/quadlet-images.sh" "$image"
    assert_success
}

@test "the agent configures NativeLink service and cache health" {
    agent=$materia/components/beszel/beszel-agent.container
    grep -qF 'Environment=SERVICE_PATTERNS=*.service' "$agent"
    grep -qF 'Volume=/run/dbus/system_bus_socket:/run/dbus/system_bus_socket:ro' "$agent"
    grep -qF 'Volume=/var/lib/restic/ssd/nativelink:/extra-filesystems/nativelink:ro,z' "$agent"
}

@test "the agent secrets are component-scoped Materia vault secrets" {
    grep -qF 'Secrets = ["beszel-agent-key", "beszel-agent-token"]' \
        "$materia/components/beszel/MANIFEST.toml"
    for name in beszel-agent-key beszel-agent-token; do
        grep -qF "Secret=materia-$name,type=mount" \
            "$materia/components/beszel/beszel-agent.container"
        run grep -qE "^$name\.yaml[[:space:]]" \
            "$repo_root/hosts/server/rootfs/usr/share/homelab/secrets.manifest"
        assert_failure
    done
}
