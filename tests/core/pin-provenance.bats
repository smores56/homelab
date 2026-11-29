#!/usr/bin/env bats
# bats file_tags=core
# The provenance check behind SDLC #1099: a pinned application image is only
# current when the commit it was built from is an ancestor of the tree and no
# change to that image's inputs has landed since. The import probe is the same
# assertion for agent-runtime, run with the consuming unit's own PYTHONPATH.
#
# These tests are offline: a fake `skopeo` serves the revision label and a fake
# `podman` answers the probe. The real registry run belongs to the publish
# pipeline (T3), where the network is part of the job.
#
#   bats tests/core/pin-provenance.bats
load ../helpers

readonly ns=ghcr.io/smores56/homelab-platform
readonly old_digest=sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
readonly other_digest=sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb

setup() {
    repo=$BATS_TEST_TMPDIR/repo
    calls=$BATS_TEST_TMPDIR/podman.calls
    mkdir -p "$repo/images/agent-runtime" "$repo/lib/python/data_plane" \
        "$repo/hosts/server/units/quadlet" "$repo/hosts/server/units/systemd"

    cat >"$repo/images/agent-runtime/Containerfile" <<'EOF'
FROM scratch
COPY lib/python/data_plane/ /usr/lib/data-plane/python/data_plane/
EOF
    printf 'one\n' >"$repo/lib/python/data_plane/x.py"
    printf 'Image=%s/agent-runtime@%s\nExec=-m data_plane.collectors.raw\nEnvironment="AGENT_COLLECT_ENV=--env PYTHONPATH=/usr/lib/data-plane/python:/usr/lib/data-plane"\n' \
        "$ns" "$old_digest" >"$repo/hosts/server/units/systemd/collect@.service"
    printf 'Image=%s/agent-runtime@%s\n' "$ns" "$old_digest" \
        >"$repo/hosts/server/units/quadlet/agent-local.container"

    git -C "$repo" init -q
    git -C "$repo" config user.email test@example.invalid
    git -C "$repo" config commit.gpgsign false
    git -C "$repo" config user.name test
    git -C "$repo" add -A
    git -C "$repo" commit -qm base
    base=$(git -C "$repo" rev-parse HEAD)
    printf 'two\n' >"$repo/lib/python/data_plane/x.py"
    git -C "$repo" commit -qam change
    head=$(git -C "$repo" rev-parse HEAD)

    cat >"$BATS_TEST_TMPDIR/table.sh" <<EOF
source "$repo_root/scripts/quadlet-images.sh"
app_images=('agent-runtime|built:images/agent-runtime/Containerfile|$old_digest')
EOF

    mkdir -p "$BATS_TEST_TMPDIR/bin"
    cat >"$BATS_TEST_TMPDIR/bin/skopeo" <<'EOF'
#!/usr/bin/env bash
set -u
case ${2:-} in
    --config)
        [[ -z ${FAKE_CONFIG_RC:-} ]] || exit "$FAKE_CONFIG_RC"
        label=${FAKE_REV:?}
        if [[ -n ${FAKE_NEW_DIGEST:-} && ${3:-} == *"$FAKE_NEW_DIGEST"* ]]; then
            label=${FAKE_NEW_REV:-$FAKE_REV}
        fi
        printf '{"config":{"Labels":{"org.opencontainers.image.revision":"%s"}}}\n' "$label"
        ;;
    --format)
        printf '%s\n' "${FAKE_NEW_DIGEST:?}"
        ;;
    *)
        [[ ${FAKE_SIG:-present} == present ]]
        ;;
esac
EOF
    cat >"$BATS_TEST_TMPDIR/bin/podman" <<'EOF'
#!/usr/bin/env bash
printf '%s\n' "$*" >>"${BATS_TEST_TMPDIR:?}/podman.calls"
if [[ ${1:-} == pull ]]; then exit "${FAKE_PULL_RC:-0}"; fi
exit "${FAKE_IMPORT_RC:-0}"
EOF
    chmod +x "$BATS_TEST_TMPDIR/bin/skopeo" "$BATS_TEST_TMPDIR/bin/podman"

    export BATS_TEST_TMPDIR
    export PATH="$BATS_TEST_TMPDIR/bin:$PATH"
    export PIN_REPO="$repo"
    export PIN_TABLE="$BATS_TEST_TMPDIR/table.sh"
    export PIN_UNITS="$repo/hosts/server/units"
    export PIN_CONTAINER=podman
    export FAKE_REV="$head"
    export FAKE_DIGEST="$other_digest"
    export FAKE_NEW_DIGEST="$other_digest"
    export FAKE_NEW_REV="$head"
    : >"$calls"
}

check() {
    run "$repo_root/scripts/check/pin-provenance.sh" --check --commit "$head" "$@"
}

@test "a pin built from HEAD is current" {
    check
    assert_success
    assert_output --partial "ok agent-runtime"
    assert_contains "$(cat "$calls")" "-e PYTHONPATH=/usr/lib/data-plane/python:/usr/lib/data-plane"
    assert_contains "$(cat "$calls")" "$ns/agent-runtime@$old_digest"
}

@test "a pin older than a change to its inputs is stale" {
    export FAKE_REV="$base"
    check
    assert_failure 1
    assert_output --partial "stale agent-runtime"
    assert_output --partial "lib/python/data_plane"
}

@test "a unit that repeats a different digest is stale" {
    printf 'Image=%s/agent-runtime@%s\n' "$ns" "$other_digest" \
        >"$repo/hosts/server/units/quadlet/agent-workspace.container"
    check
    assert_failure 1
    assert_output --partial "unit reference"
}

@test "an import the consuming unit's PYTHONPATH cannot satisfy is stale" {
    export FAKE_IMPORT_RC=1
    check
    assert_failure 1
    assert_output --partial "import failed"
}

@test "a registry failure is infrastructure, not staleness" {
    export FAKE_CONFIG_RC=1
    check
    assert_failure 2
}

@test "an unknown pinned revision is infrastructure, not staleness" {
    export FAKE_REV=deadbeefdeadbeefdeadbeefdeadbeefdeadbeef
    check
    assert_failure 2
    assert_output --partial "not in"
}

@test "a missing Containerfile is infrastructure, not a green pin" {
    rm "$repo/images/agent-runtime/Containerfile"
    check
    assert_failure 2
    assert_output --partial "no Containerfile"
}

@test "a missing unit tree is infrastructure, not a stale unit" {
    PIN_UNITS="$BATS_TEST_TMPDIR/nope" check
    assert_failure 2
    assert_output --partial "no unit tree"
}

@test "a multi-line COPY contributes its sources, not the continuation" {
    cat >"$repo/images/agent-runtime/Containerfile" <<'EOF'
FROM scratch
COPY lib/python/data_plane/__init__.py \
     lib/python/data_plane/x.py /usr/lib/data-plane/python/data_plane/
EOF
    printf '\n' >>"$repo/lib/python/data_plane/__init__.py"
    export FAKE_REV="$base"
    check
    assert_failure 1
    assert_output --partial "lib/python/data_plane/x.py"
    [[ $output != *'\'* ]]
}

@test "every distinct PYTHONPATH in the units is probed" {
    printf 'Image=%s/agent-runtime@%s\nExec=-m data_plane.collectors.stream\nEnvironment="X=--env PYTHONPATH=/usr/lib/data-plane/alt"\n' \
        "$ns" "$old_digest" >"$repo/hosts/server/units/systemd/other.service"
    check
    assert_success
    assert_equal "$(grep -c -- '-e PYTHONPATH=' "$calls")" 2
}

@test "offline checks only the copies and never the registry" {
    unset FAKE_REV
    check --offline
    assert_success
    assert_output --partial "offline"
    [[ ! -s $calls ]]
}

@test "offline still refuses a unit that disagrees with the table" {
    unset FAKE_REV
    printf 'Image=%s/agent-runtime@%s\n' "$ns" "$other_digest" \
        >"$repo/hosts/server/units/quadlet/agent-workspace.container"
    check --offline
    assert_failure 1
    assert_output --partial "unit reference"
}

@test "--write moves a stale pin in the table and every unit" {
    export FAKE_REV="$base"
    run "$repo_root/scripts/check/pin-provenance.sh" --write --commit "$head"
    assert_success
    assert_output --partial "pinned agent-runtime"
    assert_equal "$(grep -c -- "$other_digest" "$BATS_TEST_TMPDIR/table.sh")" 1
    assert_equal "$(grep -roF -- "$other_digest" "$repo/hosts/server/units" | wc -l)" 2
    assert_equal "$(grep -rlF -- "$old_digest" "$BATS_TEST_TMPDIR/table.sh" "$repo/hosts/server/units" | wc -l)" 0
}

@test "--write refuses an unsigned digest" {
    export FAKE_REV="$base"
    export FAKE_SIG=missing
    run "$repo_root/scripts/check/pin-provenance.sh" --write --commit "$head"
    assert_failure 2
    assert_output --partial "signature"
    assert_contains "$(cat "$BATS_TEST_TMPDIR/table.sh")" "$old_digest"
}

@test "--write refuses a build whose revision is not HEAD" {
    export FAKE_REV="$base"
    export FAKE_NEW_REV="$base"
    run "$repo_root/scripts/check/pin-provenance.sh" --write --commit "$head"
    assert_failure 2
    assert_output --partial "revision"
    assert_contains "$(cat "$BATS_TEST_TMPDIR/table.sh")" "$old_digest"
}

@test "--write is a no-op when the pin is current" {
    run "$repo_root/scripts/check/pin-provenance.sh" --write --commit "$head"
    assert_success
    assert_output --partial "current agent-runtime"
    assert_contains "$(cat "$BATS_TEST_TMPDIR/table.sh")" "$old_digest"
}
