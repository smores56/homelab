#!/usr/bin/env bats
# bats file_tags=deploy
# The verifier's verdicts: the state record it reads, the tip and descendancy it
# is held to, the bootstrap it never infers, the revision label, the tag, the
# refreshed token and the denylist (SDLC #798 T2; #1025).
#
# One file of the suite that was tests/deploy/verify.bats, split so bats can run
# the sections in parallel (a single file is one job); the fake GitHub API and
# registry, the fixture and the shared drivers are in verify-lib.bash. The
# host's table, its non-verdict outcomes, the usage errors and the apps path are
# tests/deploy/verify-policy.bats; the drain is tests/deploy/verify-drain*.bats.
#
#   bats tests/deploy/verify.bats
#
# The program is the one both hosts install (lib/python/deploy/verify.py); what these
# sections prove is the decision it reaches on one world at a time. Each check is
# its own test with its own state directory and its own server under
# $BATS_TEST_TMPDIR, and the fixture a check needs is rebuilt by a helper named
# for it.
load ../helpers
load ./verify-lib

setup_file() { verify_setup_file; }
setup() { verify_setup; }
teardown() { verify_teardown; }

# --- the state helpers T2 adds ----------------------------------------------
record_platform() {
    state_record_verified homelab-platform "$deployed" "$index_digest" "$manifest_digest" ||
        fail "state_record_verified failed"
}

@test "state_record_verified writes the record" {
    run state_record_verified homelab-platform "$deployed" "$index_digest" "$manifest_digest"
    assert_success
}

@test "deployed_commit reads the platform commit" {
    record_platform
    assert_equal "$(deployed_commit homelab-platform)" "$deployed"
}

@test "state_record_verified keeps the index digest" {
    record_platform
    assert_equal "$(state_field repos.homelab-platform.indexDigest)" "$index_digest"
}

@test "state_record_verified keeps the manifest digest" {
    record_platform
    assert_equal "$(state_field repos.homelab-platform.manifestDigest)" "$manifest_digest"
}

@test "state_record_verified journals before it writes" {
    record_platform
    assert_equal "$(journal_field state-verified '.commit')" "$deployed"
}

@test "a second repository keeps the first one's entry" {
    record_platform
    state_record_verified homelab-apps "$deployed" || fail "state_record_verified writes an apps record"
    assert_equal "$(state_field repos.homelab-platform.commit)" "$deployed"
}

# state.json has three writers and four readers, so a writer must not rebuild the
# document from a fixed field list: a top-level key another writer owns has to
# survive the round trip.
@test "state_record_verified keeps an unknown top-level key" {
    record_platform
    jq -c '.future = {added: "by-a-newer-writer"}' "$state_dir/state.json" |
        atomic_write "$state_dir/state.json"
    state_record_verified homelab-platform "$deployed" "$index_digest" "$manifest_digest" ||
        fail "state_record_verified rewrote the record around the unknown key"
    assert_equal "$(state_field 'future.added' 2>/dev/null)" by-a-newer-writer
}

@test "state_record_verified refuses an unknown repository" {
    run state_record_verified nonesuch "$deployed"
    assert_failure
}

# --- tip, descendancy and the accept path -----------------------------------
@test "a commit that is not the tip is rejected" {
    gated '.tip["homelab-platform"] = "89abcdef0123456789abcdef0123456789abcdef"'
    assert_equal "$rc" 3
}

@test "the rejection is a verdict" {
    gated '.tip["homelab-platform"] = "89abcdef0123456789abcdef0123456789abcdef"'
    json_is "$out" .verdict rejected
}

@test "a non-tip commit names the tip" {
    gated '.tip["homelab-platform"] = "89abcdef0123456789abcdef0123456789abcdef"'
    json_is "$out" .reason tip-mismatch
}

@test "a commit behind the deployed one is rejected" {
    gated '.compare = "behind"'
    assert_equal "$rc" 3
}

@test "the behind status is its own reason" {
    gated '.compare = "behind"'
    json_is "$out" .reason behind
}

@test "a diverged commit is rejected" {
    gated '.compare = "diverged"'
    assert_equal "$rc" 3
}

@test "the diverged status is its own reason" {
    gated '.compare = "diverged"'
    json_is "$out" .reason diverged
}

@test "an unknown compare status is rejected" {
    gated '.compare = "weird"'
    assert_equal "$rc" 3
}

@test "an unknown status is its own reason" {
    gated '.compare = "weird"'
    json_is "$out" .reason descendancy-unknown
}

accepted() {
    scenario .
    seed_verified_state "$deployed" >/dev/null
    : >"$requests"
    run_verify homelab-platform "$commit"
}

@test "an ahead commit on the tip is verified" {
    accepted
    assert_equal "$rc" 0
}

@test "the accept path prints a verdict" {
    accepted
    json_is "$out" .verdict verified
}

@test "the accept path records the descendancy" {
    accepted
    json_is "$out" .descendancy ahead
}

@test "the index digest is recorded" {
    accepted
    json_is "$out" .digests.index "$index_digest"
}

@test "the amd64 manifest digest is recorded" {
    accepted
    json_is "$out" .digests.manifest "$manifest_digest"
}

@test "the compare is asked for the deployed commit...the proposed one" {
    accepted
    assert_equal "$(count_in "$requests" "/compare/$deployed\.\.\.$commit")" 1
}

@test "the tag is resolved by commit prefix" {
    accepted
    assert_equal "$(count_in "$requests" "/manifests/$tag")" 1
}

@test "an index is followed to the amd64 manifest" {
    accepted
    assert_equal "$(count_in "$requests" "/manifests/$manifest_digest")" 1
}

@test "the arm64 manifest is never fetched" {
    accepted
    assert_equal "$(count_in "$requests" "/manifests/$arm64_digest")" 0
}

@test "the config blob is read for the label" {
    accepted
    assert_equal "$(count_in "$requests" "/blobs/$config_digest")" 1
}

# --- bootstrap is never inferred --------------------------------------------
@test "a host with no state requires bootstrap" {
    rm -f "$state_dir/state.json"
    scenario .
    run_verify homelab-platform "$commit"
    assert_equal "$rc" 3
}

@test "no deployed commit is a bootstrap-required rejection" {
    rm -f "$state_dir/state.json"
    scenario .
    run_verify homelab-platform "$commit"
    json_is "$out" .reason bootstrap-required
}

@test "a repository with no deployable commit requires bootstrap" {
    printf '{"schema":1,"repos":{"homelab-platform":{}},"apps":{}}\n' |
        atomic_write "$state_dir/state.json"
    scenario .
    run_verify homelab-platform "$commit"
    json_is "$out" .reason bootstrap-required
}

# --- the revision label -----------------------------------------------------
@test "an image whose revision label is another commit is rejected" {
    gated '.tag.label = "89abcdef0123456789abcdef0123456789abcdef"'
    assert_equal "$rc" 3
}

@test "a mismatched revision label is its own reason" {
    gated '.tag.label = "89abcdef0123456789abcdef0123456789abcdef"'
    json_is "$out" .reason revision-mismatch
}

@test "an image with no revision label is rejected" {
    gated '.tag.label = null'
    assert_equal "$rc" 3
}

@test "a missing revision label is its own reason" {
    gated '.tag.label = null'
    json_is "$out" .reason label-missing
}

# --- the tag ------------------------------------------------------------------
# Most main commits carry no image: the publish workflow only runs for
# image-bearing paths. That is not a failure, so it gets its own exit and is
# neither denylisted nor paged.
@test "a commit with no published image is not deployable" {
    gated '.tag.found = false'
    assert_equal "$rc" 5
}

@test "a missing tag has its own verdict" {
    gated '.tag.found = false'
    json_is "$out" .verdict not-deployable
}

@test "a missing tag is its own reason" {
    gated '.tag.found = false'
    json_is "$out" .reason tag-missing
}

# A tag that is a plain amd64 manifest records both forms as that one digest.
@test "a single-manifest tag is verified" {
    gated '.tag.index = false'
    assert_equal "$rc" 0
}

@test "a plain manifest's index form is its digest" {
    gated '.tag.index = false'
    json_is "$out" .digests.index "$manifest_digest"
}

@test "a plain manifest's manifest form is its digest" {
    gated '.tag.index = false'
    json_is "$out" .digests.manifest "$manifest_digest"
}

# An anonymous token that the registry stops honouring is refreshed once: a retry
# loop here would spend the same budget as an unbounded one.
expired_token() {
    scenario '.registry_401 = true'
    seed_verified_state "$deployed" >/dev/null
    : >"$requests"
    run_verify homelab-platform "$commit"
}

@test "an expired anonymous token is refreshed and the run continues" {
    expired_token
    assert_equal "$rc" 0
}

@test "the token is fetched again after a 401" {
    expired_token
    assert_equal "$(count_in "$requests" '^/token')" 2
}

@test "the manifest is retried exactly once" {
    expired_token
    assert_equal "$(count_in "$requests" "/manifests/$tag")" 2
}

# --- the denylist ------------------------------------------------------------
denied() { # <kind> <value> <message>
    scenario .
    seed_verified_state "$deployed" >/dev/null
    denylist_add "$1" "$2" "$3"
    : >"$requests"
    run_verify homelab-platform "$commit"
}

@test "a denylisted index digest is rejected" {
    denied digest "$index_digest" 'failed the boot gate'
    assert_equal "$rc" 3
}

@test "the denied digest is its own reason" {
    denied digest "$index_digest" 'failed the boot gate'
    json_is "$out" .reason denylisted
}

@test "a denied digest is refused before its config is fetched" {
    denied digest "$index_digest" 'failed the boot gate'
    assert_equal "$(count_in "$requests" '/blobs/')" 0
}

@test "a denylisted amd64 manifest digest is rejected" {
    denied digest "$manifest_digest" 'failed the boot gate'
    assert_equal "$rc" 3
}

@test "either digest form is denied" {
    denied digest "$manifest_digest" 'failed the boot gate'
    json_is "$out" .reason denylisted
}

@test "a denylisted commit is rejected" {
    denied commit "$commit" 'denied by the gate'
    assert_equal "$rc" 3
}

@test "the denied commit is its own reason" {
    denied commit "$commit" 'denied by the gate'
    json_is "$out" .reason denylisted
}
