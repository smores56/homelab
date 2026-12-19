#!/usr/bin/env bats
# bats file_tags=materia
# apps/materia/components/zot is the hand-maintained native Materia source for
# the local Zot pull-through cache: its container and config. These assert the
# committed component and hold the retired static copies out of the tree.
#
#   bats apps/materia/tests/zot-materia.bats
load ../../../tests/helpers

# shellcheck disable=SC2154 # helpers.bash assigns repo_root when it is loaded
materia=$repo_root/apps/materia
component=$materia/components/zot

@test "the Zot component has its resources" {
    assert [ -f "$component/MANIFEST.toml" ]
    assert [ -f "$component/zot.container" ]
    assert [ -f "$component/config.json" ]
    grep -qF 'Image=ghcr.io/project-zot/zot:latest' "$component/zot.container"
    grep -qF 'PublishPort=127.0.0.1:5000:5000' "$component/zot.container"
    grep -qF 'Volume=/var/lib/materia/components/zot/config.json:/etc/zot/config.json:ro' \
        "$component/zot.container"
    grep -qF 'Components = ["opdshelf", "beszel", "navidrome", "syncthing", "immich", "agent", "zot", "host-jobs", "nativelink", "builder"]' \
        "$materia/MANIFEST.toml"
}

@test "the Zot config is the pull-through cache" {
    run jq -e '.storage.rootDirectory == "/var/lib/zot"' "$component/config.json"
    assert_success
    run jq -e '[.extensions.sync.registries[].content[].prefix] | index("/valkey/valkey") != null' \
        "$component/config.json"
    assert_success
    run jq -e '[.extensions.sync.registries[].content[].prefix] | index("/immich-app/immich-server") != null' \
        "$component/config.json"
    assert_success
    run jq -e '[.extensions.sync.registries[].content[].prefix] | index("/ggml-org/llama.cpp") != null' \
        "$component/config.json"
    assert_success
    run jq -e '[.extensions.sync.registries[].content[].prefix] | index("/tracemachina/nativelink") != null' \
        "$component/config.json"
    assert_success
    run jq -e '[.extensions.sync.registries[].content[].prefix] | index("/smallstep/step-ca") != null' \
        "$component/config.json"
    assert_success
}

@test "the manifest restarts Zot on its container and config" {
    grep -qF 'Service = "zot.service"' "$component/MANIFEST.toml"
    grep -qF 'RestartedBy = ["zot.container", "config.json"]' "$component/MANIFEST.toml"
}

@test "the static Zot copies are retired and the image is allowed" {
    refute [ -e "$repo_root/hosts/server/units/quadlet/zot.container" ]
    refute [ -e "$repo_root/hosts/server/zot/config.json" ]
    run jq -r '.["ghcr.io/project-zot/zot"][0].type' \
        "$repo_root/infra/lib/containers/policy.d/server.json"
    assert_success
    assert_output "insecureAcceptAnything"
}
