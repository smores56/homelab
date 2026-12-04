#!/usr/bin/env bash
# Pinned application images for the smortress Quadlets (SDLC #708, T5).
#
# Sourced by scripts/mirror-quadlet-images.sh and the application Quadlet suite under
# tests/core/app-quadlets-*.bats, whose register loops enumerate this table; never
# run on its own. The table is the only place an application version is decided.
#
# Nothing here may name an upstream registry: the runtime default-reject policy
# accepts an application image only when it is signed by the smortress cosign key
# and pushed under ghcr.io/smores56/homelab-platform. `mirror-quadlet-images.sh`
# copies each upstream image into that namespace by digest, so the bytes and the
# digest are identical to upstream and the signature is ours.
#
# name|upstream reference|digest
#
# An `upstream reference` is either an upstream image reference, which
# `mirror-quadlet-images.sh` copies by digest, or `built:<Containerfile>`, which
# names an image this repository builds and signs itself
# (.github/workflows/publish-images.yml). A built row has no upstream
# digest to preserve because the bytes are ours; the digest is the last build's,
# and the row is written from the digest that run printed.
#
# Immich stays on v3.0.3 until the cutover restore has passed: the database in
# the legacy backup was written by that version, and a major upgrade belongs in
# its own maintenance window, not inside a data migration.
#
# shellcheck disable=SC2034  # sourced library: consumers use a subset

app_repo=ghcr.io/smores56/homelab-platform

app_images=(
  'immich-server|ghcr.io/immich-app/immich-server:v3.0.3|sha256:c716dc20f957aafd89fa9d284a2ec63e25c9e2d8d8e87c6197d540a3dce237db'
  'immich-machine-learning|ghcr.io/immich-app/immich-machine-learning:v3.0.3|sha256:d76fe88b69282c09a97eac4f82dafa82cfd77bce274bc742591cde974f87dacb'
  'immich-postgres|ghcr.io/immich-app/postgres:17-vectorchord0.4.3-pgvector0.8.1|sha256:79b95b795f0911e95ffa4d092a2162c4d81a984d5629bc8f786afe0bc0657671'
  'immich-valkey|docker.io/valkey/valkey:9|sha256:3add1a336a920ea54770a001ab6feb3da5fceea96a40373a3a2cd469b815f0b7'
  'opdshelf|docker.io/koalilla/opds-server@sha256:b82f94f72b41686fd9169a2269d65550f411a97dfa341a330df88b0bfab0af35|sha256:b82f94f72b41686fd9169a2269d65550f411a97dfa341a330df88b0bfab0af35'
  'syncthing|docker.io/syncthing/syncthing:2.1.7|sha256:2b71da7c0d0a91a6ae5285ad079226fecc0a365d08b27720e1f7037b018f7546'
  # The music server (SDLC #835). The library is mounted read-only; the database
  # is a state dataset in the music restore unit, not a second one.
  'navidrome|docker.io/navidrome/navidrome:0.64.2|sha256:38dc2727bfcfd5ede290f8ada114fc90368146f265ae4701ddddbcbe2a44ee52'
  # The Restic plane's engine (SDLC #1234, T5). The drivers stay on the host
  # because they own the ZFS snapshots, the state journal and the deadlines;
  # only the restic binary rides this container, so a restic upgrade stops
  # being an OS rebuild and a reboot. The three restic units name the reference
  # once as `Environment=RESTIC_IMAGE=`, which is the consumer deploy.sh
  # accepts for this row.
  'restic|docker.io/restic/restic:0.19.1|sha256:136600b6ff6843d61d355f7f71f460a166429f35de6fd11b568fece3c9a4d510'
  # The tailscale CLI (SDLC #1241, T7). The reconciler stays on the host -- it
  # needs jq and the shipped plan verifier, neither of which this image has --
  # and only the CLI rides the container: it talks to tailscaled over the unix
  # socket, so the host tailscaled is still the thing running.
  #
  # This row is the one pin whose version is not free: the CLI and the host's
  # tailscaled speak one protocol, and tailscaled comes from the uCore stream,
  # not from here. So the pin must match `tailscale version` on the host at the
  # stream's current tailscale, and a stream bump is the moment to revisit it --
  # a CLI older than its tailscaled loses subcommands, a newer one may refuse
  # the daemon. v1.102.5 is the operator machine's current version.
  #
  # The image's entrypoint is /usr/local/bin/containerboot, so every caller has
  # to name /usr/local/bin/tailscale itself; `smortress-tailscale-serve.service`
  # names this reference once as `Environment=TAILSCALE_IMAGE=`, which is the
  # consumer deploy.sh accepts for this row.
  'tailscale|docker.io/tailscale/tailscale:v1.102.5|sha256:c507f3a2a6ab1cabd8d809b98edeb41edbd5c3fb6ad9632ffd098b4c7d0b4065'
  # Agent deployments (SDLC #711). agent-model is the pinned local inference
  # server. agent-runtime is Hermes with this repository's collector and proxy
  # code baked in: those programs used to ride the bootc image and be
  # bind-mounted in, which made an agent change an OS rebuild and a reboot.
  # b12602 is the first build carrying the merged Inkling 2 loop architecture
  # (llama.cpp PR #32694, merged 2026-11-20): the previous pin, b12464 of
  # 2026-11-17, cannot load an `inkling2_loop` GGUF at all.
  'agent-model|ghcr.io/ggml-org/llama.cpp:server-cuda|sha256:26f89ebd3bf17a5ecf6caee62bdabfa55abea3058150879f6f07b1fc786baa2d'
  # 7246da also carries the calendar feed (SDLC #983, #1207): the collector
  # writes `feeds/calendar` itself, and the mail stream reports a successful
  # republish instead of only a refusal. The package path inside the image is
  # now `/usr/lib/data-plane`, the facade name having outlived the facade. The
  # f243233 build adds todo.txt-cli 2.14.0 and the `/usr/local/bin/todo`
  # wrapper (SDLC #1000). The d1ebfd1 build carries `lib/python/data_plane` at
  # `/usr/lib/data-plane/python`, the path the collector units name.
  # `sqlite3` is absent on purpose: the apt CLI and the image disagree about
  # libsqlite3, so the plane documents `python3 -m sqlite3` instead.
  'agent-runtime|built:images/agent-runtime/Containerfile|sha256:f8327490ec3c4050761a8eae99cfb0f01c7518482aa0509c33ae495359b3bf0d'
  # nanobot, the agent runtime both deployments run. Built here,
  # not mirrored: the pinned wheel and its tokenizer cache are baked in so the
  # sealed personal deployment never fetches at start. The digest is the
  # publish-images run for the Containerfile at that path; a rebuild prints a
  # new row.
  'nanobot|built:images/nanobot/Containerfile|sha256:8e6607d311a0f47c8da50ca7a42904e3b2e99947db91d93898bbde6bca26c92c'
  # The mail collector's provider half. Tuta serves no IMAP on purpose, so the far
  # side of the sync is TutaBridge: a local TLS IMAP server in front of Tuta's API,
  # and the only process that holds the account session. Mirrored, signed by our
  # key and pinned like every other application image. `latest` is unusable here:
  # Tuta raises the minimum client version it accepts (see hosts/server/runbook.md, "Collector sign-ins").
  'agent-tmail|docker.io/spartanz51/tutabridge:0.2.0-rc.2|sha256:044415d323d3c876c4275cc4cd0bdcbef303218bf5b1356b06aa31e0b6c92ba7'
  # The calendar's provider half: our own Tuta client (apps/tuta_calendar), built
  # and signed here because Tuta serves no CalDAV and no SDK of theirs ships. The
  # digest is the publish-images run for the Containerfile at that path.
  # The TinyFish MCP proxy (the search-key boundary). Built here; its digest is
  # the publish-images run for the Containerfile at that path.
  'tinyfish-proxy|built:apps/tinyfish_proxy/image/Containerfile|sha256:6bf0945bbdeb4009b108d762927bab41fdba3ae4dde8e666a3c82eaedbe0346c'
  'tuta-calendar|built:apps/tuta_calendar/image/Containerfile|sha256:3d59a4f8b4f53085eee7931fc021cb13e34cce547c8c67c7d2e715cf2a809920'
  # The agent-media MCP sidecar (SDLC #1266, T1): the process that will hold
  # the Immich API key and the Thundermail app password. Its Quadlet joins the local,
  # Immich and collector networks; the digest is the publish-images run for
  # the Containerfile at that path.
  'agent-media|built:apps/agent_media/image/Containerfile|sha256:442b207274b315465657a755066472238101f2c03d828ee3dbbe8a1274a57996'
  # The collector egress gate (apps/agent_egress): an allowlist proxy and its DNS
  # responder, the only two peers a browsing collector may reach. Built here
  # because the policy and the checks that enforce it are ours.
  'agent-egress|built:apps/agent_egress/image/Containerfile|sha256:f5060f127d6062f880e0f0a75297b08d36e713712ae974290f9268479acd8147'
  # The browsing collector's provider half: a real Waterfox from the maintainer's
  # OBS build, which is the only way to get a browser that speaks Firefox Sync.
  # Built and signed here because the artifact is pinned by version and hash in the
  # Containerfile rather than mirrored. The digest is the publish-images run for
  # that Containerfile; a rebuild prints a new row, and the Quadlet's `Image=` is
  # the other half and moves with it.
  'waterfox|built:apps/waterfox_ingest/image/Containerfile|sha256:f928fe45aa1145c5f0160859f255c064710231bdcbb1cfda864cdba31087b58e'
)

# app_image_ref NAME -> the only reference a Quadlet may contain.
app_image_ref() {
  local name=$1 upstream digest
  while IFS='|' read -r entry upst digest; do
    [[ -n $entry ]] || continue
    if [[ $entry == "$name" ]]; then
      printf '%s/%s@%s\n' "$app_repo" "$name" "$digest"
      return 0
    fi
  done < <(printf '%s\n' "${app_images[@]}")
  echo "quadlet-images: unknown application image: $name" >&2
  return 1
}

# app_image_upstream NAME -> the upstream reference and digest the mirror copies.
app_image_upstream() {
  local name=$1 entry upst digest
  while IFS='|' read -r entry upst digest; do
    [[ -n $entry ]] || continue
    if [[ $entry == "$name" ]]; then
      printf '%s\n' "$upst"
      return 0
    fi
  done < <(printf '%s\n' "${app_images[@]}")
  echo "quadlet-images: unknown application image: $name" >&2
  return 1
}

# app_image_digest NAME -> the digest, which the mirror must preserve.
app_image_digest() {
  local name=$1 entry upst digest
  while IFS='|' read -r entry upst digest; do
    [[ -n $entry ]] || continue
    if [[ $entry == "$name" ]]; then
      printf '%s\n' "$digest"
      return 0
    fi
  done < <(printf '%s\n' "${app_images[@]}")
  echo "quadlet-images: unknown application image: $name" >&2
  return 1
}

# app_image_source NAME -> the reference the mirror copies from: the upstream
# repository at the pinned digest, with no tag.
#
# skopeo refuses a reference that carries both a tag and a digest ("Docker
# references with both a tag and digest are currently not supported"), so the
# tag in the table stays documentation. The digest is the pin either way.
app_image_source() {
  local name=$1 upstream body
  upstream=$(app_image_upstream "$name") || return 1
  if [[ $upstream == built:* ]]; then
    echo "quadlet-images: $name is built from ${upstream#built:}, not copied from an upstream image" >&2
    return 1
  fi
  body=${upstream%@*}
  # Only the last path segment may hold a tag: a registry port is not one.
  case ${body##*/} in
    *:*) body=${body%:*} ;;
  esac
  printf 'docker://%s@%s\n' "$body" "$(app_image_digest "$name")"
}

# app_image_built NAME -> the Containerfile a built row names. Succeeds only for
# a built image, whose bytes are ours: there is no upstream digest for the mirror
# to preserve, and mirror-quadlet-images.sh must not try to copy it.
app_image_built() {
  local name=$1 upstream
  upstream=$(app_image_upstream "$name") || return 1
  [[ $upstream == built:* ]] || return 1
  printf '%s\n' "${upstream#built:}"
}

# app_image_names -> every name, one per line, in table order.
app_image_names() {
  local entry _upstream _digest
  while IFS='|' read -r entry _upstream _digest; do
    [[ -n $entry ]] || continue
    printf '%s\n' "$entry"
  done < <(printf '%s\n' "${app_images[@]}")
}

# app_image_matches REF -> true when REF is exactly this namespace's image at
# its pinned digest. Anything else is an unsigned or unpinned pull.
app_image_matches() {
  local ref=$1 name
  while IFS= read -r name; do
    if [[ $ref == "$(app_image_ref "$name")" ]]; then
      return 0
    fi
  done < <(app_image_names)
  return 1
}

# app_image_platform_digests -> read an OCI image index on stdin and print the
# digest of every manifest a host could select.
#
# containers/image verifies the platform manifest it copies, not the index
# digest, so these are the digests the mirror has to sign in addition to the
# index. Attestation manifests ("unknown/unknown") are never pulled as images
# and are skipped. A single-manifest image prints nothing.
app_image_platform_digests() {
  jq -r '.manifests[]?
    | select((.platform.os // "unknown") != "unknown"
        and (.platform.architecture // "unknown") != "unknown")
    | .digest'
}
