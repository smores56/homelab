#!/usr/bin/env bats
# bats file_tags=deploy
# The host drift refusal and the fresh plane: green, nothing written
# (§1a, §1).
#
# One file of the suite that was tests/deploy/platform.bats, split so bats can
# run the sections in parallel (a single file is one job); the fakes, the
# fixture, the drivers and the assertions are in platform-lib.bash.
#
#   bats tests/deploy/platform-gate.bats
load ../helpers
load ./platform-lib

setup_file() { pt_setup_file; }
setup() { pt_setup; }

# --- 1a. a host-local manager drop-in refuses the stage ----------------------
# The image ships none, and one carrying `Requires=` stops the tenant manager
# whenever the apps apply restarts the quota applier, which is how six applies
# reverted (#152). Nothing else inspects the host, so the gate does.
drifted_host() {
    install -d -m 0755 "$work/etc/user@972.service.d"
    printf '[Unit]\nRequires=smortress-apps-quota.service\n' \
        >"$work/etc/user@972.service.d/50-smortress-apps.conf"
    run_platform prepare --commit "$commit" --digests "$digests"
}

@test "a host manager drop-in refuses the deploy" {
    drifted_host
    assert_equal "$rc" 6
}

@test "the refusal names the file" {
    drifted_host
    assert_contains "$out" "user@972.service.d"
}

@test "the drift is journaled with its path" {
    drifted_host
    assert_matches "$(jq -c 'select(.event == "deploy-drift")' "$state_dir/journal.jsonl")" \
        'user@972\.service\.d'
}

@test "a drifted host is never queried for snapshots" {
    drifted_host
    assert_empty "$log/verify-calls"
}

@test "a drifted host stages nothing" {
    drifted_host
    assert_absent "$state_dir/pending.json"
}

# --- 1b. an /etc Quadlet that shadows the image's /usr/share unit ------------
# Quadlet reads /etc before /usr/share, and bootc keeps /etc across updates: a
# unit the image moved out of /etc stays there and shadows the image's copy. On
# 2026-11-29 that left agent-model dead on a green boot; nothing else compares
# the two trees, so prepare does.
shadowed_quadlet() {
    install -d -m 0755 "$DEPLOY_QUADLET_ETC" "$DEPLOY_QUADLET_IMAGE"
    printf '[Container]\nImage=example.invalid/one\n' \
        >"$DEPLOY_QUADLET_ETC/agent-model.container"
    printf '[Container]\nImage=example.invalid/one\n' \
        >"$DEPLOY_QUADLET_IMAGE/agent-model.container"
    run_platform prepare --commit "$commit" --digests "$digests"
}

@test "an /etc Quadlet that shadows the image's unit refuses the deploy" {
    shadowed_quadlet
    assert_equal "$rc" 6
}

@test "the shadow refusal names the file" {
    shadowed_quadlet
    assert_contains "$out" "agent-model.container"
}

@test "the shadow is journaled with its reason and path" {
    shadowed_quadlet
    assert_matches "$(jq -c 'select(.event == "deploy-drift" and .reason == "quadlet-shadow")' \
        "$state_dir/journal.jsonl")" 'agent-model\.container'
}

@test "a shadowed host is never queried for snapshots" {
    shadowed_quadlet
    assert_empty "$log/verify-calls"
}

@test "a drop-in directory for an image Quadlet is not a shadow" {
    install -d -m 0755 "$DEPLOY_QUADLET_ETC/agent-model.container.d" "$DEPLOY_QUADLET_IMAGE"
    printf '[Container]\nImage=example.invalid/one\n' \
        >"$DEPLOY_QUADLET_IMAGE/agent-model.container"
    printf '[Service]\n# host override\n' \
        >"$DEPLOY_QUADLET_ETC/agent-model.container.d/20-host.conf"
    fresh_plane
    assert_equal "$rc" 0
}

@test "an /etc Quadlet with no image copy is left alone" {
    install -d -m 0755 "$DEPLOY_QUADLET_ETC" "$DEPLOY_QUADLET_IMAGE"
    printf '[Container]\nImage=example.invalid/one\n' \
        >"$DEPLOY_QUADLET_ETC/only-host.container"
    fresh_plane
    assert_equal "$rc" 0
}

# --- 1. a fresh plane is green and writes nothing ----------------------------
fresh_plane() {
    run_platform prepare --commit "$commit" --digests "$digests"
}

@test "an entirely fresh plane passes the gate" {
    fresh_plane
    assert_equal "$rc" 0
}

@test "a fresh plane is not backed up again" {
    fresh_plane
    assert_empty "$log/backup-calls"
}

@test "the gate asks the local verifier once" {
    fresh_plane
    assert_equal "$(count_in "$log/verify-calls" '--local --json')" 1
}

@test "the green gate journals the per-unit backend" {
    fresh_plane
    assert_equal "$(journal_field gate-green '.units.photos')" ssd
}

@test "the green gate journals the digest" {
    fresh_plane
    assert_equal "$(journal_field gate-green '.digest')" "$digest_index"
}

@test "the green gate journals the commit" {
    fresh_plane
    assert_equal "$(journal_field gate-green '.commit')" "$commit"
}

@test "a green gate writes no hold" {
    fresh_plane
    assert_absent "$state_dir/held.json"
}

@test "the gate never stages, so it writes no pending record" {
    fresh_plane
    assert_absent "$state_dir/pending.json"
}

@test "a green gate notifies nothing" {
    fresh_plane
    assert_empty "$log/curl-urls"
}
