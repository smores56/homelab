#!/usr/bin/env bats
# bats file_tags=materia
# apps/nativelink/nativelink.pkl is the one source for NativeLink's CAS and
# scheduler: the upstream image, private network, bounded cache stores,
# verified CAS content and disposable scheduler. These run the Pkl tests, prove
# the committed Materia repository is its output, and hand every generated
# config to the real NativeLink parser.
#
#   bats apps/nativelink/tests/nativelink-pkl.bats
#
# pkl and nativelink are not host tools; a host without one reports a skip that
# names it, and CI installs both pinned binaries.
load ../../../tests/helpers

# shellcheck disable=SC2154 # helpers.bash assigns repo_root when it is loaded
materia=$repo_root/apps/materia
component=$materia/components/nativelink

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

@test "the rendered repository has the NativeLink component" {
    for file in MANIFEST.toml cas.json5 scheduler.json5 \
        nativelink-cas.container nativelink-scheduler.container nativelink.network; do
        assert [ -f "$component/$file" ]
    done
    grep -qF 'Components = ["opdshelf", "beszel", "navidrome", "syncthing", "immich", "agent", "zot", "host-jobs", "nativelink", "builder"]' \
        "$materia/MANIFEST.toml"
    refute [ -e "$component/profiles.toml" ]
    run grep -qE 'backup|profiles' "$component/MANIFEST.toml"
    assert_failure
    run find "$component" -maxdepth 1 \( -name '*backup*' -o -name '*worker*' \)
    assert_output ""
}

@test "nativelink --check accepts every CAS and scheduler config" {
    command -v nativelink >/dev/null 2>&1 ||
        skip "nativelink is not on PATH (CI installs the pinned release binary)"
    local config count=0
    for config in "$component"/*.json5; do
        [[ -f $config ]] || continue
        count=$((count + 1))
        run nativelink --check "$config"
        assert_success
    done
    assert_equal "$count" 2
}

@test "CAS stays within 50 GiB and verifies content while the Action Cache stays within 5 GiB" {
    run jq -e '.stores | length == 2' "$component/cas.json5"
    assert_success
    run jq -e '.stores[] | select(.name == "CAS_MAIN_STORE") |
        (.verify.verify_size == true) and (.verify.verify_hash == true) and
        (.verify.backend.filesystem.eviction_policy.max_bytes == 53687091200) and
        (.verify.backend.filesystem.content_path == "/var/lib/nativelink/cas/content") and
        (.verify.backend.filesystem.temp_path == "/var/lib/nativelink/cas/tmp")' \
        "$component/cas.json5"
    assert_success
    run jq -e '.stores[] | select(.name == "AC_MAIN_STORE") |
        (.filesystem.eviction_policy.max_bytes == 5368709120) and
        (.filesystem.content_path == "/var/lib/nativelink/ac/content") and
        (.filesystem.temp_path == "/var/lib/nativelink/ac/tmp")' \
        "$component/cas.json5"
    assert_success
}

@test "the cache directory is the Samsung sibling and worker scratch stays within 50 GiB" {
    grep -qF 'workerScratchPath = "/var/lib/restic/ssd/nativelink/worker"' \
        "$repo_root/apps/nativelink/nativelink.pkl"
    grep -qF 'workerScratchMaxBytes = 50 * 1024 * 1024 * 1024' \
        "$repo_root/apps/nativelink/nativelink.pkl"
    grep -qxF 'Volume=/var/lib/restic/ssd/nativelink:/var/lib/nativelink:z' \
        "$component/nativelink-cas.container"
    for dir in \
        /var/lib/restic/ssd/nativelink \
        /var/lib/restic/ssd/nativelink/cas \
        /var/lib/restic/ssd/nativelink/ac \
        /var/lib/restic/ssd/nativelink/worker; do
        run grep -qxF "d $dir 0750 root root -" \
            "$repo_root/hosts/server/rootfs/etc/tmpfiles.d/homelab.conf"
        assert_success
    done
    run bash -c '! grep -h "^Volume=" "$1"/nativelink-cas.container "$1"/nativelink-scheduler.container |
        grep -qF "/var/lib/restic/ssd/restic"' _ "$component"
    assert_success
    run bash -c 'source hosts/server/scripts/storage-layout.sh; path_backed_up /var/lib/restic/ssd/nativelink'
    assert_failure
}

@test "no backup profile names the NativeLink cache data" {
    run grep -RF '/var/lib/restic/ssd/nativelink' "$materia"/components/*/profiles.toml
    assert_failure
    run grep -RF 'nativelink' "$materia"/components/*/profiles.toml
    assert_failure
}

@test "the scheduler keeps its state in memory and mounts no writable volume" {
    run jq -e 'has("workers") | not' "$component/scheduler.json5"
    assert_success
    run jq -e '(.schedulers | length) == 1 and
        (.schedulers[0].simple != null) and
        (.schedulers[0].simple.supported_platform_properties.cpu_count == "minimum") and
        (.schedulers[0].simple.supported_platform_properties.memory_kb == "minimum") and
        (.schedulers[0].simple.supported_platform_properties.disk_kb == "minimum")' \
        "$component/scheduler.json5"
    assert_success
    run grep -qE 'redis|persistence|"execution"|remote_execution' \
        "$component/scheduler.json5"
    assert_failure
    assert_equal "$(grep -c '^Volume=' "$component/nativelink-scheduler.container")" 3
    grep -qxF 'Volume=/var/lib/materia/components/nativelink/scheduler.json5:/etc/nativelink/scheduler.json5:ro' \
        "$component/nativelink-scheduler.container"
    grep -qxF 'Volume=/var/lib/step-ca/pr:/var/lib/step-ca/pr:ro,z' \
        "$component/nativelink-scheduler.container"
    grep -qxF 'Volume=/var/lib/step-ca/main:/var/lib/step-ca/main:ro,z' \
        "$component/nativelink-scheduler.container"
    run grep -qF '/var/lib/restic' "$component/nativelink-scheduler.container"
    assert_failure
    grep -qxF 'After=network-online.target nativelink-cas.service' \
        "$component/nativelink-scheduler.container"
}

@test "the PR/main mTLS listeners are loopback-only and the worker, admin and health APIs stay private" {
    local file
    for file in nativelink-cas.container nativelink-scheduler.container; do
        run grep -qE '^PublishPort=0\.0\.0\.0|^PublishPort=127\.0\.0\.1:(50051|50052|50061):' \
            "$component/$file"
        assert_failure
        grep -qxF 'Network=nativelink.network' "$component/$file"
    done
    grep -qxF 'PublishPort=127.0.0.1:50053:50053' "$component/nativelink-cas.container"
    grep -qxF 'PublishPort=127.0.0.1:50054:50054' "$component/nativelink-cas.container"
    assert_equal "$(grep -c '^PublishPort=' "$component/nativelink-cas.container")" 2
    grep -qxF 'PublishPort=127.0.0.1:50055:50055' "$component/nativelink-scheduler.container"
    grep -qxF 'PublishPort=127.0.0.1:50056:50056' "$component/nativelink-scheduler.container"
    assert_equal "$(grep -c '^PublishPort=' "$component/nativelink-scheduler.container")" 2
    grep -qxF 'NetworkName=nativelink' "$component/nativelink.network"
    grep -qxF 'NetworkDeleteOnStop=true' "$component/nativelink.network"
    run jq -e '[.servers[].listener.http.socket_address] ==
        ["0.0.0.0:50051", "0.0.0.0:50053", "0.0.0.0:50054", "0.0.0.0:50061"]' \
        "$component/cas.json5"
    assert_success
    run jq -e '[.servers[].listener.http.socket_address] ==
        ["0.0.0.0:50055", "0.0.0.0:50056", "0.0.0.0:50061"]' \
        "$component/scheduler.json5"
    assert_success
    run jq -e '.servers[] | select(.name == "scheduler-private") |
        .services | has("worker_api") and has("admin") and has("health")' \
        "$component/scheduler.json5"
    assert_success
    run jq -e '[.servers[] | select(.name == "cas-private" or .name == "cas-pr" or .name == "cas-main") |
        (.services | keys)] | all(. == ["health"] or
        (index("cas") != null and index("ac") != null and index("bytestream") != null and index("capabilities") != null))' \
        "$component/cas.json5"
    assert_success
    run jq -e '[.servers[] | select(.name == "scheduler-pr" or .name == "scheduler-main") |
        (.services | has("worker_api") or has("admin") or has("health"))] | any' \
        "$component/scheduler.json5"
    assert_failure
    run jq -e '.servers[] | select(.name == "cas-client") |
        .services.capabilities[0] | has("remote_execution") | not' \
        "$component/cas.json5"
    assert_success
}

@test "the PR and main listeners trust separate roots and one-hour OIDC instances" {
    local tier other
    while IFS=' ' read -r tier other; do
        run jq -e --arg tier "$tier" --arg other "$other" '
            .servers[] | select(.name == "cas-\($tier)") |
            (.listener.http.tls.cert_file == "/var/lib/step-ca/\($tier)/tls/serving.crt") and
            (.listener.http.tls.key_file == "/var/lib/step-ca/\($tier)/tls/serving.key") and
            (.listener.http.tls.client_ca_file == "/var/lib/step-ca/\($tier)/certs/root_ca.crt") and
            (.listener.http.tls.client_crl_file == "/var/lib/step-ca/\($tier)/tls/crl.pem") and
            (.listener.http.tls.client_ca_file | contains($other) | not) and
            (.services.ac[0].instance_name == $tier) and
            (.services.capabilities[0].instance_name == $tier)' \
            "$component/cas.json5"
        assert_success
        run jq -e --arg tier "$tier" --arg other "$other" '
            .servers[] | select(.name == "scheduler-\($tier)") |
            (.listener.http.tls.cert_file == "/var/lib/step-ca/\($tier)/tls/serving.crt") and
            (.listener.http.tls.client_ca_file == "/var/lib/step-ca/\($tier)/certs/root_ca.crt") and
            (.listener.http.tls.client_ca_file | contains($other) | not) and
            (.services.ac[0].instance_name == $tier) and
            (.services.capabilities[0].instance_name == $tier)' \
            "$component/scheduler.json5"
        assert_success
        grep -qxF "Volume=/var/lib/step-ca/$tier:/var/lib/step-ca/$tier:ro,z" \
            "$component/nativelink-cas.container"
        grep -qxF "Volume=/var/lib/step-ca/$tier:/var/lib/step-ca/$tier:ro,z" \
            "$component/nativelink-scheduler.container"
    done <<'EOS'
pr main
main pr
EOS
    run jq -e '.servers[] | select(.name == "cas-pr") |
        .services.ac[0].read_only == true' "$component/cas.json5"
    assert_success
    run jq -e '.servers[] | select(.name == "scheduler-pr") |
        .services.ac[0].read_only == true' "$component/scheduler.json5"
    assert_success
    run jq -e '.servers[] | select(.name == "scheduler-client")' \
        "$component/scheduler.json5"
    assert_failure
}

@test "the images are table references, policy admits the repository and the tag matches the CI pin" {
    run jq -r '.["ghcr.io/tracemachina/nativelink"][0].type' \
        "$repo_root/infra/lib/containers/policy.d/server.json"
    assert_success
    assert_output "insecureAcceptAnything"
    local name image pin
    for name in nativelink-cas nativelink-scheduler; do
        image=$(sed -n 's/^Image=//p' "$component/$name.container")
        assert_equal "$image" "ghcr.io/tracemachina/nativelink:v1.10.2"
        run bash -c 'source "$1"; app_image_matches "$2"' _ \
            "$repo_root/infra/scripts/quadlet-images.sh" "$image"
        assert_success
    done
    pin=$(sed -n 's/^NATIVELINK_VERSION=//p' "$repo_root/infra/lib/pins.env")
    assert_equal "v$pin" "v1.10.2"
    grep -qF 'nativelink-${NATIVELINK_VERSION}' \
        "$repo_root/infra/scripts/install-ci-tools.sh"
}

@test "the Beszel agent monitors NativeLink services and the cache filesystem" {
    local agent=$materia/components/beszel/beszel-agent.container
    grep -qxF 'Environment=SERVICE_PATTERNS=*.service' "$agent"
    grep -qxF 'Volume=/run/dbus/system_bus_socket:/run/dbus/system_bus_socket:ro' "$agent"
    grep -qxF 'Volume=/var/lib/restic/ssd/nativelink:/extra-filesystems/nativelink:ro,z' "$agent"
    grep -qxF 'Service = "nativelink-cas.service"' "$component/MANIFEST.toml"
    grep -qxF 'Service = "nativelink-scheduler.service"' "$component/MANIFEST.toml"
}
