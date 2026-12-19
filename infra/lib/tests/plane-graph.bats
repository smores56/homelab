#!/usr/bin/env bats
# bats file_tags=image
# The plane's references, and the mutations they must refuse (SDLC #1173).
#
# lib-drift proves each unit exists once and composes from its host's facts. This
# proves the units point at things that exist: an OnFailure target the image
# ships, a helper the build installs, a timer the image enables, and a secret
# path a documented step produces.
#
# The class is the one no other gate sees. On 2026-12-01 the edge named
# OnFailure=deploy-page@%n.service and the image shipped no such unit, so a
# failed nightly switch paged nobody for as long as it stood; both checkers
# grepped the string, and systemd-analyze verify exits 0 on a dangling target.
#
#   bats infra/lib/tests/plane-graph.bats
load ../../../tests/helpers

load ../../../tests/helpers-assert
checker=infra/scripts/check/plane-graph.sh

# fixture <dir>: what the checker reads -- the plane's templates, facts and
# renderer, both Containerfiles, the decrypt manifest and the edge's path table
# and runbook.
fixture() {
    local dir=$1
    mkdir -p "$dir/infra/lib" "$dir/infra/scripts/check" "$dir/hosts/server/rootfs/usr/share/homelab" "$dir/hosts/edge"
    cp -a infra/lib/systemd infra/lib/hosts.d "$dir/infra/lib/"
    cp "$checker" infra/scripts/check/lib.sh "$dir/infra/scripts/check/"
    cp hosts/server/Containerfile "$dir/hosts/server/"
    cp hosts/edge/Containerfile "$dir/hosts/edge/"
    cp hosts/server/rootfs/usr/share/homelab/secrets.manifest \
        "$dir/hosts/server/rootfs/usr/share/homelab/"
    cp hosts/edge/unit-paths.tsv hosts/edge/runbook.md "$dir/hosts/edge/"
}

@test "the plane graph passes on the tree as committed" {
    run bash "$checker"
    assert_success
    refute_output --partial 'FAIL'
    assert_output --partial 'checks, 0 problems'
}

@test "the graph checker is tracked as an executable" {
    run git ls-files -s "$checker"
    assert_output --partial '100755'
}

# mutation_fails <fragment> <command...>: copy the fixture, run <command>, and
# require the run to fail naming <fragment>.
mutation_fails() {
    local fragment=$1
    shift
    local dir=$BATS_TEST_TMPDIR/repo out
    rm -rf "$dir"
    fixture "$dir"
    (cd "$dir" && "$@")
    out=$(bash "$dir/infra/scripts/check/plane-graph.sh" 2>&1) && {
        printf 'the graph passed a mutated tree; it was looking for %s\n%s\n' "$fragment" "$out" >&2
        return 1
    }
    assert_contains "$out" "$fragment"
}

# The defect that opened this work: a failure hook that lands on nothing.
@test "a failure hook with no shipped target fails the graph" {
    mutation_fails 'does not ship' \
        rm 'infra/lib/systemd/units/deploy-page@.service.in'
}

@test "a helper the image does not install fails the graph" {
    mutation_fails 'installs no such helper' \
        sed -i 's|/usr/libexec/boot-counter|/usr/libexec/nothing|g' hosts/edge/Containerfile
}

@test "a timer the image never enables fails the graph" {
    mutation_fails 'never enables it' \
        sed -i 's|image-update.timer|nothing.timer|' hosts/edge/Containerfile
}

@test "a staged secret the runbook no longer names fails the graph" {
    mutation_fails 'has a producer' \
        sed -i '/notifications.yaml/d' hosts/edge/runbook.md
}

@test "a decrypted secret with no manifest entry fails the graph" {
    mutation_fails 'has a producer' \
        sed -i '/^notifications.yaml/d' hosts/server/rootfs/usr/share/homelab/secrets.manifest
}
