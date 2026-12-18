#!/usr/bin/env bats
# bats file_tags=materia
# apps/zot/zot.pkl is the one source for the local Zot pull-through cache: its
# container and config. These run the Pkl tests, prove the committed Materia
# repository is its output, and hold the retired static copies out of the tree.
#
#   bats apps/zot/tests/zot-pkl.bats
load ../../../tests/helpers

# shellcheck disable=SC2154 # helpers.bash assigns repo_root when it is loaded
materia=$repo_root/apps/materia
component=$materia/components/zot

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

@test "the rendered repository has the Zot component" {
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

@test "the rendered config is the pull-through cache" {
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
    run grep -qF 'hosts/server/units/quadlet/zot.container' \
        "$repo_root/hosts/server/sysext/payload.tsv"
    assert_failure
    run grep -qF 'hosts/server/zot/config.json' \
        "$repo_root/hosts/server/sysext/payload.tsv"
    assert_failure
    run jq -r '.["ghcr.io/project-zot/zot"][0].type' \
        "$repo_root/infra/lib/containers/policy.d/server.json"
    assert_success
    assert_output "insecureAcceptAnything"
}
