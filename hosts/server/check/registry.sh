# shellcheck shell=bash
# shellcheck disable=SC2016,SC2034,SC2154  # helpers and globals come from the entrypoint
# The local Zot cache that serves third-party application images. The table
# names the exact upstream references, the mirror config points their registries
# at Zot, and the policy accepts each exact repository; Zot's own image is the
# infrastructure row that stays direct.
#
# The check reads the committed config, not a running service. The live proof
# is the cutover task; this section keeps the cache's contract in the tree.
# shellcheck source=../../infra/scripts/quadlet-images.sh disable=SC1091
source "$repo/infra/scripts/quadlet-images.sh"

zot_config=apps/materia/components/zot/config.json
zot_quadlet=apps/materia/components/zot/zot.container
zot_registries=hosts/server/rootfs/etc/containers/registries.conf.d/50-zot.conf
zot_cache=/var/lib/cache/zot
zot_ref=$(app_image_ref zot)

check "the Zot config is tracked" test -s "$zot_config"
check "the Zot Quadlet is tracked" test -s "$zot_quadlet"
check "Zot keeps Docker media types and upstream digests as-is" jq -e \
  '.http.compat | index("docker2s2")' "$zot_config"
check "the deprecated preserveDigest key is absent" lacks '"preserveDigest"' "$zot_config"
check "Zot rechecks cached tags every 15 minutes" jq -e \
  '.extensions.sync.registries | all(.manifestCheckInterval == "15m")' "$zot_config"
check "Zot keeps a tag only while it is pulled within 7 days" jq -e \
  '[.storage.retention.policies[].keepTags[]?.pulledWithin] | index("168h")' "$zot_config"
check "Zot keeps untagged content only while it is pulled within 7 days" jq -e \
  '[.storage.retention.policies[].keepUntagged?.pulledWithin] | index("168h")' "$zot_config"
check "Zot runs garbage collection" jq -e '.storage.gc == true' "$zot_config"

# The mirror list is tried before the primary location; keeping both in the
# same registry table is what makes a Zot outage slow a pull down instead of
# failing it. The mirror path is the cache's storage path, not a reference any
# unit or policy entry names.
zot_registry_mirror() { # <file> <prefix> <mirror>
  python3 - "$1" "$2" "$3" <<'PY'
import sys, tomllib

path, prefix, mirror = sys.argv[1:]
with open(path, "rb") as config:
    data = tomllib.load(config)
for registry in data.get("registry", []):
    if registry.get("prefix") != prefix:
        continue
    mirrors = registry.get("mirror", [])
    if len(mirrors) != 1:
        sys.exit(1)
    if mirrors[0].get("location") != mirror or mirrors[0].get("insecure") is not True:
        sys.exit(1)
    if registry.get("location") != prefix:
        sys.exit(1)
    sys.exit(0)
sys.exit(1)
PY
}

zot_registry_excludes() { # <file>
  python3 - "$1" <<'PY'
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
}

check "the Zot mirror config is tracked" test -s "$zot_registries"
check "the Zot mirror config parses as TOML" python3 -c \
  'import sys, tomllib; tomllib.load(open(sys.argv[1], "rb"))' "$zot_registries"
while IFS='|' read -r _scope _mirror; do
  check "$_scope tries Zot before the primary registry" \
    zot_registry_mirror "$zot_registries" "$_scope" "$_mirror"
done <<'EOS'
docker.io|127.0.0.1:5000/docker-images
ghcr.io/immich-app|127.0.0.1:5000/ghcr-images/immich-app
ghcr.io/ggml-org|127.0.0.1:5000/ghcr-images/ggml-org
ghcr.io/tracemachina|127.0.0.1:5000/ghcr-images/tracemachina
EOS
unset _scope _mirror
check "the mirror config leaves the built and Zot namespaces direct" \
  zot_registry_excludes "$zot_registries"

# The exact upstream content prefixes are the cache's allowlist. A repository
# that is not here is not cached, even if a future policy entry allows it.
for _prefix in \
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
  check "Zot syncs $_prefix" jq -e --arg p "$_prefix" \
    '[.extensions.sync.registries[].content[].prefix] | index($p)' "$zot_config"
done
unset _prefix

check "the Zot Quadlet names the direct upstream image" grep -qxF "Image=$zot_ref" "$zot_quadlet"
check "Zot re-resolves its tag" grep -qxF 'AutoUpdate=registry' "$zot_quadlet"
check "Zot publishes only on the host loopback" grep -qxF 'PublishPort=127.0.0.1:5000:5000' "$zot_quadlet"
check "Zot caches on tank/cache" grep -qxF "Volume=$zot_cache:/var/lib/zot:Z" "$zot_quadlet"
check "Zot mounts its component config" grep -qxF 'Volume=/var/lib/materia/components/zot/config.json:/etc/zot/config.json:ro' "$zot_quadlet"
check "Zot requires the cache readiness unit" grep -qE '^Requires=.*zfs-ready@cache\.service' "$zot_quadlet"
check "Zot starts after the cache readiness unit" grep -qE '^After=.*zfs-ready@cache\.service' "$zot_quadlet"

check "the zot component manifest declares its service" \
  grep -qF 'Service = "zot.service"' apps/materia/components/zot/MANIFEST.toml
check "the payload no longer ships a second Zot Quadlet" \
  lacks '/usr/share/containers/systemd/zot.container' hosts/server/sysext/payload.tsv
check "the payload no longer ships a second Zot config" \
  lacks '/usr/share/zot/config.json' hosts/server/sysext/payload.tsv
check "tmpfiles creates the Zot cache" \
  grep -qxF "d $zot_cache 0750 root root -" hosts/server/rootfs/etc/tmpfiles.d/homelab.conf

# Zot is an infrastructure row, not an application: the Quadlet checks include
# it, while application loops skip it. Its exact repository is in the policy.
if [[ -n ${policy:-} && -s $policy ]]; then
  zot_policy=$policy
else
  zot_policy=$(mktemp)
  trap 'rm -f "$zot_policy"' EXIT
  ./infra/lib/containers/render-policy.sh server >"$zot_policy"
fi
check "policy allows the exact Zot image" jq -e \
  '.transports.docker["ghcr.io/project-zot/zot"][0].type == "insecureAcceptAnything"' \
  "$zot_policy"
while IFS= read -r _repo; do
  check "policy allows the exact upstream repository $_repo" jq -e --arg repo "$_repo" \
    '.transports.docker[$repo][0].type == "insecureAcceptAnything"' "$zot_policy"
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
unset _repo
check "policy has no broad docker.io entry" jq -e \
  '.transports.docker["docker.io"] == null' "$zot_policy"
check "policy has no broad ghcr.io entry" jq -e \
  '.transports.docker["ghcr.io"] == null' "$zot_policy"
check "policy names user-intent refs, not mirror paths" jq -e \
  '[.transports.docker | keys[] | select(startswith("127.0.0.1:5000"))] | length == 0' \
  "$zot_policy"
