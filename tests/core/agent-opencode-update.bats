#!/usr/bin/env bats
# bats file_tags=core
# The OpenCode volume updater (SDLC: agent sandbox, agent-opencode-updates).
#
# The mounted /opt/opencode volume, not the image, is the running tree. The
# updater seeds it from the checksum-pinned bootstrap, stages an official
# release in scratch, verifies `opencode --version`, and only then renames the
# current tree to last-good. These tests drive the real scripts against a fake
# bootstrap and a file:// release, so the success, bad-version, failure and
# entrypoint-fallback paths are exercised without a network or a container.
#
#   bats tests/core/agent-opencode-update.bats
load ../helpers

update_script=$repo_root/images/agent-opencode/update.sh
entrypoint=$repo_root/images/agent-opencode/entrypoint.sh

setup() {
    volume=$BATS_TEST_TMPDIR/volume
    bootstrap=$BATS_TEST_TMPDIR/bootstrap
    releases=$BATS_TEST_TMPDIR/releases
    release_json_file=$BATS_TEST_TMPDIR/release.json
    password_file=$BATS_TEST_TMPDIR/password
    mkdir -p "$volume" "$bootstrap" "$releases"
    write_binary "$bootstrap/bin/opencode" v2.5.0
    printf 'test-password\n' >"$password_file"
}

# write_binary <path> <version>: the smallest thing that answers --version the
# way the release asset does. The updater never needs a real OpenCode binary.
write_binary() { # path version
    mkdir -p "$(dirname "$1")"
    cat >"$1" <<EOF
#!/bin/sh
printf 'opencode %s\\n' '$2'
EOF
    chmod 0755 "$1"
}

tree_version() { # tree
    "$1/bin/opencode" --version
}

write_release_json() { # tag [digest]
    if [ -n "${2:-}" ]; then
        jq -n --arg tag "$1" --arg digest "sha256:$2" \
            '{tag_name: $tag, assets: [{name: "opencode-linux-x64.tar.gz", digest: $digest}]}' \
            >"$release_json_file"
    else
        jq -n --arg tag "$1" '{tag_name: $tag, assets: []}' >"$release_json_file"
    fi
}

# make_release <tag> <binary version> [missing]
# Builds the asset under releases/<tag>/ from a tar whose root is `opencode`,
# the shape the Containerfile also extracts. `missing` writes only the API
# response, so the download fails with a URL that does not exist.
make_release() { # tag version [missing]
    mkdir -p "$releases/$1"
    if [ "${3:-}" = missing ]; then
        write_release_json "$1"
        return 0
    fi
    build=$BATS_TEST_TMPDIR/build-${1//[^A-Za-z0-9]/_}
    write_binary "$build/opencode" "$2"
    tar -czf "$releases/$1/opencode-linux-x64.tar.gz" -C "$build" opencode
    digest=$(sha256sum "$releases/$1/opencode-linux-x64.tar.gz" | awk '{print $1}')
    write_release_json "$1" "$digest"
}

run_update() { # [disabled]
    run env \
        OPENCODE_VOLUME="$volume" \
        OPENCODE_BOOTSTRAP="$bootstrap" \
        OPENCODE_RELEASE_API="file://$release_json_file" \
        OPENCODE_RELEASE_BASE="file://$releases" \
        OPENCODE_UPDATE_DISABLE="${1:-false}" \
        sh "$update_script"
}

seed_volume() {
    run_update true
}

@test "the first start seeds the volume from the image bootstrap" {
    seed_volume
    assert_success
    assert_output --partial "seeding current from the image bootstrap"
    assert_equal "$(readlink "$volume/running")" current
    assert_equal "$(tree_version "$volume/current")" "opencode v2.5.0"
    assert [ ! -e "$volume/last-good" ]
}

@test "a verified release becomes current and the old tree is last-good" {
    seed_volume
    assert_success
    mkdir -p "$volume/current/cache/opencode"
    printf 'plugin\n' >"$volume/current/cache/opencode/marker"
    make_release v9.9.9 v9.9.9

    run_update
    assert_success
    assert_output --partial "installed OpenCode 9.9.9"
    assert_equal "$(tree_version "$volume/current")" "opencode v9.9.9"
    assert_equal "$(tree_version "$volume/last-good")" "opencode v2.5.0"
    assert_equal "$(readlink "$volume/running")" current
    # The plugin cache moves with the tree, so last-good keeps the plugin set
    # that ran with the previous binary.
    assert [ -f "$volume/current/cache/opencode/marker" ]
    assert [ -f "$volume/last-good/cache/opencode/marker" ]
    assert_equal "$(cat "$volume/state/version")" 9.9.9
    assert [ ! -e "$volume/scratch" ]
}

@test "a release whose binary answers the wrong version is refused" {
    seed_volume
    assert_success
    make_release v9.9.9 v9.9.8

    run_update
    assert_failure
    assert_output --partial "expected 9.9.9"
    assert_equal "$(tree_version "$volume/current")" "opencode v2.5.0"
    assert [ ! -e "$volume/last-good" ]
    # A failed update leaves no half-tree in scratch for the next start to see.
    assert [ ! -e "$volume/scratch" ]
}

@test "a failed download keeps the previous tree current" {
    seed_volume
    assert_success
    make_release v9.9.9 v9.9.9 missing

    run_update
    assert_failure
    assert_output --partial "download failed"
    assert_equal "$(tree_version "$volume/current")" "opencode v2.5.0"
    assert [ ! -e "$volume/last-good" ]
}

@test "a current missing after an interrupted swap is restored from last-good" {
    write_binary "$volume/last-good/bin/opencode" v2.5.0
    # The state an interrupted swap leaves: the old current was already renamed
    # to last-good and the new tree never reached current.
    ln -s current "$volume/running"

    run_update true
    assert_success
    assert_output --partial "promoting last-good"
    assert_equal "$(tree_version "$volume/current")" "opencode v2.5.0"
    assert_equal "$(readlink "$volume/running")" current
    assert [ ! -e "$volume/last-good" ]
}

@test "the server starts from last-good when the startup update fails" {
    write_binary "$volume/last-good/bin/opencode" v2.5.0
    ln -s current "$volume/running"

    run env \
        OPENCODE_VOLUME="$volume" \
        OPENCODE_BOOTSTRAP="$bootstrap" \
        OPENCODE_UPDATE_BIN=/bin/false \
        OPENCODE_SERVER_PASSWORD_FILE="$password_file" \
        sh "$entrypoint" serve

    assert_success
    assert_output --partial "startup update failed"
    assert_output --partial "opencode v2.5.0"
}

@test "the server starts current when the startup update fails" {
    write_binary "$volume/current/bin/opencode" v3.1.4
    ln -s current "$volume/running"

    run env \
        OPENCODE_VOLUME="$volume" \
        OPENCODE_BOOTSTRAP="$bootstrap" \
        OPENCODE_UPDATE_BIN=/bin/false \
        OPENCODE_SERVER_PASSWORD_FILE="$password_file" \
        sh "$entrypoint" serve

    assert_success
    assert_output --partial "startup update failed"
    assert_output --partial "opencode v3.1.4"
}
