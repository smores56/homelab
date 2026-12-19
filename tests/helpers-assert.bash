# shellcheck shell=bash
# Generic assertion helpers some suites call; loaded after tests/helpers.bash.

# assert_contains <haystack> <needle>: for output a suite captured itself
# (assert_output reads only `$output`, which `run` fills).
assert_contains() {
	if [[ $1 != *"$2"* ]]; then
		printf 'missing %q in:\n%s\n' "$2" "$1" >&2
		return 1
	fi
}

# count_in <file> <pattern>: how many lines carry the pattern. A file the subject
# never wrote is zero calls, not a reader error.
count_in() {
	local n
	n=$(grep -c -- "$2" "$1" 2>/dev/null) || n=${n:-0}
	printf '%s\n' "${n:-0}"
}

# expect_failure [<detail file>]: the last run failed. The run's own output is
# carried into the failure, or the file it wrote its streams to, so a run that
# failed for a reason the assertion did not expect shows that reason rather than
# only its exit code. `rc` and `out` are what a suite's driver set.
# shellcheck disable=SC2154
expect_failure() {
	((rc != 0)) && return 0
	if [[ -n ${1:-} ]]; then
		cat "$1" >&2 || true
	else
		printf '%s\n' "$out" >&2
	fi
	return 1
}
