#!/usr/bin/env bats
# bats file_tags=core
# Every image reference is a row in infra/scripts/quadlet-images.sh: a third-party row
# names its exact upstream reference, a built row names this repository's signed
# `:latest`, and the Zot cache mirrors third-party pulls transparently (SDLC
# #1282; direct-app-images).
#
# One file of the suite that was tests/core/app-quadlets.bats, split so bats can
# run the sections as parallel files (a file is one job). The tables, the
# file-scope sources and every checker more than one section calls are in
# hosts/server/tests/app-quadlets-lib.bash; the checkers only this file uses stay here.
#
#   bats hosts/server/tests/app-quadlets-images.bats
load ../../../tests/helpers
load ../../../tests/helpers-register
load ./app-quadlets-lib

load ./app-quadlets-register-lib
load ./app-quadlets-list-lib
load ./app-quadlets-images-lib
setup_file() { aq_setup_file; }
setup() { aq_setup; }

quadlet_images() { # quadlet
  sed -n 's/^Image=//p' "$1"
}

# 1. Every application image is exactly a table row's runtime reference.
#    Third-party rows float on tags and `AutoUpdate=registry`, except mbx-cache,
#    whose upstream publishes no release tag and is deliberately pinned by
#    digest; an off-table digest is still refused as the retired pin shape.
declares_one_image() { # quadlet
  local images
  mapfile -t images < <(quadlet_images "$1")
  assert_equal "${#images[@]}" 1
}

runs_the_table_reference() { # quadlet
  # shellcheck source=/dev/null
  source infra/scripts/quadlet-images.sh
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
  source infra/scripts/quadlet-images.sh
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
    apps/materia/components/*/*.container apps/materia/components/*/*.service \
    hosts/server/units/systemd/*.service hosts/server/units/systemd/*.service.d/*.conf
  assert_success
  # The scan has to see both halves, or a green run proves nothing about the units.
  assert [ -n "$(grep -l '^Image=' hosts/server/units/quadlet/*.container apps/materia/components/*/*.container)" ]
  assert [ -n "$(grep -l '^Environment=[A-Z][A-Z0-9_]*_IMAGE=' hosts/server/units/systemd/*.service apps/materia/components/*/*.service)" ]
}

@test "an off-table digest-pinned image is refused by the same scan" {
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
  printf 'Environment=RESTICPROFILE_IMAGE=docker.io/creativeprojects/resticprofile:0.34.0\n' \
    >"$BATS_TEST_TMPDIR/off-table.service"
  printf 'Image=ghcr.io/smores56/homelab/navidrome:0.64.2\n' \
    >>"$BATS_TEST_TMPDIR/off-table.service"
  run table_refs "$BATS_TEST_TMPDIR/off-table.service"
  assert_failure
  assert_output --partial "docker.io/creativeprojects/resticprofile:0.34.0"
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

@test "the deliberate mbx-cache digest row is accepted" {
  local ref
  ref=$(sed -n 's/^Image=//p' apps/materia/components/build-cache/build-cache.container)
  assert_equal "$ref" \
    "ghcr.io/jdx/mbx-cache@sha256:752475a5f46a9f15c56b11c376b1a78907f5daaaf8d202cc5ccaf7f090ba81f7"
  run table_refs apps/materia/components/build-cache/build-cache.container
  assert_success
}

# 3. A built row names the Containerfile this repository builds and signs itself
#    (publish-images.yml); only the Containerfile has to exist.
builds_from_an_existing_containerfile() { # name
  # shellcheck source=/dev/null
  source infra/scripts/quadlet-images.sh
  local built
  built=$(app_image_built "$1") || return 1
  if [[ ! -f $built ]]; then
    printf 'missing Containerfile %s\n' "$built" >&2
    return 1
  fi
}

# 4. An upstream row's hold is an upstream reference, never a copy in our
#    namespace.
upstream_is_not_our_namespace() { # name
  # shellcheck source=/dev/null
  source infra/scripts/quadlet-images.sh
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
    continue
  fi
  registered "$_name hold is upstream" upstream_is_not_our_namespace "$_name"
done
unset _row _name _upstream _built

built_row_probe() {
  # shellcheck disable=SC2034  # the sourced helpers read this table
  app_images=("probe|built:apps/images/assistant/Containerfile")
}

@test "a built row names its Containerfile" {
  # shellcheck source=/dev/null
  source infra/scripts/quadlet-images.sh
  built_row_probe
  assert_equal "$(app_image_built probe)" apps/images/assistant/Containerfile
}

@test "a built row is referenced by our namespace at :latest" {
  # shellcheck source=/dev/null
  source infra/scripts/quadlet-images.sh
  built_row_probe
  assert_equal "$(app_image_ref probe)" "ghcr.io/smores56/homelab/probe:latest"
}

@test "an upstream row is referenced at its upstream reference" {
  # shellcheck source=/dev/null
  source infra/scripts/quadlet-images.sh
  assert_equal "$(app_image_ref immich-server)" \
    "ghcr.io/immich-app/immich-server:release"
  assert_equal "$(app_image_ref zot)" "ghcr.io/project-zot/zot:latest"
}

@test "an unknown name is an error, not an empty reference" {
  # shellcheck source=/dev/null
  source infra/scripts/quadlet-images.sh
  run app_image_ref no-such-image
  assert_failure
  run app_image_upstream no-such-image
  assert_failure
}

@test "the runtime image names repositories safe for git" {
    # git refuses a repository owned by another uid, and it compares uids -- a
    # shared group would not clear it. The capture reads restored mirrors whose
    # owner can differ, so the image says so once.
    grep -qF -- "git config --system --add safe.directory '*'" \
        apps/images/agent-runtime/Containerfile
}

@test "the runtime image's uv ARG defaults are install-ci-tools.sh" {
    # The image and the local gate run one uv version; a bump must move both.
    local var want got
    for var in VERSION SHA256; do
        got=$(sed -n "s/^ARG UV_${var}=//p" "$runtime_containerfile")
        want=$(sed -n "s/^UV_${var}=//p" infra/scripts/install-ci-tools.sh)
        assert_equal "$got" "$want"
    done
}

@test "the runtime image's github-backup ARG defaults are infra/lib/pins.env" {
    # SDLC #1240: publish-image.yml calls `docker build` with no --build-arg, so
    # the ARG defaults in the Containerfile are the only pin the published image
    # sees. That is a second copy of infra/lib/pins.env; this is what keeps the two
    # equal, and it fails on a missing ARG as well as a stale one.
    local var want got
    for var in VERSION URL SHA256; do
        got=$(sed -n "s/^ARG GITHUB_BACKUP_${var}=//p" "$runtime_containerfile")
        want=$(bash -c 'set -euo pipefail; source "$1"; printf "%s" "${!2}"' _ \
            infra/lib/pins.env "GITHUB_BACKUP_${var}")
        assert_equal "$got" "$want"
    done
}

@test "the assistant image's OpenCode ARG defaults are infra/lib/pins.env" {
    # The same no---build-arg rule as the runtime image: the Containerfile's
    # defaults are the only pin the published assistant sees.
    local var want got
    for var in VERSION SHA256; do
        got=$(sed -n "s/^ARG OPENCODE_${var}=//p" apps/images/assistant/Containerfile)
        want=$(bash -c 'set -euo pipefail; source "$1"; printf "%s" "${!2}"' _ \
            infra/lib/pins.env "OPENCODE_${var}")
        assert_equal "$got" "$want"
    done
}
