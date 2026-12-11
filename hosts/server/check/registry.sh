# shellcheck shell=bash
# shellcheck disable=SC2016,SC2034,SC2154  # helpers and globals come from the entrypoint
# The local Zot cache that serves third-party application images. It is
# additive until the application rows move: the old signed mirror still names
# ghcr.io/smores56/homelab for the ten apps, and Zot's own image is the one
# non-application Quadlet allowed outside that namespace.
#
# The check reads the committed config, not a running service. The live proof
# is the cutover task; this section keeps the cache's contract in the tree.
# shellcheck source=../../scripts/quadlet-images.sh disable=SC1091
source "$repo/scripts/quadlet-images.sh"

zot_config=hosts/server/zot/config.json
zot_quadlet=hosts/server/units/quadlet/zot.container
zot_cache=/var/lib/cache/zot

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

# The exact upstream content prefixes are the cache's allowlist. A repository
# that is not here is not cached, even if a future policy entry allows it.
for _prefix in \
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
  check "Zot syncs $_prefix" jq -e --arg p "$_prefix" \
    '[.extensions.sync.registries[].content[].prefix] | index($p)' "$zot_config"
done
unset _prefix

check "the Zot Quadlet names the direct upstream image" grep -qxF "Image=$zot_image" "$zot_quadlet"
check "Zot re-resolves its tag" grep -qxF 'AutoUpdate=registry' "$zot_quadlet"
check "Zot publishes only on the host loopback" grep -qxF 'PublishPort=127.0.0.1:5000:5000' "$zot_quadlet"
check "Zot caches on tank/cache" grep -qxF "Volume=$zot_cache:/var/lib/zot:Z" "$zot_quadlet"
check "Zot mounts its sysext config" grep -qxF 'Volume=/usr/share/zot/config.json:/etc/zot/config.json:ro' "$zot_quadlet"
check "Zot requires the cache readiness unit" grep -qE '^Requires=.*zfs-ready@cache\.service' "$zot_quadlet"
check "Zot starts after the cache readiness unit" grep -qE '^After=.*zfs-ready@cache\.service' "$zot_quadlet"

check "the extension ships the Zot Quadlet" \
  grep -qF '/usr/share/containers/systemd/zot.container' hosts/server/sysext/payload.tsv
check "the extension ships the Zot config" \
  grep -qF '/usr/share/zot/config.json' hosts/server/sysext/payload.tsv
check "tmpfiles creates the Zot cache" \
  grep -qxF "d $zot_cache 0750 root root -" hosts/server/rootfs/etc/tmpfiles.d/homelab.conf

# The Zot image is not an application row; its variable lives beside the table
# so every check reads the same reference, and its exact repository is already
# in the policy.
if [[ -n ${policy:-} && -s $policy ]]; then
  zot_policy=$policy
else
  zot_policy=$(mktemp)
  trap 'rm -f "$zot_policy"' EXIT
  ./lib/containers/render-policy.sh server >"$zot_policy"
fi
check "policy allows the exact Zot image" jq -e \
  '.transports.docker["ghcr.io/project-zot/zot"][0].type == "insecureAcceptAnything"' \
  "$zot_policy"
