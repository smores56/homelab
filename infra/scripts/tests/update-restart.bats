#!/usr/bin/env bats
# bats file_tags=deploy
# What the update window recorded about its restart (SDLC #1334, T2). A soft
# reboot keeps the kernel, so the journal's boot id does not change and the unit
# asking for the restart is killed before it can report anything: the next
# window's boot id and systemd's soft-reboot count are the whole evidence.
#
# The window marks its own end (`after`), and that marker is what keeps a window
# that staged nothing from being charged with a reboot that happened later or a
# soft reboot somebody ran by hand. The answers are `soft`, `full` and `none`,
# and the one it must never give is a guess.
#
#   bats infra/scripts/tests/update-restart.bats
load ../../../tests/helpers

recorder=$repo_root/infra/scripts/update-restart.sh

setup() {
	state=$BATS_TEST_TMPDIR/state
	boot=$BATS_TEST_TMPDIR/boot_id
	bin=$BATS_TEST_TMPDIR/bin
	mkdir -p "$state" "$bin"
	# The kernel's boot id is a UUID, and the recorder refuses anything else.
	printf 'a1b2c3d4-0000-4000-8000-000000000001\n' >"$boot"
	printf '%s\n' '#!/bin/sh' 'printf "%s\n" "${SOFT:-0}"' >"$bin/systemctl"
	chmod +x "$bin/systemctl"
	soft_count=0
}

# run_recorder [<mode>]: one run of the program, with the environment the unit
# gives it and the two files the suite substitutes for /proc and systemctl.
run_recorder() {
	run env UPDATE_RESTART_STATE="$state" UPDATE_RESTART_BOOT_ID="$boot" \
		UPDATE_RESTART_SYSTEMCTL="$bin/systemctl" SOFT="$soft_count" \
		"$recorder" "${1:-before}"
}

stamp_re='^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z'

@test "the first run records what it started in and labels nothing" {
	run_recorder
	assert_success
	assert [ ! -e "$state/restarts.tsv" ]
	assert_regex "$(cat "$state/attempt")" "^$stamp_re a1b2c3d4-0000-4000-8000-000000000001 0$"
}

@test "a soft reboot is the same boot with one more soft reboot" {
	run_recorder
	soft_count=1
	run_recorder
	assert_success
	assert_regex "$(cat "$state/restarts.tsv")" "^$stamp_re"$'\t'"soft$"
}

@test "a different boot id is a full reboot" {
	run_recorder
	printf 'a1b2c3d4-0000-4000-8000-000000000002\n' >"$boot"
	run_recorder
	assert_success
	assert_regex "$(cat "$state/restarts.tsv")" "^$stamp_re"$'\t'"full$"
}

@test "a run that was killed without a restart restarted nothing" {
	run_recorder
	run_recorder
	assert_success
	assert_regex "$(cat "$state/restarts.tsv")" "^$stamp_re"$'\t'"none$"
}

@test "a window that finished is not charged with a later reboot" {
	# The marker is the difference between "nothing restarted" and "this window
	# restarted": a finished window that staged nothing would otherwise take the
	# blame for a maintenance reboot, or for a soft reboot run by hand.
	run_recorder
	run_recorder after
	soft_count=2
	printf 'a1b2c3d4-0000-4000-8000-000000000002\n' >"$boot"
	run_recorder
	assert_success
	assert_regex "$(cat "$state/restarts.tsv")" "^$stamp_re"$'\t'"none$"
}

@test "a torn or corrupt record is dropped and healed, not compared" {
	printf '2026-13-40T00:00:00Z a1b2c3d4-0000-4000-8000-000000000001 jelly\n' >"$state/attempt"
	run_recorder
	assert_success
	assert [ ! -e "$state/restarts.tsv" ]
	assert_regex "$(cat "$state/attempt")" "^$stamp_re a1b2c3d4-0000-4000-8000-000000000001 0$"
}

@test "an unreadable count is refused rather than recorded as a guess" {
	printf '%s\n' '#!/bin/sh' 'printf "many\n"' >"$bin/systemctl"
	chmod +x "$bin/systemctl"
	run_recorder
	assert_failure
	assert_output --partial 'SoftRebootsCount is not a number'
	assert [ ! -e "$state/restarts.tsv" ]
}

@test "both images install the recorder, and the unit marks its own end" {
	# The edge names the binary in a chmod line whether or not anything copies it,
	# which is how a missing COPY becomes a failed build rather than a failed
	# record.
	for host in server edge; do
		grep -qF 'infra/scripts/update-restart.sh' "hosts/$host/Containerfile" ||
			fail "hosts/$host/Containerfile does not install the recorder"
	done
	grep -qF 'ExecStartPost=-/usr/libexec/update-restart after' \
		units/platform/state/systemd/units/image-update.service.in ||
		fail "the unit does not mark the window finished"
	# The restart this recorder labels sends SIGTERM to a oneshot, which only
	# counts as success because the unit names it.
	grep -qxF 'SuccessExitStatus=SIGTERM' \
		units/platform/state/systemd/units/image-update.service.in ||
		fail "the expected restart would mark the unit failed"
}

@test "an unknown mode is refused" {
	run_recorder during
	assert_failure
	assert_output --partial 'unknown mode: during'
}
