#!/usr/bin/env bats
# bats file_tags=deploy
# A manager that never answers is given up on (§9n).
#
# One file of the suite that was tests/deploy/apps.sh, split so bats can run the
# sections in parallel (a single file is one job). The fakes, the published
# commits, the fixture, the drivers and the assertions are in apps-lib.bash.
#
#   bats tests/deploy/apps-manager-dead.bats
load ../helpers
load ./apps-lib

setup_file() { apps_setup_file; }
setup() { apps_setup; }
# --- 9n. a manager that never answers is given up on ------------------------
# The retry is for a manager that is starting, which takes seconds. A manager
# that is dead answers instantly and forever, so the count alone is 180 attempts
# per call; one that hangs to its cap on every attempt is hours. The window is
# what bounds both, and it opens at the first transport failure, not at the call.
user_ctl_through_a_dead_manager() {
    fixture
    run_apply "$c_v1"
    same "$rc" 0 "the two-app revision applies"
    set_secrets "$secrets_v1b"
    export APPS_CTL_RETRIES=20 APPS_CTL_RETRY_WINDOW=2
    export FAKE_SYSTEMCTL_TRANSPORT='restart alpha.service'
    run_apply "$c_v2"
    unset FAKE_SYSTEMCTL_TRANSPORT APPS_CTL_RETRY_WINDOW
    assert_tenant_transport "a dead manager is given up on over the tenant route"
}

@test "a dead manager is given up on inside the window" {
    user_ctl_through_a_dead_manager
    # Two call sites reach the manager -- the apply's restart and the revert's --
    # so the count a count-only loop would make is 2 x APPS_CTL_RETRIES. Inside a
    # two-second window at `sleep 1` each site stops at three, four with jitter.
    assert [ "$(grep -c 'user restart alpha.service' "$log/actions")" -le 8 ]
}

@test "the give-up names the manager unit" {
    user_ctl_through_a_dead_manager
    assert grep -qF 'user@1001' <<<"$out"
}

@test "the give-up is a failure, not a success" {
    user_ctl_through_a_dead_manager
    assert [ "$rc" -ne 0 ]
}

# The journal is how an operator reading the host afterwards sees a manager that
# stopped answering, and it is written once per run: the apply and the revert it
# sets off both give up, and a line per call site would be a second report of one
# dead manager.
@test "the exhausted window is journaled once, naming the manager" {
    user_ctl_through_a_dead_manager
    assert_equal "$(journal_events apps-transport-exhausted)" 1
    assert_equal "$(journal_field apps-transport-exhausted '.unit')" 'user@1001.service'
    assert_equal "$(journal_field apps-transport-exhausted '.window')" 2
}

# One page for one dead manager: the transport journals, and the apply path's own
# `deploy_notify fail` is the only thing that pages.
@test "the exhausted window pages the deploy check exactly once" {
    user_ctl_through_a_dead_manager
    assert_equal "$(grep -cxF -- "$ping_url/fail" "$log/notify-urls")" 1
}
