#!/usr/bin/env bats
# bats file_tags=image
# Which artifacts an event publishes (SDLC #1333, T2a). The classifier was a
# step body, so the only thing a suite could hold was the YAML text -- and the
# one decision that mattered, "an event that is not a push", went untested until
# the laptop's scheduled extension refresh silently stopped publishing. It is a
# program now, and these are its events: a push range per scope, a rename, a
# dispatch, a schedule, and a push whose range cannot be read.
#
#   bats infra/scripts/tests/classify-push.bats
load ../../../tests/helpers
bats_require_minimum_version 1.5.0

classifier=$repo_root/infra/scripts/classify-push.sh

@test "a push publishes the artifacts its paths can change" {
	run classify push "$base" "$boot_sha" image
	assert_success
	assert_output $'image=true\nsysext=false'
	run classify push "$boot_sha" "$runtime_sha" image
	assert_success
	assert_output $'image=false\nsysext=true'
	run classify push "$runtime_sha" "$docs_sha" image
	assert_success
	assert_output $'image=false\nsysext=false'
	# Both sets, as the classifier puts them: a payload row is the extension's
	# and the manifest itself is compiled into both.
	run classify push "$renamed_sha" "$both_sha" image
	assert_success
	assert_output $'image=true\nsysext=true'
}

@test "a renamed boot file still publishes the image" {
	# The old path is what the published image ships and the new one is outside
	# the COPY, so a diff that reads only the rename target sees nothing. git's
	# rename detection is off for the reason this asserts.
	run classify push "$docs_sha" "$renamed_sha" image
	assert_success
	assert_output $'image=true\nsysext=false'
}

@test "a dispatch and a schedule take the caller's artifact, not a diff" {
	# The laptop's pair refreshes four times a day with no push behind it, and
	# has published nothing since a schedule started being classified as a push.
	for event in workflow_dispatch schedule; do
		run --separate-stderr classify "$event" '' '' sysext
		assert_success
		assert_output $'image=false\nsysext=true'
		run --separate-stderr classify "$event" '' '' image
		assert_success
		assert_output $'image=true\nsysext=false'
	done
}

@test "a push with no usable range publishes both" {
	# A force push and a new branch: the event's before is not a commit this
	# checkout can read. A false negative leaves a host stale, a false positive
	# is one build.
	run --separate-stderr classify push 0000000000000000000000000000000000000000 "$boot_sha" image
	assert_success
	assert_output $'image=true\nsysext=true'
	# checkout points origin/main at the pushed tip, so a merge-base that is the
	# pushed commit is not a range.
	run --separate-stderr classify push "$boot_sha" "$boot_sha" image
	assert_success
	assert_output $'image=true\nsysext=true'
}

@test "an unknown artifact is refused" {
	run --separate-stderr classify schedule '' '' both
	assert_success
	assert_output $'image=true\nsysext=true'
	run --separate-stderr classify schedule '' '' nas
	assert_failure 2
	assert_contains "$stderr" 'classify-push: unknown artifact: nas'
}

# --- fixture ---------------------------------------------------------------

setup() {
	fix=$BATS_TEST_TMPDIR/repo
	mkdir -p "$fix/hosts/server/rootfs/usr/share/homelab/sysext/units" \
		"$fix/hosts/server/rootfs/etc" "$fix/hosts/server/sysext" \
		"$fix/.github/workflows" "$fix/tests"
	printf 'FROM scratch\nCOPY hosts/server/rootfs/ /\nCOPY hosts/server/sysext/payload.tsv /tmp/payload.tsv\n' \
		>"$fix/hosts/server/Containerfile"
	printf 'hosts/server/rootfs/usr/share/homelab/sysext/units/x.container\t/usr/lib/extension-release.d\n' \
		>"$fix/hosts/server/sysext/payload.tsv"
	for wf in publish-server-image publish-server-sysext publish-sysext; do
		printf 'jobs:\n  publish:\n    uses: ./.github/workflows/classify-push.yml\n' \
			>"$fix/.github/workflows/$wf.yml"
	done
	printf 'name: publish-bootc\non:\n  workflow_call:\njobs:\n  publish:\n    name: build, push, sign, verify\n' \
		>"$fix/.github/workflows/publish-bootc.yml"
	printf 'base\n' >"$fix/hosts/server/rootfs/etc/profile"
	printf 'base\n' >"$fix/hosts/server/rootfs/usr/share/homelab/sysext/units/x.container"
	printf 'base\n' >"$fix/tests/gate.sh"
	git -C "$fix" init -q -b main
	git -C "$fix" add -A
	commit 'base'
	base=$(git -C "$fix" rev-parse HEAD)
	printf 'boot\n' >>"$fix/hosts/server/rootfs/etc/profile"
	commit 'boot'
	boot_sha=$(git -C "$fix" rev-parse HEAD)
	printf 'runtime\n' >>"$fix/hosts/server/rootfs/usr/share/homelab/sysext/units/x.container"
	commit 'runtime'
	runtime_sha=$(git -C "$fix" rev-parse HEAD)
	printf 'docs\n' >>"$fix/tests/gate.sh"
	commit 'docs'
	docs_sha=$(git -C "$fix" rev-parse HEAD)
	git -C "$fix" mv hosts/server/rootfs/etc/profile tests/profile
	commit 'rename a boot file out of the image'
	renamed_sha=$(git -C "$fix" rev-parse HEAD)
	# The manifest is compiled into the image and read by the extension's build,
	# so a change to it is both.
	printf 'hotpath\t/usr/lib/hotpath\n' >>"$fix/hosts/server/sysext/payload.tsv"
	commit 'the manifest'
	both_sha=$(git -C "$fix" rev-parse HEAD)
	cd "$fix" || fail 'cannot enter the fixture checkout'
}

commit() {
	git -C "$fix" add -A
	git -C "$fix" -c user.email=a@b -c user.name=t commit -qm "$1"
}

# classify <event> <before> <sha> <artifact>: one run of the program, in the
# fixture checkout, with the environment a caller would give it.
classify() {
	# -u GITHUB_OUTPUT: a step's output file is set for the whole CI job, and the
	# classifier writes there instead of stdout when it sees one. Unset locally,
	# so without this the suite only fails on the runner.
	env -u GITHUB_OUTPUT GITHUB_EVENT_NAME="$1" BEFORE="$2" SHA="$3" ARTIFACT="$4" HOST=server \
		"$classifier"
}
