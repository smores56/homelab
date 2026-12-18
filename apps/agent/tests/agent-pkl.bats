#!/usr/bin/env bats
# bats file_tags=materia
# apps/agent/agent.pkl is the one source for the personal agent plane: its
# containers, sealed and shared networks, collectors, mail stream, assistant
# updater and egress policy/renderer. These run the Pkl tests, prove the
# committed Materia repository is its output, and hold the retired static
# payload copies out of the tree.
#
#   bats apps/agent/tests/agent-pkl.bats
load ../../../tests/helpers

# shellcheck disable=SC2154 # helpers.bash assigns repo_root when it is loaded
materia=$repo_root/apps/materia
component=$materia/components/agent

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

@test "the rendered repository has the agent component and its resources" {
    for file in MANIFEST.toml agent-local.container agent-model.container \
        agent-media.container tinyfish-proxy.container agent-egress-proxy.container \
        browser.container source-watch.container agent-config.container \
        agent-local.network agent-egress.network agent-collect.network agent-ffs.network \
        agent-egress.sh agent-egress.nft \
        agent-collect-sync.service agent-collect-sync.timer \
        agent-collect-calendar.service agent-collect-calendar.timer \
        agent-collect-finance.service agent-collect-finance.timer \
        agent-mail-stream.service agent-opencode-update.sh \
        assistant-opencode-update.sh assistant-opencode-update.service \
        assistant-opencode-update.timer; do
        assert [ -f "$component/$file" ]
    done
    grep -qF 'Image=ghcr.io/smores56/homelab/assistant:latest' "$component/agent-local.container"
    grep -qF 'Image=docker.io/chromedp/headless-shell:latest' "$component/browser.container"
    grep -qF 'Components = ["opdshelf", "beszel", "navidrome", "syncthing", "immich", "agent", "zot", "host-jobs", "nativelink", "builder"]' \
        "$materia/MANIFEST.toml"
}

@test "the shared networks are recreated and keep their bridge shape" {
    for net in agent-local agent-egress agent-collect agent-ffs; do
        grep -qxF 'NetworkDeleteOnStop=true' "$component/$net.network"
        refute grep -q '^NetworkName=' "$component/$net.network"
    done
    grep -qxF 'Options=no_default_route=true' "$component/agent-local.network"
    refute grep -qxF 'Internal=true' "$component/agent-local.network"
    grep -qxF 'Subnet=10.89.73.0/24' "$component/agent-ffs.network"
    grep -qxF 'Internal=true' "$component/agent-ffs.network"
}

@test "every generated secret is component-scoped and absent from the boot manifest" {
    grep -qF 'Secrets = ["agent-immich-api-key", "agent-thundermail-app-password", "agent-ui-assistant-password", "simplefin-access-url", "tinyfish-api-key"]' \
        "$component/MANIFEST.toml"
    for name in agent-immich-api-key agent-thundermail-app-password \
        agent-ui-assistant-password simplefin-access-url tinyfish-api-key; do
        run grep -qE "^$name\.yaml[[:space:]]" \
            "$repo_root/hosts/server/rootfs/usr/share/homelab/secrets.manifest"
        assert_failure
    done
}

@test "the manifest restarts every consumer from its network and policy files" {
    manifest=$component/MANIFEST.toml
    grep -qF 'Service = "agent-local-network.service"' "$manifest"
    grep -qF 'Service = "agent-collect-network.service"' "$manifest"
    grep -qF 'Service = "agent-ffs-network.service"' "$manifest"
    grep -qF 'Service = "agent-egress-network.service"' "$manifest"
    grep -qF 'RestartedBy = ["agent-egress.network", "agent-egress.sh", "agent-egress.nft"]' "$manifest"
    grep -qF 'RestartedBy = ["agent-local.container", "agent-local.network"]' "$manifest"
    grep -qF 'RestartedBy = ["agent-model.container", "agent-local.network"]' "$manifest"
    grep -qF 'RestartedBy = ["tinyfish-proxy.container", "agent-local.network", "agent-egress.network"]' "$manifest"
    grep -qF 'RestartedBy = ["agent-media.container", "agent-collect.network"]' "$manifest"
    grep -qF 'RestartedBy = ["agent-egress-proxy.container", "agent-ffs.network", "agent-collect.network"]' "$manifest"
}

@test "the static agent plane and egress copies are retired" {
    for path in hosts/server/units/quadlet/agent-collect.network \
        hosts/server/units/quadlet/agent-config.container \
        hosts/server/units/quadlet/agent-egress.network \
        hosts/server/units/quadlet/agent-ffs.network \
        hosts/server/units/quadlet/agent-local.container \
        hosts/server/units/quadlet/agent-local.network \
        hosts/server/units/quadlet/agent-media.container \
        hosts/server/units/quadlet/agent-model.container \
        hosts/server/units/quadlet/browser.container \
        hosts/server/units/quadlet/source-watch.container \
        hosts/server/units/quadlet/tinyfish-proxy.container \
        hosts/server/units/systemd/agent-collect@.service \
        hosts/server/units/systemd/agent-collect-calendar.timer \
        hosts/server/units/systemd/agent-collect-finance.timer \
        hosts/server/units/systemd/agent-collect-sync.timer \
        hosts/server/scripts/agent-egress.sh \
        hosts/server/scripts/assistant-opencode-update.sh \
        hosts/server/scripts/agent-opencode-update.sh \
        hosts/server/rootfs/usr/share/homelab/nftables/agent-egress.nft; do
        refute [ -e "$repo_root/$path" ]
    done
    run grep -qE 'hosts/server/(units/quadlet/agent-|units/systemd/agent-|scripts/agent-egress|scripts/agent-opencode|scripts/assistant-opencode)' \
        "$repo_root/hosts/server/sysext/payload.tsv"
    assert_failure
}

@test "the host allows the browser image and the egress policy allows and drops" {
    run jq -r '.["docker.io/chromedp/headless-shell"][0].type' \
        "$repo_root/infra/lib/containers/policy.d/server.json"
    assert_success
    assert_output "insecureAcceptAnything"
    grep -qF 'accept comment "bridge peers"' "$component/agent-egress.nft"
    grep -qF 'drop comment "private, link-local and host destinations"' \
        "$component/agent-egress.nft"
    grep -qF '@test "the policy denies every protected range"' \
        "$repo_root/hosts/server/tests/agent-egress.bats"
    grep -qF '@test "the policy keeps public egress by default"' \
        "$repo_root/hosts/server/tests/agent-egress.bats"
}
