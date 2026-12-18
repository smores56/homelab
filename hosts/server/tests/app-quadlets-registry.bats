#!/usr/bin/env bats
# bats file_tags=core
# The local Zot cache: the config that preserves upstream digests, the
# loopback-only Quadlet, the sysext delivery, the cache dataset, the exact
# policy entries, and the payload delivery every Quadlet depends on.
#
#   bats hosts/server/tests/app-quadlets-registry.bats
load ../../../tests/helpers
load ./app-quadlets-lib

setup_file() { aq_setup_file; }
setup() { aq_setup; }

@test "the Zot config keeps Docker media types and upstream digests as-is" {
  run jq -e '.http.compat | index("docker2s2")' apps/materia/components/zot/config.json
  assert_success
  run grep -qF '"preserveDigest"' apps/materia/components/zot/config.json
  assert_failure
}

@test "Zot rechecks cached tags every fifteen minutes and retains pulled tags for seven days" {
  run jq -e '.extensions.sync.registries | all(.manifestCheckInterval == "15m")' \
    apps/materia/components/zot/config.json
  assert_success
  run jq -e '[.storage.retention.policies[].keepTags[]?.pulledWithin] | index("168h")' \
    apps/materia/components/zot/config.json
  assert_success
  run jq -e '[.storage.retention.policies[].keepUntagged?.pulledWithin] | index("168h")' \
    apps/materia/components/zot/config.json
  assert_success
}

@test "Zot syncs only the exact application repositories" {
  local prefix
  for prefix in \
    /valkey/valkey \
    /koalilla/opds-server \
    /henrygd/beszel \
    /henrygd/beszel-agent \
    /syncthing/syncthing \
    /navidrome/navidrome \
    /creativeprojects/resticprofile \
    /chromedp/headless-shell \
    /smallstep/step-ca \
    /immich-app/immich-server \
    /immich-app/immich-machine-learning \
    /immich-app/postgres \
    /ggml-org/llama.cpp \
    /tracemachina/nativelink; do
    run jq -e --arg p "$prefix" \
      '[.extensions.sync.registries[].content[].prefix] | index($p)' \
      apps/materia/components/zot/config.json
    assert_success
  done
}

@test "the Zot Quadlet is loopback-only and caches on tank/cache" {
  run grep -qxF 'Image=ghcr.io/project-zot/zot:latest' \
    apps/materia/components/zot/zot.container
  assert_success
  run grep -qxF 'AutoUpdate=registry' apps/materia/components/zot/zot.container
  assert_success
  run grep -qxF 'PublishPort=127.0.0.1:5000:5000' \
    apps/materia/components/zot/zot.container
  assert_success
  run grep -qxF 'Volume=/var/lib/cache/zot:/var/lib/zot:Z' \
    apps/materia/components/zot/zot.container
  assert_success
  run grep -qE '^Requires=.*zfs-ready@cache\.service' \
    apps/materia/components/zot/zot.container
  assert_success
}

@test "the zot component ships the Zot Quadlet and its config" {
  run grep -qF 'Service = "zot.service"' \
    apps/materia/components/zot/MANIFEST.toml
  assert_success
  assert [ -f apps/materia/components/zot/zot.container ]
  assert [ -f apps/materia/components/zot/config.json ]
  grep -qF 'Volume=/var/lib/materia/components/zot/config.json:/etc/zot/config.json:ro' \
    apps/materia/components/zot/zot.container
  run grep -qF '/usr/share/containers/systemd/zot.container' \
    hosts/server/sysext/payload.tsv
  assert_failure
  run grep -qF '/usr/share/zot/config.json' hosts/server/sysext/payload.tsv
  assert_failure
}

@test "tmpfiles creates the Zot cache directory" {
  run grep -qxF 'd /var/lib/cache/zot 0750 root root -' \
    hosts/server/rootfs/etc/tmpfiles.d/homelab.conf
  assert_success
}

@test "the policy allows the exact Zot repository without a broad registry entry" {
  local policy
  policy=$(./infra/lib/containers/render-policy.sh server)
  run jq -e '.transports.docker["ghcr.io/project-zot/zot"][0].type == "insecureAcceptAnything"' \
    <<<"$policy"
  assert_success
  run jq -e '.transports.docker["docker.io"] == null and .transports.docker["ghcr.io"] == null' \
    <<<"$policy"
  assert_success
}

@test "the mirror config tries Zot first and keeps the primary registry as fallback" {
  local scope mirror
  while IFS='|' read -r scope mirror; do
    run python3 - hosts/server/rootfs/etc/containers/registries.conf.d/50-zot.conf \
      "$scope" "$mirror" <<'PY'
import sys, tomllib

path, prefix, mirror = sys.argv[1:]
with open(path, "rb") as config:
    data = tomllib.load(config)
for registry in data.get("registry", []):
    if registry.get("prefix") != prefix:
        continue
    if registry.get("location") != prefix:
        sys.exit(1)
    if registry.get("mirror") != [{"location": mirror, "insecure": True}]:
        sys.exit(1)
    sys.exit(0)
sys.exit(1)
PY
    assert_success
  done <<'EOS'
docker.io|127.0.0.1:5000/docker-images
ghcr.io/immich-app|127.0.0.1:5000/ghcr-images/immich-app
ghcr.io/ggml-org|127.0.0.1:5000/ghcr-images/ggml-org
ghcr.io/tracemachina|127.0.0.1:5000/ghcr-images/tracemachina
EOS
}

@test "the mirror config leaves the built and Zot namespaces direct" {
  run python3 - hosts/server/rootfs/etc/containers/registries.conf.d/50-zot.conf <<'PY'
import sys, tomllib

with open(sys.argv[1], "rb") as config:
    data = tomllib.load(config)
registries = data.get("registry", [])
if len(registries) != 4:
    sys.exit(1)
for registry in registries:
    locations = [registry.get("prefix", ""), registry.get("location", "")]
    locations += [mirror.get("location", "") for mirror in registry.get("mirror", [])]
    for location in locations:
        if location == "ghcr.io" or location.startswith(
            ("ghcr.io/smores56", "ghcr.io/project-zot")
        ):
            sys.exit(1)
        if "smores56" in location or "project-zot" in location:
            sys.exit(1)
sys.exit(0)
PY
  assert_success
}

@test "the policy allows each exact upstream repository" {
  local policy repo
  policy=$(./infra/lib/containers/render-policy.sh server)
  while IFS= read -r repo; do
    run jq -e --arg repo "$repo" \
      '.transports.docker[$repo][0].type == "insecureAcceptAnything"' <<<"$policy"
    assert_success
  done <<'EOS'
docker.io/valkey/valkey
docker.io/koalilla/opds-server
docker.io/henrygd/beszel
docker.io/henrygd/beszel-agent
docker.io/syncthing/syncthing
docker.io/navidrome/navidrome
docker.io/creativeprojects/resticprofile
docker.io/chromedp/headless-shell
docker.io/smallstep/step-ca
ghcr.io/immich-app/immich-server
ghcr.io/immich-app/immich-machine-learning
ghcr.io/immich-app/postgres
ghcr.io/ggml-org/llama.cpp
ghcr.io/tracemachina/nativelink
EOS
}

@test "the policy keeps built images signed and names no mirror path" {
  local policy
  policy=$(./infra/lib/containers/render-policy.sh server)
  run jq -e '.transports.docker["ghcr.io/smores56/homelab"][0].type == "sigstoreSigned"' \
    <<<"$policy"
  assert_success
  run jq -e '[.transports.docker | keys[] | select(startswith("127.0.0.1:5000"))] | length == 0' \
    <<<"$policy"
  assert_success
}

# Every unit the generator has to convert is delivered. A network file left out
# of the Containerfile makes the generator drop the container that requests it,
# and opdshelf.network did exactly that on the first T5 boot. The delivery is
# either this image's COPY or a payload row (SDLC #1241), never both: the
# extension merges above the image, so a file in both is the extension winning.
# This assertion moved here when the mirror suite retired.
for _u in hosts/server/units/quadlet/*.container hosts/server/units/quadlet/*.network; do
  _unit=${_u#hosts/server/units/quadlet/}
  if [[ $_unit == pattern.container ]]; then
    continue
  fi
  registered "the extension ships $_unit" image_installs "$_unit"
done
unset _u _unit
