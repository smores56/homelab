#!/usr/bin/env bats
# bats file_tags=image
# The SOPS drift comparison, and the mutations it must refuse (SDLC #1032,
# #1058).
#
# `infra/scripts/sops-policy.py` is canonical in this repository. `.sops.yaml` is its
# committed render, and the keyless `check --repo` covers every tracked
# ciphertext's recipient block. infra/scripts/check/sops-drift.sh owns both rules; no
# fetch, no dotfiles checkout, no identity.
#
# A comparison nobody has seen fail is a comparison that proves nothing, so each
# rule has a mutation here: the fixture is the policy, its render and one
# ciphertext, one thing is changed the way drift changes it, and the run must
# fail naming the rule that owned it.
#
#   bats infra/scripts/tests/sops-drift.bats
load ../../../tests/helpers

load ../../../tests/helpers-assert
checker=infra/scripts/check/sops-drift.sh

# fixture <dir>: a small git checkout the checker derives from its own location.
# It is a real repository because `sops-policy.py check` reads `git ls-files`.
fixture() {
    local dir=$1
    mkdir -p "$dir/infra/scripts/check" "$dir/secrets"
    cp infra/scripts/sops-policy.py "$dir/infra/scripts/"
    cp infra/scripts/check/sops-drift.sh infra/scripts/check/lib.sh "$dir/infra/scripts/check/"
    cp .sops.yaml "$dir/"
    cp secrets/boot.json "$dir/secrets/"
    git init -q "$dir"
    git -C "$dir" add infra/scripts/sops-policy.py infra/scripts/check/sops-drift.sh \
        .sops.yaml secrets/boot.json
    git -C "$dir" -c user.name=fixture -c user.email=fixture@example.invalid \
        commit -qm fixture
}

@test "the drift comparison passes on the tree as committed" {
    run bash "$checker"
    assert_success
    refute_output --partial 'FAIL'
    assert_output --partial 'checks, 0 problems'
    assert_output --partial 'the policy check accepts the ciphertext and config'
}

# The config in this checkout, not a fixture of it: whoever edits a recipient by
# hand fails here even before CI runs.
@test "the committed config is the render of the committed policy" {
    run bash -c 'python3 infra/scripts/sops-policy.py render --profile platform | diff -u .sops.yaml -'
    assert_success
}

# CI invokes it by path, so the mode is part of the contract.
@test "the drift checker is tracked as an executable" {
    run git ls-files -s "$checker"
    assert_output --partial '100755'
}

# An image ships /etc symlinks into /usr/share, which git stores as links and
# the tree does not hold the bytes of: the scan reads every tracked path, so a
# link it followed would fail the whole check on a file with no ciphertext in it.
@test "a tracked symlink is not read as a ciphertext" {
    dir=$BATS_TEST_TMPDIR/symlink-tree
    fixture "$dir"
    ln -s /usr/share/greetd/config.toml "$dir/rootfs-config.toml"
    git -C "$dir" add rootfs-config.toml
    git -C "$dir" -c user.name=fixture -c user.email=fixture@example.invalid \
        commit -qm fixture

    run python3 "$dir/infra/scripts/sops-policy.py" check --repo "$dir"
    assert_success
}

# The dependency runs one way: a human checkout may audit the machine, never
# the reverse. No dotfiles ref, URL or fetch may return here.
@test "the comparison fetches and pins nothing from dotfiles" {
    run grep -nE 'dotfiles_ref|smores56/dotfiles|git fetch' "$checker"
    assert_failure
}

# The recipient half is the policy's keyless check; a checker that only compared
# the config would miss a ciphertext no machine identity was added to.
@test "the comparison runs the keyless policy check" {
    run grep -q 'check --repo' "$checker"
    assert_success
}

# The comparison has to run in CI, so a job that does not run it is the drift
# this half of the task exists to prevent: green CI, nobody comparing.
@test "the CI check job runs both comparisons" {
    check_job() {
        awk '/^  check:/{found=1} found && /^  [a-z-]+:/ && !/^  check:/{exit} found' \
            .github/workflows/ci.yml
    }
    run check_job
    assert_success
    assert_output --partial 'infra/scripts/check/sops-drift.sh'
    assert_output --partial 'infra/scripts/check/lib-drift.sh'
}

@test "the drift comparison has a checked-in Pants suite target" {
    run grep -qF 'command="tests/bats-target.sh infra/scripts/tests/sops-drift.bats"' infra/BUILD
    assert_success
}

# mutation_fails <fragment> <command...>: copy the fixture, run <command>, and
# require the run to fail naming <fragment>. The command is the mutation: a write
# into the fixture, a removal.
mutation_fails() {
    local fragment=$1
    shift
    local dir=$BATS_TEST_TMPDIR/repo out
    rm -rf "$dir"
    fixture "$dir"
    (cd "$dir" && "$@")
    out=$(bash "$dir/infra/scripts/check/sops-drift.sh" 2>&1) && {
        printf 'the comparison passed a mutated tree; it was looking for %s\n%s\n' "$fragment" "$out" >&2
        return 1
    }
    assert_contains "$out" "$fragment"
}

# A recipient edited by hand is the failure this whole check exists for: that
# identity stops decrypting the next ciphertext, and only the host notices.
@test "a config with an edited recipient fails the comparison" {
    mutation_fails 'the committed config is the canonical render' \
        sed -i 's/^  - &yk3 .*/  - \&yk3 age1replaced/' .sops.yaml
}

@test "a config with an edited creation rule fails the comparison" {
    mutation_fails 'the committed config is the canonical render' \
        sed -i 's|^  - path_regex: .*|  - path_regex: ^secrets/.*$|' .sops.yaml
}

@test "a missing config fails the comparison" {
    mutation_fails 'the committed config is the canonical render' \
        rm -f .sops.yaml
}

# The config can be perfect while a ciphertext is keyed to the wrong identities:
# that file is unreadable after a boot, which is what the keyless check is for.
@test "a ciphertext with a rewritten recipient fails the comparison" {
    mutation_fails 'recipients are' \
        sed -i '0,/age1[0-9a-z]\{20,\}/s//age1replaced/' secrets/boot.json
}
