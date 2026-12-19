#!/usr/bin/env bats
# bats file_tags=image
# The infra/lib/ drift comparison, and the mutations it must refuse (SDLC #1024).
#
# Design #1011 asks for one copy per contract and a CI comparison that fails on
# drift. infra/scripts/check/lib-drift.sh is that comparison: one copy of each shared
# artifact, no host tree keeping its own, every host wiring infra/lib/, the per-host
# halves composing, and nothing naming a retired path.
#
# A comparison nobody has seen fail is a comparison that proves nothing, so every
# rule has at least one mutation here: the fixture is a copy of the tree the
# checker reads, one thing is reverted the way a merge would revert it, and the
# run must fail naming the rule that owned it.
#
#   bats infra/lib/tests/lib-drift.bats
load ../../../tests/helpers

load ../../../tests/helpers-assert
checker=infra/scripts/check/lib-drift.sh

# fixture <dir>: the tree the checker derives from its own location, which is
# infra/lib/ (the artifacts and their halves), the three host trees it holds copies
# against, and the Containerfiles that state which lib files each host installs.
fixture() {
    local dir=$1
    mkdir -p "$dir/infra/lib" "$dir/infra/scripts/check" "$dir/hosts/server" "$dir/hosts/edge" "$dir/hosts/laptop" "$dir/hosts/tang"
    cp -r infra/lib/. "$dir/infra/lib/"
    cp infra/scripts/check/lib-drift.sh infra/scripts/check/lib.sh "$dir/infra/scripts/check/"
    cp hosts/server/Containerfile "$dir/hosts/server/"
    cp hosts/edge/Containerfile "$dir/hosts/edge/"
    cp hosts/laptop/Containerfile "$dir/hosts/laptop/"
    cp hosts/tang/Containerfile "$dir/hosts/tang/"
    mkdir -p "$dir/hosts/server/rootfs/etc" "$dir/hosts/edge/rootfs/etc" \
        "$dir/hosts/laptop/rootfs/etc" "$dir/hosts/tang/rootfs/etc"
}

@test "the drift comparison passes on the tree as committed" {
    run bash "$checker"
    assert_success
    refute_output --partial 'FAIL'
    # The summary is the line a reader looks for, and 0 problems is the pass.
    assert_output --partial 'checks, 0 problems'
}

# CI invokes it by path, so the mode is part of the contract.
@test "the drift checker is tracked as an executable" {
    run git ls-files -s "$checker"
    assert_output --partial '100755'
}

# The artifacts themselves, not just the checker: `git grep` names only infra/lib/ for
# the two files whose copies were byte-identical, and the Containerfiles that
# copy them. A second copy anywhere is the drift this task removes.
@test "the shared artifacts are found only in infra/lib/" {
    run git grep -l 'BEGIN PUBLIC KEY' -- '*cosign.pub'
    assert_success
    assert_output --partial 'infra/lib/containers/cosign.pub'
    refute_output --partial 'hosts/server/cosign.pub'
    refute_output --partial 'hosts/laptop/cosign.pub'

    run git ls-files '*20-sops-env' '*10-human-gate' '*11-agent-socket' '*policy.d/*' \
        '*containers/registries.d/*'
    assert_success
    # Every path is under infra/lib/: one copy of each artifact, and the per-host
    # differences are the tables beside them.
    refute_output --regexp '^hosts/'
}

@test "the drift comparison selects its own suite" {
    run sh tests/tags.sh infra/lib/containers/policy.d/server.json
    assert_output --partial 'infra/lib/tests/lib-drift.bats'
}

# mutation_fails <fragment> <command...>: copy the fixture, run <command>, and
# require the run to fail naming <fragment>. The command is the mutation: a write
# into the fixture, a chmod, a removal.
mutation_fails() {
    local fragment=$1
    shift
    local dir=$BATS_TEST_TMPDIR/repo out
    rm -rf "$dir"
    fixture "$dir"
    (cd "$dir" && "$@")
    out=$(bash "$dir/infra/scripts/check/lib-drift.sh" 2>&1) && {
        printf 'the comparison passed a mutated tree; it was looking for %s\n%s\n' "$fragment" "$out" >&2
        return 1
    }
    assert_contains "$out" "$fragment"
}

# A host tree that grows its copy back is how the second version of every one of
# these artifacts appeared. The copy is mutated relative to infra/lib/ as well as extra,
# which is the shape drift actually takes.
@test "a second copy of the key in a host tree fails the comparison" {
    mutation_fails 'one copy of the cosign public key' \
        bash -c 'printf "not the key\n" >hosts/server/cosign.pub'
}

# A task worktree lives inside the checkout (the repository's convention), and it
# is a second checkout of this history, not a second copy of a contract: reading
# it would fail every branch from the tree it was cut from.
@test "a worktree inside the checkout is not a second copy" {
    dir=$BATS_TEST_TMPDIR/worktree
    rm -rf "$dir"
    fixture "$dir"
    mkdir -p "$dir/.worktrees/ghost/lib/containers"
    cp infra/lib/containers/cosign.pub "$dir/.worktrees/ghost/lib/containers/"
    printf 'still reads bootc/lib/ here\n' >"$dir/.worktrees/ghost/notes.md"
    run bash "$dir/infra/scripts/check/lib-drift.sh"
    assert_success
    assert_output --partial 'checks, 0 problems'
}

@test "a second copy of the sudoers drop-in fails the comparison" {
    mutation_fails 'one copy of the sops env drop-in' \
        bash -c 'mkdir -p hosts/server/rootfs/etc/sudoers.d && cp infra/lib/sudoers/20-sops-env hosts/server/rootfs/etc/sudoers.d/'
}

@test "a policy in a host rootfs fails the comparison" {
    mutation_fails 'holds no copy of etc/containers/policy.json' \
        bash -c 'mkdir -p hosts/laptop/rootfs/etc/containers && cp infra/lib/containers/policy.json hosts/laptop/rootfs/etc/containers/'
}

@test "a registries.d entry in a host rootfs fails the comparison" {
    mutation_fails 'holds no copy of etc/containers/registries.d' \
        bash -c 'mkdir -p hosts/server/rootfs/etc/containers/registries.d && cp infra/lib/containers/registries.d/ghcr.io-homelab.yaml hosts/server/rootfs/etc/containers/registries.d/'
}

# The wiring is the half a host can quietly stop doing: drop the COPY and the
# image builds from whatever the tree still happens to contain.
@test "a Containerfile that stops copying infra/lib/ fails the comparison" {
    mutation_fails 'installs its infra/lib/ files' \
        sed -i 's|^COPY infra/lib/containers/policy.d/laptop.json |COPY nothing-here |' hosts/laptop/Containerfile
}

@test "a host that installs the server-only agent-socket keep fails the comparison" {
    mutation_fails 'installs no agent-socket keep' \
        sed -i 's|^COPY infra/lib/sudoers/10-human-gate |COPY infra/lib/sudoers/11-agent-socket |' hosts/laptop/Containerfile
}

# The policy is contract plus table, so a table that no longer merges cleanly is
# a policy that trusts a whole transport -- the rule that shadows the global
# reject for every registry reference.
@test "a registry table that trusts a whole transport fails the comparison" {
    mutation_fails 'trusts no repository transport-wide' \
        bash -c 'jq ". + {\"\": [{\"type\": \"insecureAcceptAnything\"}]}" infra/lib/containers/policy.d/server.json >t && mv t infra/lib/containers/policy.d/server.json'
}

@test "a table whose key path nothing installs still composes, and the image check owns it" {
    # The comparison proves the halves compose; what a key path must be is the
    # image's own assertion (hosts/server/check/access.sh), so this mutation is
    # accepted here rather than silently duplicated as a second rule.
    local dir=$BATS_TEST_TMPDIR/repo
    rm -rf "$dir"
    fixture "$dir"
    (cd "$dir" && jq '.["ghcr.io/smores56/homelab"][0].keyPath = "/etc/pki/containers/elsewhere.pub"' \
        infra/lib/containers/policy.d/server.json >t && mv t infra/lib/containers/policy.d/server.json)
    run bash "$dir/infra/scripts/check/lib-drift.sh"
    assert_success
}

# The greenboot split: one program, and what a host asserts is that host's file.
@test "a host name in the shared greenboot check fails the comparison" {
    mutation_fails 'carries no host' \
        sed -i 's|^set -uo pipefail|# smortress\nset -uo pipefail|' infra/lib/greenboot/required.d/10-health.sh
}

@test "a second assertion file in one host's directory fails the comparison" {
    mutation_fails 'assertions are one file' \
        bash -c 'cp infra/lib/greenboot/assertions.d/edge/10-health.sh infra/lib/greenboot/assertions.d/server/20-extra.sh'
}

@test "an assertion file without assertions() fails the comparison" {
    mutation_fails 'define assertions()' \
        sed -i 's|^assertions() {|assertions_gone() {|' infra/lib/greenboot/assertions.d/edge/10-health.sh
}

@test "a greenboot check that is not executable fails the comparison" {
    mutation_fails 'ships executable' \
        chmod 0644 infra/lib/greenboot/required.d/10-health.sh
}

# The retired paths: a reader of a file that no longer exists fails on a booted
# host, not in review.
@test "a file that still names a retired path fails the comparison" {
    mutation_fails 'nothing names the retired path bootc/lib/' \
        bash -c 'mkdir -p scripts && printf "source bootc/lib/deploy.sh\n" >infra/scripts/stale.sh'
}

@test "a file that still names the retired greenboot check fails the comparison" {
    mutation_fails 'nothing names the retired path 10-smortress-health.sh' \
        bash -c 'printf "test -x /etc/greenboot/check/required.d/10-smortress-health.sh\n" >infra/scripts/stale.sh'
}

# The plane is one authored body per role. A host tree that holds a rendered unit
# again is the second body this work removes, and the checker names the role
# rather than the path so the failure says what was re-authored.
@test "a host that keeps a rendered plane unit fails the comparison" {
    mutation_fails 'no host keeps a copy of boot-rw.service' \
        bash -c 'mkdir -p hosts/server/units/systemd && cp infra/lib/systemd/units/boot-rw.service.in hosts/server/units/systemd/boot-rw.service'
}

# A host name inside a template is the drift the facts file exists to prevent:
# the difference would be unfindable from the host's own data.
@test "a template that names a host fails the comparison" {
    mutation_fails 'the plane templates carry no host' \
        sed -i 's|^Description=Mount /boot writable for the boot counter and greenboot|Description=Mount /boot writable on smortress|' infra/lib/systemd/units/boot-rw.service.in
}

# A host that stops declaring a plane silently stops rendering one, and nothing
# downstream would notice: the image would ship without a page unit at all.
@test "a host whose facts stop declaring the plane fails the comparison" {
    mutation_fails 'edge runs the plane' \
        sed -i '/^PLANE=1/d' infra/lib/hosts.d/edge.env
}

# And a host whose facts have stopped supplying a value fails at the render,
# naming the host rather than shipping a unit with a placeholder in it.
@test "a facts file that stops supplying a value fails the comparison" {
    mutation_fails 'infra/lib/systemd renders server' \
        sed -i '/^PLANE_ONCALENDAR=/d' infra/lib/hosts.d/server.env
}

@test "a Containerfile that stops rendering the plane fails the comparison" {
    mutation_fails 'infra/lib/systemd/render-units.py' \
        sed -i 's|^COPY infra/lib/systemd/render-units.py |COPY nothing-here |' hosts/edge/Containerfile
}
