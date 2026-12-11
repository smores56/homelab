#!/usr/bin/env bats
# bats file_tags=core
# The local Zot cache: the config that preserves upstream digests, the
# loopback-only Quadlet, the sysext delivery, the cache dataset, and the exact
# policy entry that lets the cache's own image start.
#
# This file is additive while the application rows still name the old signed
# mirror. The table and the ten upstream references arrive with the switch
# task; this suite holds the cache's own contract in the meantime.
#
#   bats tests/core/app-quadlets-registry.bats
load ../helpers

setup() {
  cd "$repo_root" || return 1
}

@test "the Zot config keeps Docker media types and upstream digests as-is" {
  run jq -e '.http.compat | index("docker2s2")' hosts/server/zot/config.json
  assert_success
  run grep -qF '"preserveDigest"' hosts/server/zot/config.json
  assert_failure
}

@test "Zot rechecks cached tags every fifteen minutes and retains pulled tags for seven days" {
  run jq -e '.extensions.sync.registries | all(.manifestCheckInterval == "15m")' \
    hosts/server/zot/config.json
  assert_success
  run jq -e '[.storage.retention.policies[].keepTags[]?.pulledWithin] | index("168h")' \
    hosts/server/zot/config.json
  assert_success
  run jq -e '[.storage.retention.policies[].keepUntagged?.pulledWithin] | index("168h")' \
    hosts/server/zot/config.json
  assert_success
}

@test "Zot syncs only the exact application repositories" {
  local prefix
  for prefix in \
    /valkey/valkey \
    /koalilla/opds-server \
    /syncthing/syncthing \
    /navidrome/navidrome \
    /restic/restic \
    /chromedp/headless-shell \
    /immich-app/immich-server \
    /immich-app/immich-machine-learning \
    /immich-app/postgres \
    /ggml-org/llama.cpp; do
    run jq -e --arg p "$prefix" \
      '[.extensions.sync.registries[].content[].prefix] | index($p)' \
      hosts/server/zot/config.json
    assert_success
  done
}

@test "the Zot Quadlet is loopback-only and caches on tank/cache" {
  run grep -qxF 'Image=ghcr.io/project-zot/zot:latest' \
    hosts/server/units/quadlet/zot.container
  assert_success
  run grep -qxF 'AutoUpdate=registry' hosts/server/units/quadlet/zot.container
  assert_success
  run grep -qxF 'PublishPort=127.0.0.1:5000:5000' \
    hosts/server/units/quadlet/zot.container
  assert_success
  run grep -qxF 'Volume=/var/lib/cache/zot:/var/lib/zot:Z' \
    hosts/server/units/quadlet/zot.container
  assert_success
  run grep -qE '^Requires=.*zfs-ready@cache\.service' \
    hosts/server/units/quadlet/zot.container
  assert_success
}

@test "the extension ships the Zot Quadlet and its config" {
  run grep -qF '/usr/share/containers/systemd/zot.container' \
    hosts/server/sysext/payload.tsv
  assert_success
  run grep -qF '/usr/share/zot/config.json' hosts/server/sysext/payload.tsv
  assert_success
}

@test "tmpfiles creates the Zot cache directory" {
  run grep -qxF 'd /var/lib/cache/zot 0750 root root -' \
    hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
  assert_success
}

@test "the policy allows the exact Zot repository without a broad registry entry" {
  local policy
  policy=$(./lib/containers/render-policy.sh server)
  run jq -e '.transports.docker["ghcr.io/project-zot/zot"][0].type == "insecureAcceptAnything"' \
    <<<"$policy"
  assert_success
  run jq -e '.transports.docker["docker.io"] == null and .transports.docker["ghcr.io"] == null' \
    <<<"$policy"
  assert_success
}
