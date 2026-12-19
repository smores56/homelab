#!/usr/bin/env bats
# bats file_tags=image
# The boot-inputs hash (SDLC #1333, T3): the push step compares the label on
# `:latest` with the inputs this checkout would build, and leaves the tag alone
# when they are the same. The hash is the classifier's boot set, not a second
# list.
#
#   bats infra/scripts/tests/boot-inputs.bats
load ../../../tests/helpers

checker=infra/scripts/boot-inputs.sh

@test "the hash is deterministic and the resolved base is an input" {
	run "$checker" --host server --base sha256:aaa
	assert_success
	first=$output
	run "$checker" --host server --base sha256:aaa
	assert_success
	assert_equal "$output" "$first"
	run "$checker" --host server --base sha256:bbb
	assert_success
	[[ $output != "$first" ]] || fail "the base digest did not change the hash"
	# A build argument resolved at build time is part of the image's bytes: the
	# PAM module's tag comes from another repository, so a new release changes
	# nothing tracked and must still move the label.
	run "$checker" --host server --base sha256:aaa --arg PAM_RSSH_VERSION=pam_rssh-v0.3.2
	assert_success
	other=$output
	[[ $other != "$first" ]] || fail "a resolved build argument did not change the hash"
	run "$checker" --host server --base sha256:aaa --arg PAM_RSSH_VERSION=pam_rssh-v0.3.3
	assert_success
	[[ $output != "$other" ]] || fail "a different argument value did not change the hash"
}

@test "the listed inputs are the boot set, not the runtime or application tree" {
	run "$checker" --host server --list
	assert_success
	assert_output --partial 'hosts/server/Containerfile'
	assert_output --partial 'hosts/server/units/systemd/sops-decrypt.service'
	assert_output --partial 'units/platform/state/pins.env'
	refute_output --partial 'infra/lib/python/'
	# The set is the classifier's answer, not a matcher of this program's own:
	# a path it calls neither is absent from the hash.
	refute_output --partial 'infra/scripts/check/publish-scope.sh'
}

@test "a symlink input is hashed by its target, not followed" {
	# The laptop rootfs ships /etc/umbriel/config.toml as an absolute symlink
	# into the image's /usr. In a checkout that target is dangling, so
	# following the link fails; the link target string is the image input.
	run "$checker" --host laptop --base sha256:aaa --list
	assert_success
	assert_output --partial 'hosts/laptop/rootfs/etc/umbriel/config.toml'
	run "$checker" --host laptop --base sha256:aaa
	assert_success
	[[ $output =~ ^[0-9a-f]{64}$ ]] || fail "the hash is not a sha256"
}

@test "the image carries the label and the push compares it" {
	# The build labels the image from the same script, and the push step reads
	# the label through the registry login it already has.
	grep -qF 'org.smores.boot-inputs' infra/scripts/build-image.sh ||
		fail "the build does not label the image"
	grep -qF 'BOOT_INPUTS: ${{ steps.build.outputs.boot-inputs }}' \
		.github/workflows/publish-bootc.yml || fail "the push step has no hash"
	grep -qF 'boot inputs unchanged' .github/workflows/publish-bootc.yml ||
		fail "the push step does not skip an unchanged tag"
	# An unchanged label is not a signed tag: an attempt that pushed and then
	# failed before signing leaves the same label, so the digest already on the
	# tag goes to the sign step and a rerun repairs it.
	[[ $(grep -c 'echo "digest=' .github/workflows/publish-bootc.yml) == 2 ]] ||
		fail "the unchanged branch does not hand the tag's digest to the sign step"
}
