# shellcheck shell=bash
# Dynamic @test registration; loaded after tests/helpers.bash.

# register <description> <command...>: a @test a suite generates in a loop —
# bats only understands a literal `@test`. The tag is read from the file's own
# `# bats file_tags=` line: suites live beside the package they own, so a path
# no longer says which gate runs them. Reading the file is a builtin loop, not a
# subprocess: every test of every file re-runs its registration loops.
register() {
	local line
	tag=lint
	while IFS= read -r line; do
		case $line in
		'# bats file_tags='*)
			tag=${line#*file_tags=}
			tag=${tag%% *}
			break
			;;
		esac
	done <"$BATS_TEST_FILENAME"
	bats_test_function --tags "$tag" --description "$1" -- "${@:2}"
}

# bats identifies a test by its command and arguments, so both must be unique:
# the description travels as an argument for that reason.
bats_skip() { skip "$2"; }

# register_skip <description> <reason>: a test this host cannot run. It is
# reported as skipped rather than omitted, so a closed host gate is visible and
# never mistaken for a proof.
register_skip() { register "$1" bats_skip "$1" "$2"; }
