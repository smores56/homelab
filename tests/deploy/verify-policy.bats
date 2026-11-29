#!/usr/bin/env bats
# bats file_tags=deploy
# The host's table, and the outcomes that are not verdicts: the 120 s cache, a
# rate-limited API, the request deadline, a cache the run cannot write, each
# policy row proved by changing it, the usage errors, and the apps path that
# never touches the registry (SDLC #798 T2; #1025).
#
# One file of the suite that was tests/deploy/verify.bats, split so bats can run
# the sections in parallel (a single file is one job); the fake GitHub API and
# registry, the fixture and the shared drivers are in verify-lib.bash. The
# verdicts are tests/deploy/verify.bats; the drain is
# tests/deploy/verify-drain*.bats.
#
#   bats tests/deploy/verify-policy.bats
#
# The program carries no host, repository or image name -- scripts/check/lib-drift.sh
# fails the tree if one appears -- so every row the verifier reads is proved here
# by changing it: a table the repository does not ship still decides the run,
# which is what makes the rows data rather than a branch the next host would have
# to edit. tests/deploy/edge-verify.bats proves the edge's table end to end.
load ../helpers
load ./verify-lib

setup_file() { verify_setup_file; }
setup() { verify_setup; }
teardown() { verify_teardown; }

# --- the cache ---------------------------------------------------------------
# Two runs over one world: the first cold, the second answered from the cache.
# `first` is the number of tip and compare requests the cold run made.
cached_run() {
    scenario .
    seed_verified_state "$deployed" >/dev/null
    : >"$requests"
    run_verify homelab-platform "$commit"
    first_rc=$rc
    first=$(grep -cE '/git/ref/|/compare/' "$requests" || true)
    run_verify homelab-platform "$commit"
    again_rc=$rc
}

@test "the first run verifies against the API" {
    cached_run
    assert_equal "$first_rc" 0
}

@test "the first run asks for the tip and the compare" {
    cached_run
    assert_equal "$first" 2
}

@test "the second run verifies too" {
    cached_run
    assert_equal "$again_rc" 0
}

@test "a cache hit issues no HTTP request" {
    cached_run
    assert_equal "$(grep -cE '/git/ref/|/compare/' "$requests" || true)" "$first"
}

@test "the cache lives in the state tree" {
    cached_run
    assert [ -s "$state_dir/cache.json" ]
}

# --- infrastructure failures are not verdicts -------------------------------
@test "a rate-limited API is an infrastructure failure" {
    gated '.github_status = 403'
    assert_equal "$rc" 4
}

@test "an exhausted budget is named rate-limited" {
    gated '.github_status = 403'
    json_is "$out" .reason rate-limited
}

@test "an HTTP 429 is an infrastructure failure" {
    gated '.github_status = 429'
    assert_equal "$rc" 4
}

stalled() {
    scenario '.stall = true | .stall_seconds = 5'
    seed_verified_state "$deployed" >/dev/null
    run_verify homelab-platform "$commit" 1
}

@test "a stalled server hits the request deadline" {
    stalled
    assert_equal "$rc" 4
}

@test "the deadline is named timeout" {
    stalled
    json_is "$out" .reason timeout
}

# A cache the verifier cannot write is an infrastructure failure, not a verdict.
unwritable_cache() {
    scenario .
    seed_verified_state "$deployed" >/dev/null
    chmod 0500 "$state_dir" || fail "cannot make the state tree read-only"
    run_verify homelab-platform "$commit"
    chmod 0700 "$state_dir"
}

@test "an unwritable cache is an infrastructure failure" {
    unwritable_cache
    assert_equal "$rc" 4
}

@test "an unwritable cache is named" {
    unwritable_cache
    json_is "$out" .reason cache-unwritable
}

# --- the policy table is the only statement of this host's inputs --------------
# The program carries no host, repository or image name -- scripts/check/lib-drift.sh
# fails the tree if one appears -- so every row it reads is proved here by changing
# it: a table the repository does not ship still decides the run, which is what
# makes the rows data rather than a branch the next host would have to edit. These
# are the rows the two hosts differ on; tests/deploy/edge-verify.bats proves the
# edge's table end to end.
policy_run() { # <jq-filter> <repo> <commit>: one run under a table written here
    jq "$1" "$policy" >"$work/policy.json"
    rc=0
    out=$(DEPLOY_STATE_DIR="$state_dir" DEPLOY_VERIFY_POLICY="$work/policy.json" \
        DEPLOY_GITHUB_API="$base" DEPLOY_REGISTRY="$base" \
        python3 "$verify" --repo "$2" --commit "$3" 2>"$work/verify.err") || rc=$?
}

verifiable() {
    scenario .
    seed_verified_state "$deployed" >/dev/null
    : >"$requests"
}

@test "the image repository is the table's, not the program's" {
    verifiable
    policy_run '.images["homelab-platform"] = "example.test/other"' homelab-platform "$commit"
    assert_equal "$rc" 0
    assert_equal "$(count_in "$requests" "/v2/example.test/other/manifests/$tag")" 1
}

@test "a table with no cache window leaves no cache file" {
    verifiable
    policy_run '.api_cache_ttl = 0' homelab-platform "$commit"
    assert_equal "$rc" 0
    assert [ ! -e "$state_dir/cache.json" ]
}

@test "an absent artifact is the verdict the table names" {
    scenario '.tag.found = false'
    seed_verified_state "$deployed" >/dev/null
    policy_run '.missing_artifact = {"kind": "infrastructure", "reason": "no-artifact"}' \
        homelab-platform "$commit"
    assert_equal "$rc" 4
    json_is "$out" .verdict infra-failure
    json_is "$out" .reason no-artifact
}

@test "a repository outside the table is a usage error" {
    verifiable
    policy_run '.repos = ["homelab-apps"] | .images = {}' homelab-platform "$commit"
    assert_equal "$rc" 2
}

# The table is read before a single check runs, and a table that contradicts
# itself stops there: a verifier that ran on half a policy would answer with
# another host's allowlist or resolve the other host's image.
@test "a table that names an image for a repository it does not deploy is refused" {
    verifiable
    policy_run '.repos = ["homelab-apps"]' homelab-platform "$commit"
    assert_equal "$rc" 1
    assert_contains "$(cat "$work/verify.err")" \
        'images names repositories this host does not deploy'
}

# A named table that is absent is an error, never a fallback to the installed one:
# a suite that pointed this at the wrong table would otherwise prove the other
# host and read as a pass.
@test "a policy table the run names but that is not there is refused" {
    rc=0
    out=$(DEPLOY_STATE_DIR="$state_dir" DEPLOY_VERIFY_POLICY="$work/no-such-policy.json" \
        python3 "$verify" --repo homelab-platform --commit "$commit" 2>"$work/verify.err") || rc=$?
    assert_equal "$rc" 1
    assert_contains "$(cat "$work/verify.err")" 'DEPLOY_VERIFY_POLICY names no file'
}

# --- usage --------------------------------------------------------------------
@test "a short commit is a usage error" {
    run_verify homelab-platform 0123456789abcdef
    assert_equal "$rc" 2
}

@test "a repository outside the allowlist is a usage error" {
    run_verify other-repo "$commit"
    assert_equal "$rc" 2
}

# --- apps: no registry, no digests -------------------------------------------
apps_verified() {
    scenario .
    seed_verified_state "$deployed" "$deployed" >/dev/null
    : >"$requests"
    cache_clear
    run_verify homelab-apps "$commit"
}

@test "an ahead apps commit is verified" {
    apps_verified
    assert_equal "$rc" 0
}

@test "an apps deploy carries no digest" {
    apps_verified
    json_is "$out" .digests null
}

@test "an apps deploy never touches the registry" {
    apps_verified
    assert_equal "$(count_in "$requests" '/v2/')" 0
}
