#!/usr/bin/env bash
# The application images this host runs (SDLC #708 T5; #1282 T10).
#
# Sourced by scripts/mirror-quadlet-images.sh and the application Quadlet suite under
# tests/core/app-quadlets-*.bats, whose register loops enumerate this table; never
# run on its own. The table is the only place an application's upstream version is
# decided.
#
# Every host-facing reference is `<repo>/<name>:latest`: the Quadlets run it with
# `AutoUpdate=registry` and the units that run podman themselves pass
# `--pull=always`, so a long-lived tag is always re-resolved, and the restore
# point for a bad update is the pre-update ZFS snapshot plus the digest
# `state-snapshot` recorded (hosts/server/runbook.md, "Roll back an app update").
# Nothing here is a digest: a digest cannot move, and moving is what an update is.
#
# No Unit may name an upstream registry: the runtime default-reject policy accepts
# an application image only when it is signed by the homelab cosign key and pushed
# under ghcr.io/smores56/homelab-platform. `mirror-quadlet-images.sh` copies each
# upstream image into that namespace by tag, so the bytes are upstream's and the
# signature is ours.
#
# name|upstream reference
#
# An `upstream reference` is either an upstream image reference, which
# `mirror-quadlet-images.sh` copies at the tag it names, or
# `built:<Containerfile>`, which names an image this repository builds and signs
# itself (.github/workflows/publish-images.yml).
#
# The upstream reference is the hold: the mirror copies exactly what a row names,
# so a version here is the only thing that stops an upstream release from reaching
# the host. A version whose reason is not evident from the tag itself -- a
# database format, a provider's minimum client -- says why in the comment above
# the row; the rest move on the mirror's daily schedule.
#
# shellcheck disable=SC2034  # sourced library: consumers use a subset

app_repo=ghcr.io/smores56/homelab-platform

app_images=(
  'immich-server|ghcr.io/immich-app/immich-server:v3.0.3'
  'immich-machine-learning|ghcr.io/immich-app/immich-machine-learning:v3.0.3'
  'immich-postgres|ghcr.io/immich-app/postgres:17-vectorchord0.4.3-pgvector0.8.1'
  'immich-valkey|docker.io/valkey/valkey:9'
  'opdshelf|docker.io/koalilla/opds-server@sha256:b82f94f72b41686fd9169a2269d65550f411a97dfa341a330df88b0bfab0af35'
  'syncthing|docker.io/syncthing/syncthing:2.1.7'
  # The music server (SDLC #835). The library is mounted read-only; the database
  # is a state dataset in the music restore unit, not a second one.
  'navidrome|docker.io/navidrome/navidrome:0.64.2'
  # The Restic plane's engine (SDLC #1234, T5). The drivers stay on the host
  # because they own the ZFS snapshots, the state journal and the deadlines;
  # only the restic binary rides this container, so a restic upgrade stops
  # being an OS rebuild and a reboot. The three restic units name the reference
  # once as `Environment=RESTIC_IMAGE=`, which is the consumer deploy.sh
  # accepts for this row.
  'restic|docker.io/restic/restic:0.19.1'
  # Agent deployments (SDLC #711). agent-model is the local inference server.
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
  # The mail collector's provider half. Tuta serves no IMAP on purpose, so the far
  # side of the sync is TutaBridge: a local TLS IMAP server in front of Tuta's API,
  # and the only process that holds the account session. Mirrored, signed by our
  # key like every other application image. `latest` is unusable here: Tuta
  # raises the minimum client version it accepts (see hosts/server/runbook.md,
  # "Collector sign-ins").
  'agent-tmail|docker.io/spartanz51/tutabridge:0.2.0-rc.2'
  # The calendar's provider half: our own Tuta client (apps/tuta_calendar), built
  # and signed here because Tuta serves no CalDAV and no SDK of theirs ships.
  # The TinyFish MCP proxy (the search-key boundary). Built here.
  'tinyfish-proxy|built:apps/tinyfish_proxy/image/Containerfile'
  'tuta-calendar|built:apps/tuta_calendar/image/Containerfile'
  # The agent-media MCP sidecar (SDLC #1266, T1): the process that will hold
  # the Immich API key and the Thundermail app password. Its Quadlet joins the local,
  # Immich and collector networks.
  'agent-media|built:apps/agent_media/image/Containerfile'
  # The collector egress gate (apps/agent_egress): an allowlist proxy and its DNS
  # responder, the only two peers a browsing collector may reach. Built here
  # because the policy and the checks that enforce it are ours.
  'agent-egress|built:apps/agent_egress/image/Containerfile'
  # The browsing collector's provider half: a real Waterfox from the maintainer's
  # OBS build, which is the only way to get a browser that speaks Firefox Sync.
  # Built and signed here because the artifact is pinned by version and hash in the
  # Containerfile rather than mirrored, so the image is ours to rebuild.
  'waterfox|built:apps/waterfox_ingest/image/Containerfile'
)

# app_image_upstream NAME -> the row's upstream reference, which is the hold the
# row keeps: an upstream tag, a digest, or `built:<Containerfile>`.
app_image_upstream() {
  local name=$1 entry _rest
  while IFS='|' read -r entry _rest; do
    [[ -n $entry ]] || continue
    if [[ $entry == "$name" ]]; then
      printf '%s\n' "$_rest"
      return 0
    fi
  done < <(printf '%s\n' "${app_images[@]}")
  echo "quadlet-images: unknown application image: $name" >&2
  return 1
}

# app_image_ref NAME -> the only reference a Quadlet or a unit may contain. The
# tag never moves in the unit; the registry's `latest` is what moves.
app_image_ref() {
  local name=$1
  app_image_upstream "$name" >/dev/null || return 1
  printf '%s/%s:latest\n' "$app_repo" "$name"
}

# app_image_source NAME -> the reference the mirror copies from: the upstream
# repository at the tag (or digest) the row keeps. An upstream that names
# neither gets `latest`, because a reference with no tag of its own resolves to
# the registry's default and saying so is clearer than relying on it.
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

# app_image_names -> every name, one per line, in table order.
app_image_names() {
  local entry _upstream
  while IFS='|' read -r entry _upstream; do
    [[ -n $entry ]] || continue
    printf '%s\n' "$entry"
  done < <(printf '%s\n' "${app_images[@]}")
}

# app_image_matches REF -> true when REF is exactly this namespace's image at
# `latest`. Anything else is another tag, a digest, or another registry, and the
# runtime policy accepts none of them.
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
