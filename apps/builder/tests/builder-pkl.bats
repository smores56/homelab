#!/usr/bin/env bats
# bats file_tags=materia
# apps/builder/builder.pkl is the one source for the public builder's two
# stateless step-ca instances: their OIDC provisioners, one-hour client
# certificate lifetimes, claim-enforcing templates, separate PR/main roots and
# loopback-only APIs. These run the Pkl tests, prove the committed Materia
# repository is its output, check every generated config and template, hand the
# NativeLink listener configs to NativeLink's parser, and hold the operator
# runbook and static-certificate fallback in the docs.
#
#   bats apps/builder/tests/builder-pkl.bats
#
# pkl and nativelink are not host tools; a host without one reports a skip that
# names it, and CI installs both pinned binaries.
load ../../../tests/helpers

# shellcheck disable=SC2154 # helpers.bash assigns repo_root when it is loaded
materia=$repo_root/apps/materia
component=$materia/components/builder
nativelink_component=$materia/components/nativelink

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

@test "the rendered repository has the builder component assigned to smortress" {
    for file in MANIFEST.toml nativelink-pr-ca.json nativelink-main-ca.json \
        nativelink-pr.tpl nativelink-main.tpl step-ca-pr.container \
        step-ca-main.container builder.network; do
        assert [ -f "$component/$file" ]
    done
    grep -qF 'Components = ["opdshelf", "beszel", "navidrome", "syncthing", "immich", "agent", "zot", "host-jobs", "nativelink", "builder"]' \
        "$materia/MANIFEST.toml"
    grep -qxF 'Service = "step-ca-pr.service"' "$component/MANIFEST.toml"
    grep -qxF 'Service = "step-ca-main.service"' "$component/MANIFEST.toml"
    grep -qxF 'Service = "builder-network.service"' "$component/MANIFEST.toml"
    refute [ -e "$component/profiles.toml" ]
    run grep -qE 'Secrets =|backup|profiles' "$component/MANIFEST.toml"
    assert_failure
}

@test "both CAs are stateless with one-hour certificates and GitHub OIDC discovery" {
    local tier audience port template
    while IFS=' ' read -r tier audience port template; do
        local config=$component/nativelink-$tier-ca.json
        run jq -e --arg audience "$audience" --arg port "0.0.0.0:$port" \
            --arg template "/etc/step-ca/nativelink-$tier.tpl" '
            (has("db") | not) and
            .address == $port and
            .dnsNames == ["builder.sammohr.dev"] and
            (.authority.provisioners | length) == 1 and
            .authority.provisioners[0].type == "OIDC" and
            .authority.provisioners[0].name == $audience and
            .authority.provisioners[0].clientID == $audience and
            .authority.provisioners[0].clientSecret == "" and
            .authority.provisioners[0].configurationEndpoint ==
                "https://token.actions.githubusercontent.com/.well-known/openid-configuration" and
            .authority.provisioners[0].claims.minTLSCertDuration == "1h" and
            .authority.provisioners[0].claims.defaultTLSCertDuration == "1h" and
            .authority.provisioners[0].claims.maxTLSCertDuration == "1h" and
            .authority.provisioners[0].claims.disableRenewal == true and
            .authority.provisioners[0].options.x509.templateFile == $template' \
            "$config"
        assert_success
    done <<'EOS'
pr nativelink-pr 9001 /etc/step-ca/nativelink-pr.tpl
main nativelink-main 9002 /etc/step-ca/nativelink-main.tpl
EOS
}

@test "the PR and main templates enforce repository_id, event_name and ref" {
    pr=$component/nativelink-pr.tpl
    main=$component/nativelink-main.tpl
    for template in "$pr" "$main"; do
        grep -qF '.Token.repository_id' "$template"
        grep -qF '"1453945519"' "$template"
        grep -qF '.Token.event_name' "$template"
        grep -qF '.Token.ref' "$template"
        grep -qF 'fail ' "$template"
        grep -qF '"keyUsage": ["digitalSignature"]' "$template"
        grep -qF '"extKeyUsage": ["clientAuth"]' "$template"
        grep -qF 'toJson .Subject' "$template"
        grep -qF 'toJson .SANs' "$template"
    done
    grep -qF '"pull_request"' "$pr"
    grep -qF 'regexMatch "^refs/pull/[0-9]+/merge$"' "$pr"
    grep -qF '"push"' "$main"
    grep -qF '"refs/heads/main"' "$main"
    run grep -qF 'refs/heads/main' "$pr"
    assert_failure
    run grep -qF 'pull_request' "$main"
    assert_failure
}

@test "the two CAs have separate roots, loopback APIs and read-only component mounts" {
    local tier other port
    while IFS=' ' read -r tier other port; do
        local config=$component/nativelink-$tier-ca.json
        local container=$component/step-ca-$tier.container
        run jq -e --arg tier "$tier" --arg other "$other" '
            .root == "/var/lib/step-ca/\($tier)/certs/root_ca.crt" and
            .crt == "/var/lib/step-ca/\($tier)/certs/intermediate_ca.crt" and
            .key == "/var/lib/step-ca/\($tier)/secrets/intermediate_ca_key" and
            (.root | contains($other) | not) and
            (.crt | contains($other) | not) and
            (.key | contains($other) | not)' "$config"
        assert_success
        grep -qxF "Image=docker.io/smallstep/step-ca:0.31.0" "$container"
        grep -qxF 'AutoUpdate=registry' "$container"
        grep -qxF 'Entrypoint=/usr/local/bin/step-ca' "$container"
        grep -qxF "Exec=--password-file /var/lib/step-ca/$tier/secrets/password /etc/step-ca/ca.json" "$container"
        grep -qxF "PublishPort=127.0.0.1:$port:$port" "$container"
        grep -qxF "Volume=/var/lib/step-ca/$tier:/var/lib/step-ca/$tier:ro,z" "$container"
        grep -qxF "Volume=/var/lib/materia/components/builder/nativelink-$tier-ca.json:/etc/step-ca/ca.json:ro" "$container"
        grep -qxF "Volume=/var/lib/materia/components/builder/nativelink-$tier.tpl:/etc/step-ca/nativelink-$tier.tpl:ro" "$container"
        grep -qxF 'Network=builder.network' "$container"
        grep -qxF 'ReadOnly=true' "$container"
        grep -qxF 'DropCapability=ALL' "$container"
        assert_equal "$(grep -c '^PublishPort=' "$container")" 1
        run grep -qE '^PublishPort=0\.0\.0\.0' "$container"
        assert_failure
        refute grep -qF "step-ca/$( [[ $tier == pr ]] && echo main || echo pr )" "$container"
    done <<'EOS'
pr main 9001
main pr 9002
EOS
}

@test "NativeLink's mTLS listeners trust the separate PR and main roots and --check accepts every config" {
    run jq -e '
        [.servers[] | select(.name == "cas-pr" or .name == "cas-main" or .name == "cas-client") | .name] ==
            ["cas-client", "cas-pr", "cas-main"] and
        (.servers[] | select(.name == "cas-pr") | .listener.http.tls) == {
            "cert_file": "/var/lib/step-ca/pr/tls/serving.crt",
            "key_file": "/var/lib/step-ca/pr/tls/serving.key",
            "client_ca_file": "/var/lib/step-ca/pr/certs/root_ca.crt",
            "client_crl_file": "/var/lib/step-ca/pr/tls/crl.pem"
        } and
        (.servers[] | select(.name == "cas-main") | .listener.http.tls) == {
            "cert_file": "/var/lib/step-ca/main/tls/serving.crt",
            "key_file": "/var/lib/step-ca/main/tls/serving.key",
            "client_ca_file": "/var/lib/step-ca/main/certs/root_ca.crt",
            "client_crl_file": "/var/lib/step-ca/main/tls/crl.pem"
        }' "$nativelink_component/cas.json5"
    assert_success
    run jq -e '
        [.servers[] | select(.name == "scheduler-pr" or .name == "scheduler-main" or .name == "scheduler-private") | .name] ==
            ["scheduler-pr", "scheduler-main", "scheduler-private"] and
        (.servers[] | select(.name == "scheduler-pr") | .listener.http.tls.client_ca_file) ==
            "/var/lib/step-ca/pr/certs/root_ca.crt" and
        (.servers[] | select(.name == "scheduler-main") | .listener.http.tls.client_ca_file) ==
            "/var/lib/step-ca/main/certs/root_ca.crt" and
        (.servers[] | select(.name == "scheduler-pr") |
            .services.execution[0].instance_name == "pr" and
            .services.capabilities[0].remote_execution.scheduler == "MAIN_SCHEDULER") and
        (.servers[] | select(.name == "scheduler-main") |
            .services.execution[0].instance_name == "main" and
            .services.capabilities[0].remote_execution.scheduler == "MAIN_SCHEDULER") and
        (.servers[] | select(.name == "scheduler-private") |
            .services | has("worker_api") and has("admin") and has("health"))' \
        "$nativelink_component/scheduler.json5"
    assert_success
    run grep -qF 'PublishPort=127.0.0.1:50061' "$nativelink_component/nativelink-cas.container"
    assert_failure
    run grep -qF 'PublishPort=127.0.0.1:50061' "$nativelink_component/nativelink-scheduler.container"
    assert_failure
    command -v nativelink >/dev/null 2>&1 ||
        skip "nativelink is not on PATH (CI installs the pinned release binary)"
    local config count=0
    for config in "$nativelink_component"/*.json5; do
        [[ -f $config ]] || continue
        count=$((count + 1))
        run nativelink --check "$config"
        assert_success
    done
    assert_equal "$count" 3
}

@test "the builder image is a table reference, policy admits it and Zot caches it" {
    grep -qxF 'Image=docker.io/smallstep/step-ca:0.31.0' "$component/step-ca-pr.container"
    run bash -c 'source "$1"; app_image_matches "$2"' _ \
        "$repo_root/infra/scripts/quadlet-images.sh" "docker.io/smallstep/step-ca:0.31.0"
    assert_success
    run jq -r '.["docker.io/smallstep/step-ca"][0].type' \
        "$repo_root/infra/lib/containers/policy.d/server.json"
    assert_success
    assert_output "insecureAcceptAnything"
    run jq -e '[.extensions.sync.registries[].content[].prefix] | index("/smallstep/step-ca") != null' \
        "$materia/components/zot/config.json"
    assert_success
    for dir in /var/lib/step-ca /var/lib/step-ca/pr /var/lib/step-ca/main; do
        run grep -qxF "d $dir 0700 root root -" \
            "$repo_root/hosts/server/rootfs/etc/tmpfiles.d/homelab.conf"
        assert_success
    done
}

@test "the operator runbook documents CA initialization, edge staging and the 90-day static fallback" {
    runbook=$repo_root/hosts/server/runbook.md
    section=$(sed -n '/^### 5\.30 Deploy the public builder and step-ca/,/^## 6\. Recover/p' "$runbook")
    assert grep -qF 'step ca init --no-db' <<<"$section"
    assert grep -qF 'Nativelink PR' <<<"$section"
    assert grep -qF 'Nativelink Main' <<<"$section"
    assert grep -qF 'nativelink-pr' <<<"$section"
    assert grep -qF 'nativelink-main' <<<"$section"
    assert grep -qF 'builder.sammohr.dev' <<<"$section"
    assert grep -qF 'crl.pem' <<<"$section"
    assert grep -qF 'NativeLink restart' <<<"$section"
    assert grep -qF '2160h' <<<"$section"
    assert grep -qF '90 days' <<<"$section"
    assert grep -qF 'Vault is not used' <<<"$section"
    assert grep -qF '/etc/caddy/builder/pr-root.crt' <<<"$section"
    assert grep -qF '/etc/caddy/builder/main-root.crt' <<<"$section"
    assert grep -qF '/etc/caddy/builder/pr-bridge.key' <<<"$section"
    assert grep -qF '/etc/caddy/builder/main-bridge.key' <<<"$section"
    assert grep -qF 'https://builder.sammohr.dev/ca/pr' <<<"$section"
    assert grep -qF 'https://builder.sammohr.dev/ca/main' <<<"$section"
    assert grep -qF 'builder-roots.pem' <<<"$section"
    assert grep -qF '/etc/ssl/certs/ca-certificates.crt' <<<"$section"
    edge_runbook=$repo_root/hosts/edge/runbook.md
    edge_section=$(sed -n '/^## Bootstrap the fresh edge/,/^## The personal site on the apex/p' "$edge_runbook")
    assert grep -qF '/etc/caddy/builder' <<<"$edge_section"
    assert grep -qF 'pr-root.crt' <<<"$edge_section"
    assert grep -qF 'builder.sammohr.dev' <<<"$edge_section"
    secrets_doc=$repo_root/docs/secrets.md
    assert grep -qF '/var/lib/step-ca' "$secrets_doc"
    assert grep -qF 'Vault is not used' "$secrets_doc"
    assert grep -qF '90-day' "$secrets_doc"
}
