#!/usr/bin/env bash
# The images this host runs (SDLC #708 T5; #1282 T10; direct-app-images).
#
# Sourced by scripts/mirror-quadlet-images.sh (while the old mirror remains for
# rollback) and the application Quadlet suite under tests/core/app-quadlets-*.bats,
# whose register loops enumerate this table; never run on its own. The table is
# the only place an image reference is decided.
#
# A row is `name|reference`: either the exact upstream reference the host runs, or
# `built:<Containerfile>` for an image this repository builds and signs. A built
# row's runtime reference is `ghcr.io/smores56/homelab/<name>:latest`.
#
# The third-party rows run unsigned from upstream through the local Zot cache.
# The runtime policy accepts each exact upstream repository individually, and the
# cache is transparent with the primary registry as its fallback. A version tag
# here is the hold: it is the one thing that stops an upstream release from
# reaching the host. A hold whose reason is not evident from the tag itself -- a
# database format, a provider's minimum client -- says why in the comment above
# the row; the rest float.
#
# Every host-facing reference floats on a tag: Quadlets use
# `AutoUpdate=registry` and the units that run podman themselves pass
# `--pull=always`, so a long-lived tag is always re-resolved. The restore point
# for a bad update is the pre-update ZFS snapshot plus the digest
# `state-snapshot` recorded (hosts/server/runbook.md, "Roll back an app update").
#
# shellcheck disable=SC2034  # sourced library: consumers use a subset

app_repo=ghcr.io/smores56/homelab

# name|upstream reference
app_images=(
  # The Immich release moves together: server and machine learning use the
  # upstream `release` tag, and the database image follows Immich's own
  # compatibility table. The old v3.0.3 tags stay published for the live
  # cutover's rollback.
  'immich-server|ghcr.io/immich-app/immich-server:release'
  'immich-machine-learning|ghcr.io/immich-app/immich-machine-learning:release'
  # The Postgres tag is the hold: the extension set is the database format, and
  # the current Immich release requires vchord 1.5.0.
  'immich-postgres|ghcr.io/immich-app/postgres:17-vectorchord1.5.0'
  'immich-valkey|docker.io/valkey/valkey:latest'
  'opdshelf|docker.io/koalilla/opds-server:latest'
  'syncthing|docker.io/syncthing/syncthing:latest'
  # The music server (SDLC #835). The library is mounted read-only; the database
  # is a state dataset in the music restore unit, not a second one.
  'navidrome|docker.io/navidrome/navidrome:latest'
  # The Restic plane's engine (SDLC #1234, T5). The drivers stay on the host
  # because they own the ZFS snapshots, the state journal and the deadlines;
  # only the restic binary rides this container, so a restic upgrade stops
  # being an OS rebuild and a reboot. The three restic units name the reference
  # once as `Environment=RESTIC_IMAGE=`, which is the consumer deploy.sh
  # accepts for this row.
  'restic|docker.io/restic/restic:latest'
  # Agent deployments (SDLC #711). agent-model is the local inference server;
  # `server-cuda` is the upstream moving tag for the CUDA server build.
  # agent-runtime is Hermes with this repository's collector and proxy
  # code baked in: those programs used to ride the bootc image and be
  # bind-mounted in, which made an agent change an OS rebuild and a reboot.
  # b12602 is the first build carrying the merged Inkling 2 loop architecture
  # (llama.cpp PR #32694, merged 2026-11-20): the previous pin, b12464 of
  # 2026-11-17, cannot load an `inkling2_loop` GGUF at all.
  'agent-model|ghcr.io/ggml-org/llama.cpp:server-cuda'
  # 7246da also carries the calendar feed (SDLC #983, #1207): the collector
  # writes `feeds/calendar` itself, and the mail stream reports a successful
  # republish instead of only a refusal. The package path inside the image is
  # now `/usr/lib/data-plane`, the facade name having outlived the facade. The
  # f243233 build adds todo.txt-cli 2.14.0 and the `/usr/local/bin/todo`
  # wrapper (SDLC #1000). The d1ebfd1 build carries `lib/python/data_plane` at
  # `/usr/lib/data-plane/python`, the path the collector units name.
  # `sqlite3` is absent on purpose: the apt CLI and the image disagree about
  # libsqlite3, so the plane documents `python3 -m sqlite3` instead.
  'agent-runtime|built:images/agent-runtime/Containerfile'
  # nanobot, the agent runtime both deployments run. Built here,
  # not mirrored: the pinned wheel and its tokenizer cache are baked in so the
  # sealed personal deployment never fetches at start.
  'nanobot|built:images/nanobot/Containerfile'
  # The TinyFish MCP proxy (the search-key boundary). Built here.
  'tinyfish-proxy|built:apps/tinyfish_proxy/image/Containerfile'
  # The agent-media MCP sidecar (SDLC #1266, T1): the process that will hold
  # the Immich API key and the Thundermail app password. Its Quadlet joins the local,
  # Immich and collector networks.
  'agent-media|built:apps/agent_media/image/Containerfile'
  # The collector egress gate (apps/agent_egress): an allowlist proxy, the only
  # peer a browsing collector may reach. Built here because the policy and the
  # checks that enforce it are ours.
  'agent-egress|built:apps/agent_egress/image/Containerfile'
  # The disposable browser agents drive (hosts/server/units/quadlet/browser.container):
  # upstream headless Chromium with a CDP socket, through the Zot cache like
  # every other third-party row.
  'browser|docker.io/chromedp/headless-shell:latest'
)

# Infrastructure is a host service, not an application: it has its own row so
# every check reads the same reference, while the application loops never treat
# it as a workload.
infra_images=(
  'zot|ghcr.io/project-zot/zot:latest'
)

# image_rows -> every table row, application first.
image_rows() {
  printf '%s\n' "${app_images[@]}" "${infra_images[@]}"
}

# app_image_upstream NAME -> the row's upstream reference: an exact upstream
# image reference, or `built:<Containerfile>` for an image this repository
# builds and signs.
app_image_upstream() {
  local name=$1 entry _rest
  while IFS='|' read -r entry _rest; do
    [[ -n $entry ]] || continue
    if [[ $entry == "$name" ]]; then
      printf '%s\n' "$_rest"
      return 0
    fi
  done < <(image_rows)
  echo "quadlet-images: unknown application image: $name" >&2
  return 1
}

# app_image_ref NAME -> the only reference a Quadlet or a unit may contain. An
# upstream row names its exact upstream reference; a built row names this
# repository's `:latest`, which the publish workflow moves.
app_image_ref() {
  local name=$1 upstream
  upstream=$(app_image_upstream "$name") || return 1
  if [[ $upstream == built:* ]]; then
    printf '%s/%s:latest\n' "$app_repo" "$name"
    return 0
  fi
  printf '%s\n' "$upstream"
}

# app_image_source NAME -> the reference the old mirror copies from: the upstream
# repository at the tag (or digest) the row keeps. An upstream that names neither
# gets `latest`, because a reference with no tag of its own resolves to the
# registry's default and saying so is clearer than relying on it.
app_image_source() {
  local name=$1 upstream last
  upstream=$(app_image_upstream "$name") || return 1
  if [[ $upstream == built:* ]]; then
    echo "quadlet-images: $name is built from ${upstream#built:}, not copied from an upstream image" >&2
    return 1
  fi
  # Only the last path segment may hold a tag or a digest: a registry port is not
  # one, and an upstream that names neither resolves to `latest` anyway.
  last=${upstream##*/}
  if [[ $last != *:* && $last != *@* ]]; then
    upstream=$upstream:latest
  fi
  printf 'docker://%s\n' "$upstream"
}

# app_image_built NAME -> the Containerfile a built row names. Succeeds only for
# a built image, whose bytes are ours: there is no upstream image for the mirror
# to copy, and publish-images.yml builds and signs it.
app_image_built() {
  local name=$1 upstream
  upstream=$(app_image_upstream "$name") || return 1
  [[ $upstream == built:* ]] || return 1
  printf '%s\n' "${upstream#built:}"
}

# app_image_names -> every application name, one per line, in table order.
app_image_names() {
  local entry _upstream
  while IFS='|' read -r entry _upstream; do
    [[ -n $entry ]] || continue
    printf '%s\n' "$entry"
  done < <(printf '%s\n' "${app_images[@]}")
}

# image_names -> every name, applications and infrastructure, in table order.
image_names() {
  local entry _upstream
  while IFS='|' read -r entry _upstream; do
    [[ -n $entry ]] || continue
    printf '%s\n' "$entry"
  done < <(image_rows)
}

# app_image_matches REF -> true when REF is exactly a row's runtime reference.
# Anything else is another tag, a digest, or an off-table registry, and the
# runtime policy accepts none of them.
app_image_matches() {
  local ref=$1 name
  while IFS= read -r name; do
    if [[ $ref == "$(app_image_ref "$name")" ]]; then
      return 0
    fi
  done < <(image_names)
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
