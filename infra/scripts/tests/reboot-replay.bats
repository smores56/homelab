#!/usr/bin/env bats
# bats file_tags=image
# The golden replay (SDLC #1333, T5): the classifier's routing, frozen over the
# last sixty pushes. The split is derived from the tree, so a deliberate change
# to it moves verdicts -- and an accidental one moves them silently. The replay
# is the tripwire: it holds the same commits and paths to the scopes they had
# when the file was written, and the only way to change the answer is to say so
# with `infra/scripts/check/reboot-replay.sh --write`.
#
#   bats infra/scripts/tests/reboot-replay.bats
load ../../../tests/helpers

checker=infra/scripts/check/reboot-replay.sh
golden=tests/fixtures/reboot-replay.tsv

@test "the frozen routing is what the classifier says today" {
	run "$checker"
	assert_success
	assert_regex "${lines[-1]}" '^reboot-replay: [0-9]+ commits, [0-9]+ path rows, [0-9]+ distinct paths, 0 violations$'
}

@test "the replay freezes sixty pushes of this history" {
	assert [ -r "$golden" ]
	assert_equal "$(commits | wc -l)" 60
	while read -r commit; do
		git cat-file -e "$commit^{commit}" 2>/dev/null ||
			fail "the golden file names $commit, which this history does not have"
	done < <(commits)
}

@test "a boot path reclassified by accident fails the replay" {
	# One row's server verdict flipped is what an accidental split change looks
	# like: the push would publish the other artifact, and nothing else moves.
	local path doctored=$BATS_TEST_TMPDIR/golden.tsv
	path=$(awk -F'\t' '!/^#/ && $1 != "commit" && $2 == "boot" { print $6; exit }' "$golden")
	[[ -n $path ]] || fail 'the golden file has no boot path to flip'
	awk -F'\t' 'BEGIN { OFS = "\t" } !/^#/ && $1 != "commit" && !done && $2 == "boot" {
			$2 = "runtime"
			done = 1
		} { print }' "$golden" >"$doctored"
	run "$checker" --golden "$doctored"
	assert_failure
	assert_output --partial "$path"
	assert_regex "${lines[-1]}" ', [1-9][0-9]* violations$'
}

@test "the golden file documents the one way to refresh it" {
	assert grep -qF 'infra/scripts/check/reboot-replay.sh --write' "$golden"
}

commits() {
	awk -F'\t' '!/^#/ && $1 != "commit" { print $1 }' "$golden" | uniq
}
