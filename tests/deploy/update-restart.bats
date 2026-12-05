#!/usr/bin/env bats
# bats file_tags=deploy
# What the update window recorded about its restart (SDLC #1334, T2). A soft
# reboot keeps the kernel, so the journal's boot id does not change and the unit
# asking for the restart is killed before it can report anything: the next run's
# boot id and systemd's soft-reboot count are the whole evidence. This is that
# comparison, and the three answers it may give -- soft, full, or nothing
# restarted -- plus the one it must never give: a guess.
#
#   bats tests/deploy/update-restart.bats
load ../helpers

recorder=$repo_root/scripts/update-restart.sh

setup() {
	state=$BATS_TEST_TMPDIR/state
	boot=$BATS_TEST_TMPDIR/boot_id
	bin=$BATS_TEST_TMPDIR/bin
	mkdir -p "$state" "$bin"
	printf 'boot-a\n' >"$boot"
	printf '%s\n' '#!/bin/sh' 'printf "%s\n" "${SOFT:-0}"' >"$bin/systemctl"
	chmod +x "$bin/systemctl"
	today=$(date -u +%F)
	soft_count=0
}

run_recorder() {
	run env UPDATE_RESTART_STATE="$state" UPDATE_RESTART_BOOT_ID="$boot" \
		UPDATE_RESTART_SYSTEMCTL="$bin/systemctl" SOFT="$soft_count" "$recorder"
}

@test "the first run records the boot it saw and labels nothing" {
	run_recorder
	assert_success
	assert [ ! -e "$state/restarts.tsv" ]
	assert_equal "$(cat "$state/attempt")" "$today boot-a 0"
}

@test "a soft reboot is the same boot with one more soft reboot" {
	run_recorder
	soft_count=1
	run_recorder
	assert_success
	assert_equal "$(cat "$state/restarts.tsv")" "$today"$'\t'"soft"
}

@test "a different boot id is a full reboot" {
	run_recorder
	printf 'boot-b\n' >"$boot"
	run_recorder
	assert_success
	assert_equal "$(cat "$state/restarts.tsv")" "$today"$'\t'"full"
}

@test "an unchanged boot and count restarted nothing" {
	run_recorder
	run_recorder
	assert_success
	assert_equal "$(cat "$state/restarts.tsv")" "$today"$'\t'"none"
}

@test "an unreadable count is refused rather than recorded as a guess" {
	printf '#!/bin/sh\nprintf "many\\n"\n' >"$bin/systemctl"
	chmod +x "$bin/systemctl"
	run_recorder
	assert_failure
	assert_output --partial 'SoftRebootsCount is not a number'
	assert [ ! -e "$state/restarts.tsv" ]
}
