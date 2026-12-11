#!/usr/bin/env bats
# bats file_tags=core
# Every image reference is a row in scripts/quadlet-images.sh: a third-party row
# names its exact upstream reference, a built row names this repository's signed
# `:latest`, and the Zot cache mirrors third-party pulls transparently (SDLC
# #1282; direct-app-images).
#
# One file of the suite that was tests/core/app-quadlets.bats, split so bats can
# run the sections as parallel files (a file is one job). The tables, the
# file-scope sources and every checker more than one section calls are in
# tests/core/app-quadlets-lib.bash; the checkers only this file uses stay here.
#
#   bats tests/core/app-quadlets-images.bats
load ../helpers
load ./app-quadlets-lib

setup_file() { aq_setup_file; }
setup() { aq_setup; }

quadlet_images() { # quadlet
  sed -n 's/^Image=//p' "$1"
}

# 1. Every application image is exactly a table row's runtime reference, and the
#    tag is the one `AutoUpdate=registry` re-resolves. A digest here is the pin
#    this host retired: it cannot move, so a released image would never reach the
#    host without a commit.
declares_one_image() { # quadlet
  local images
  mapfile -t images < <(quadlet_images "$1")
  assert_equal "${#images[@]}" 1
}

runs_the_table_reference() { # quadlet
  # shellcheck source=/dev/null
  source scripts/quadlet-images.sh
  local images
  mapfile -t images < <(quadlet_images "$1")
  printf '%s\n' "${images[0]:-}" >&2
  app_image_matches "${images[0]:-}"
}

for _q in "${app_quadlets[@]}"; do
  registered "$_q declares one image" declares_one_image "$_q"
  registered "$_q runs its table reference" runs_the_table_reference "$_q"
done
unset _q

# 2. The rule across the whole host tree, not only the list above: every `Image=`
#    in the Quadlet directory and every `Environment=<NAME>_IMAGE=` in the system
#    units is exactly a table row's runtime reference.
#    `pattern.container` is in the directory and names a real table row too -- it
#    is the file a new application is copied from, so a placeholder that disagreed
#    with the table would be the template teaching the retired pin.
table_refs() { # <file>...
  # shellcheck source=/dev/null
  source scripts/quadlet-images.sh
  local file ref bad=0
  for file in "$@"; do
    while IFS= read -r ref; do
      if ! app_image_matches "$ref"; then
        printf '%s: %s\n' "$file" "$ref" >&2
        bad=1
      fi
    done < <(sed -n 's/^Image=//p; s/^Environment=[A-Z][A-Z0-9_]*_IMAGE=//p' "$file")
  done
  ((! bad))
}

@test "every Quadlet image and every unit image variable is in the table" {
  run table_refs hosts/server/units/quadlet/*.container \
    hosts/server/units/systemd/*.service hosts/server/units/systemd/*.service.d/*.conf
  assert_success
  # The scan has to see both halves, or a green run proves nothing about the units.
  assert [ -n "$(grep -l '^Image=' hosts/server/units/quadlet/*.container)" ]
  assert [ -n "$(grep -l '^Environment=[A-Z][A-Z0-9_]*_IMAGE=' hosts/server/units/systemd/*.service)" ]
}

@test "a digest-pinned image is refused by the same scan" {
  # The negative fixture: this is the shape the host ran before SDLC #1282, and a
  # scan that accepted it would pass on the tree it was written to forbid.
  printf '[Container]\nImage=ghcr.io/smores56/homelab/immich-server@sha256:%s\n' \
    "$(printf 'a%.0s' {1..64})" >"$BATS_TEST_TMPDIR/pinned.container"
  run table_refs "$BATS_TEST_TMPDIR/pinned.container"
  assert_failure
  assert_output --partial "immich-server@sha256"
}

@test "an off-table or version-tagged image is refused by the same scan" {
  # An off-table upstream is not the exact reference the policy accepts, and a
  # version tag here is the hold this host no longer keeps in a Quadlet.
  printf 'Environment=RESTIC_IMAGE=docker.io/restic/restic:0.19.1\n' \
    >"$BATS_TEST_TMPDIR/off-table.service"
  printf 'Image=ghcr.io/smores56/homelab/navidrome:0.64.2\n' \
    >>"$BATS_TEST_TMPDIR/off-table.service"
  run table_refs "$BATS_TEST_TMPDIR/off-table.service"
  assert_failure
  assert_output --partial "docker.io/restic/restic:0.19.1"
  assert_output --partial "navidrome:0.64.2"
}

@test "a third-party table reference and the infrastructure row are accepted" {
  printf 'Image=ghcr.io/immich-app/immich-server:release\n' \
    >"$BATS_TEST_TMPDIR/upstream.container"
  printf 'Image=ghcr.io/project-zot/zot:latest\n' \
    >>"$BATS_TEST_TMPDIR/upstream.container"
  run table_refs "$BATS_TEST_TMPDIR/upstream.container"
  assert_success
}

# 3. A built row names the Containerfile this repository builds and signs itself
#    (publish-images.yml). The bytes are ours, so there is no upstream image for
#    the mirror to copy -- only the Containerfile has to exist.
builds_from_an_existing_containerfile() { # name
  # shellcheck source=/dev/null
  source scripts/quadlet-images.sh
  local built
  built=$(app_image_built "$1") || return 1
  if [[ ! -f $built ]]; then
    printf 'missing Containerfile %s\n' "$built" >&2
    return 1
  fi
}

built_row_has_no_copyable_source() { # name
  # shellcheck source=/dev/null
  source scripts/quadlet-images.sh
  [[ $(app_image_source "$1" 2>/dev/null) == "" ]]
}

# 4. An upstream row's source is the reference the mirror copies: the row's own
#    hold, with `:latest` only when the row names no tag at all.
upstream_source_is_the_hold() { # name
  # shellcheck source=/dev/null
  source scripts/quadlet-images.sh
  local upstream want
  upstream=$(app_image_upstream "$1")
  # Independent of app_image_source: the row's own reference, with `:latest` only
  # when its last path segment names no tag and no digest.
  want=docker://$upstream
  if [[ ${upstream##*/} != *:* && ${upstream##*/} != *@* ]]; then
    want=$want:latest
  fi
  assert_equal "$(app_image_source "$1")" "$want"
}

# A hold that already named our namespace would make the mirror a no-op and the
# signature check meaningless.
upstream_is_not_our_namespace() { # name
  # shellcheck source=/dev/null
  source scripts/quadlet-images.sh
  local upstream
  upstream=$(app_image_upstream "$1")
  printf '%s\n' "$upstream" >&2
  [[ $upstream != "$app_repo/"* ]]
}

for _row in "${app_images[@]}"; do
  IFS='|' read -r _name _upstream <<<"$_row"
  if [[ -z $_name ]]; then
    continue
  fi
  if [[ $_upstream == built:* ]]; then
    _built=${_upstream#built:}
    registered "$_name builds from $_built" builds_from_an_existing_containerfile "$_name"
    registered "$_name built row has no copyable source" built_row_has_no_copyable_source "$_name"
    continue
  fi
  registered "$_name mirror copies its hold" upstream_source_is_the_hold "$_name"
  registered "$_name hold is upstream" upstream_is_not_our_namespace "$_name"
done
unset _row _name _upstream _built

# 5. The refusal is what protects a built row from the mirror: with a `built:`
#    upstream there is no repository to copy, so a source that silently stripped
#    the prefix would hand skopeo a name that cannot resolve.
built_row_probe() {
  # shellcheck disable=SC2034  # the sourced helpers read this table
  app_images=("probe|built:images/nanobot/Containerfile")
}

@test "a built row has no copyable source" {
  # shellcheck source=/dev/null
  source scripts/quadlet-images.sh
  built_row_probe
  run app_image_source probe
  assert_failure
}

@test "a built row names its Containerfile" {
  # shellcheck source=/dev/null
  source scripts/quadlet-images.sh
  built_row_probe
  assert_equal "$(app_image_built probe)" images/nanobot/Containerfile
}

@test "a built row is referenced by our namespace at :latest" {
  # shellcheck source=/dev/null
  source scripts/quadlet-images.sh
  built_row_probe
  assert_equal "$(app_image_ref probe)" "ghcr.io/smores56/homelab/probe:latest"
}

@test "an upstream row is referenced at its upstream reference" {
  # shellcheck source=/dev/null
  source scripts/quadlet-images.sh
  assert_equal "$(app_image_ref immich-server)" \
    "ghcr.io/immich-app/immich-server:release"
  assert_equal "$(app_image_ref zot)" "ghcr.io/project-zot/zot:latest"
}

@test "an untagged upstream row is copied at :latest" {
  # shellcheck source=/dev/null
  source scripts/quadlet-images.sh
  # shellcheck disable=SC2034  # the sourced helpers read this table
  app_images=("probe|docker.io/library/nginx")
  assert_equal "$(app_image_source probe)" "docker://docker.io/library/nginx:latest"
}

@test "an unknown name is an error, not an empty reference" {
  # shellcheck source=/dev/null
  source scripts/quadlet-images.sh
  run app_image_ref no-such-image
  assert_failure
  run app_image_upstream no-such-image
  assert_failure
}

@test "the runtime image names repositories safe for git" {
    # SDLC #1009: git refuses a repository owned by another uid, and it compares
    # uids -- a shared group would not clear it. The general deployment edits the
    # operator's bare repos under /srv/git, so the image says so once.
    grep -qF -- "git config --system --add safe.directory '*'" \
        images/agent-runtime/Containerfile
}

@test "the runtime image's github-backup ARG defaults are lib/pins.env" {
    # SDLC #1240: publish-image.yml calls `docker build` with no --build-arg, so
    # the ARG defaults in the Containerfile are the only pin the published image
    # sees. That is a second copy of lib/pins.env; this is what keeps the two
    # equal, and it fails on a missing ARG as well as a stale one.
    local var want got
    for var in VERSION URL SHA256; do
        got=$(sed -n "s/^ARG GITHUB_BACKUP_${var}=//p" "$runtime_containerfile")
        want=$(bash -c 'set -euo pipefail; source "$1"; printf "%s" "${!2}"' _ \
            lib/pins.env "GITHUB_BACKUP_${var}")
        assert_equal "$got" "$want"
    done
}

@test "the op ARG defaults are lib/pins.env in both agent images" {
    # The scoped 1Password CLI is the one external tool both agent images install:
    # the runtime image and the nanobot image. Neither publish path passes a build
    # argument, so equal defaults are the pin, and a bump that misses one image is
    # a suite failure rather than two releases that disagree.
    local containerfile var want got
    for containerfile in images/agent-runtime/Containerfile images/nanobot/Containerfile; do
        for var in VERSION SHA256; do
            got=$(sed -n "s/^ARG OP_${var}=//p" "$containerfile")
            want=$(bash -c 'set -euo pipefail; source "$1"; printf "%s" "${!2}"' _ \
                lib/pins.env "OP_${var}")
            assert_equal "$got" "$want"
        done
    done
}

@test "both agent images verify the op release checksum before installing" {
    local containerfile
    for containerfile in images/agent-runtime/Containerfile images/nanobot/Containerfile; do
        grep -qF -- 'echo "${OP_SHA256}  /tmp/op.zip" | sha256sum -c -' "$containerfile"
        grep -qF -- 'op_linux_amd64_v${OP_VERSION}.zip' "$containerfile"
        grep -qF -- '/usr/lib/1password/op --version' "$containerfile"
    done
}
