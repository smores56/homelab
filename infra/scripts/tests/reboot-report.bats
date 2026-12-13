#!/usr/bin/env bats
# bats file_tags=image
# The reboot report (SDLC #1333, T4): an image publish that no boot path
# justified is a reboot spent for a change that cannot affect what boots, and a
# reboot nobody counts is one nobody can budget. The report reads the image
# workflow's push runs on `main` and classifies each run's push range with the
# same classifier that routes the trigger.
#
# The fixture is a throwaway checkout holding only what the classifier reads (a
# Containerfile, a payload row, the caller), with one commit per scope, and a
# `gh` on PATH that answers from the same fixture: a run list, the publish job's
# state per run, and issue state that the script's own create/edit/close mutate.
#
#   bats infra/scripts/tests/reboot-report.bats
load ../../../tests/helpers

report=$repo_root/infra/scripts/reboot-report.sh

@test "the publishes with no boot path are the ones that changed none" {
	run "$report" --since "$today" --host server
	assert_success
	assert_output --partial 'reboot-report: 4 publish(es), 2 with no boot path'
	# The runtime-only commit changed a payload row, which the image prunes back
	# out: it published, and nothing it changed could boot.
	assert_output --partial "${runtime_sha:0:8}"$'\t'"$today"$'\tserver\t-\tunknown\t'
	# A dispatch is a publish the classifier never sees, and this one changed
	# docs only: it is a row, and it has no boot path.
	assert_output --partial "${neither_sha:0:8}"$'\t'"$today"$'\tserver\t-\tunknown\t'
	# The boot publish names the path that justified it.
	assert_output --partial "${boot_sha:0:8}"$'\t'"$today"$'\tserver\thosts/server/rootfs/etc/profile\tunknown\t'
	# A run whose job was skipped, and one that failed, published nothing.
	refute_output --partial '/runs/101'
	refute_output --partial '/runs/109'
	assert_output --partial $'commit\tdate\thost\tboot path\trestart\trun'
}

@test "--json is the same rows with the boot paths as a list" {
	# stdout is the JSON a consumer parses; the summary is on stderr.
	"$report" --since "$today" --host server --json \
		>"$BATS_TEST_TMPDIR/rows.json" 2>"$BATS_TEST_TMPDIR/summary"
	assert_equal "$(jq 'length' "$BATS_TEST_TMPDIR/rows.json")" 4
	assert_equal "$(jq '[.[] | select(.boot == [])] | length' "$BATS_TEST_TMPDIR/rows.json")" 2
	assert_equal "$(jq -r '[.[] | select(.sha == "'"$neither_sha"'")] | length' "$BATS_TEST_TMPDIR/rows.json")" 1
	assert_equal "$(jq -r '[.[] | select(.sha == "'"$boot_sha"'")][0].boot | join(",")' "$BATS_TEST_TMPDIR/rows.json")" \
		'hosts/server/rootfs/etc/profile'
	assert_equal "$(jq -r '[.[] | select(.sha == "'"$runtime_sha"'")][0].runtime | join(",")' "$BATS_TEST_TMPDIR/rows.json")" \
		'hosts/server/rootfs/usr/share/homelab/sysext/units/x.container'
	assert grep -qF '2 with no boot path' "$BATS_TEST_TMPDIR/summary"
}

@test "one issue per offending week, and a rerun edits rather than duplicates" {
	run "$report" --ensure-issue --since "$today" --host server
	assert_success
	assert_equal "$(count_in "$fix/calls" '^issue create')" 1
	run "$report" --ensure-issue --since "$today" --host server
	assert_success
	assert_equal "$(count_in "$fix/calls" '^issue create')" 1
	assert_equal "$(count_in "$fix/calls" '^issue edit')" 1
	assert_equal "$(jq 'length' "$fix/issues.json")" 1
	assert_equal "$(jq -r '.[0].title' "$fix/issues.json")" \
		"Reboot budget: image published with no boot path (week of $monday)"
	assert grep -qF "${runtime_sha:0:8}" <<<"$(jq -r '.[0].body' "$fix/issues.json")"
	assert grep -qF "${neither_sha:0:8}" <<<"$(jq -r '.[0].body' "$fix/issues.json")"
}

@test "an issue this run did not open is not rewritten" {
	# A title is not ownership: the same title opened by another author is
	# somebody else's issue, and rewriting it would hand the report to them.
	jq -n --arg t "Reboot budget: image published with no boot path (week of $monday)" \
		'[{number: 7, title: $t, author: {login: "someone-else"}, body: "theirs"}]' \
		>"$fix/issues.json"
	run "$report" --ensure-issue --since "$today" --host server
	assert_success
	assert_equal "$(count_in "$fix/calls" '^issue edit')" 0
	assert_equal "$(count_in "$fix/calls" '^issue close')" 0
	assert_equal "$(jq -r '[.[] | select(.number == 7)][0].body' "$fix/issues.json")" theirs
	assert_equal "$(count_in "$fix/calls" '^issue create')" 1
}

@test "the host's restart record names the restart, and its absence is unknown" {
	# The publishes are timestamped 09:00Z; a window that ran before them is not
	# evidence about them, and a window that ran after is.
	restart=$BATS_TEST_TMPDIR/restarts.tsv
	printf '%sT09:00:00Z\tsoft\n' "$today" >"$restart"
	run "$report" --since "$today" --host server --restarts "$restart"
	assert_success
	assert_output --partial $'hosts/server/rootfs/etc/profile\tsoft\t'
	refute_output --partial $'\tunknown\t'

	printf '%sT09:00:00Z\tfull\n' "$today" >"$restart"
	run "$report" --since "$today" --host server --restarts "$restart"
	assert_success
	assert_output --partial $'hosts/server/rootfs/etc/profile\tfull\t'

	# A window that restarted nothing is not a restart, and one that ran before
	# the publish is not evidence about it: unknown, not a guess.
	printf '%sT09:00:00Z\tnone\n2020-01-01T08:00:00Z\tfull\n' "$today" >"$restart"
	run "$report" --since "$today" --host server --restarts "$restart"
	assert_success
	assert_output --partial $'hosts/server/rootfs/etc/profile\tunknown\t'

	# The record is one host's, so one dump cannot label four hosts' rows.
	run "$report" --since "$today" --restarts "$restart"
	assert_failure 2
	assert_output --partial 'names one host'
}

@test "a window in the future is refused" {
	run "$report" --since 2099-01-01 --host server
	assert_failure 2
	assert_output --partial 'is in the future'
}

@test "the next clean week closes the issue instead of opening another" {
	run "$report" --ensure-issue --since "$today" --host server
	assert_success
	assert_equal "$(count_in "$fix/calls" '^issue create')" 1
	# Only boot publishes in the window: the week is observed and clean.
	write_runs clean
	run "$report" --ensure-issue --since "$today" --host server
	assert_success
	assert_equal "$(count_in "$fix/calls" '^issue create')" 1
	assert_equal "$(count_in "$fix/calls" '^issue close')" 1
	assert_equal "$(jq 'length' "$fix/issues.json")" 0
}

@test "a weekly workflow runs the report and owns its issue" {
	cd "$repo_root" || fail 'cannot enter the checkout'
	wf=.github/workflows/reboot-report.yml
	assert [ -r "$wf" ]
	assert grep -qF 'infra/scripts/reboot-report.sh --ensure-issue' "$wf"
	assert grep -qF 'issues: write' "$wf"
	assert grep -qF 'cron:' "$wf"
	assert grep -qF 'fetch-depth: 0' "$wf"
}

# --- fixture ---------------------------------------------------------------

setup() {
	fix=$BATS_TEST_TMPDIR/gh
	mkdir -p "$fix" "$BATS_TEST_TMPDIR/bin"
	today=$(date -u +%F)
	dow=$(date -u -d "$today" +%u)
	monday=$(date -u -d "$today -$((dow - 1)) days" +%F)
	repo=$fix/repo
	make_repo
	write_runs full
	printf '[]\n' >"$fix/issues.json"
	: >"$fix/calls"
	stub_gh
	export GH_FIXTURES=$fix
	export PATH=$BATS_TEST_TMPDIR/bin:$PATH
	cd "$repo" || fail 'cannot enter the fixture checkout'
}

make_repo() {
	n=0
	mkdir -p "$repo/hosts/server/rootfs/etc" \
		"$repo/hosts/server/rootfs/usr/share/homelab/sysext/units" \
		"$repo/hosts/server/sysext" \
		"$repo/.github/workflows" "$repo/tests"
	printf 'FROM scratch\nCOPY hosts/server/rootfs/ /\nCOPY hosts/server/sysext/payload.tsv /tmp/payload.tsv\n' \
		>"$repo/hosts/server/Containerfile"
	printf 'hosts/server/rootfs/usr/share/homelab/sysext/units/x.container\t/usr/lib/extension-release.d\n' \
		>"$repo/hosts/server/sysext/payload.tsv"
	# The caller must delegate to the classifier, and a host with a payload has
	# both a caller and the shared definition for its extension.
	for wf in publish-server-image publish-server-sysext publish-sysext; do
		printf 'jobs:\n  publish:\n    uses: ./.github/workflows/classify-push.yml\n' \
			>"$repo/.github/workflows/$wf.yml"
	done
	# `gh run view` names a reusable workflow's job after this definition, so the
	# fixture's job states carry that name and not the caller's key.
	printf 'name: publish-bootc\non:\n  workflow_call:\njobs:\n  publish:\n    name: build, push, sign, verify\n' \
		>"$repo/.github/workflows/publish-bootc.yml"
	for file in hosts/server/rootfs/etc/profile \
		hosts/server/rootfs/usr/share/homelab/sysext/units/x.container tests/gate.sh; do
		printf 'base\n' >"$repo/$file"
	done
	git -C "$repo" init -q -b main
	git -C "$repo" add -A
	git -C "$repo" -c user.email=a@b -c user.name=t commit -qm base
	neither_sha=$(commit_change tests/gate.sh)
	boot_sha=$(commit_change hosts/server/rootfs/etc/profile)
	runtime_sha=$(commit_change hosts/server/rootfs/usr/share/homelab/sysext/units/x.container)
	both_sha=$(commit_change hosts/server/rootfs/etc/profile \
		hosts/server/rootfs/usr/share/homelab/sysext/units/x.container)
}

commit_change() {
	n=$((n + 1))
	for file in "$@"; do printf 'change %d\n' "$n" >>"$repo/$file"; done
	git -C "$repo" add -A
	git -C "$repo" -c user.email=a@b -c user.name=t commit -qm "change $n"
	git -C "$repo" rev-parse HEAD
}

# write_runs full|clean: the run list and each run's publish job state. `full`
# seeds every shape the report must decide -- a skipped publish, a failure, a
# rerun of a commit that already succeeded, a dispatch -- over one offender.
write_runs() {
	local at="$today"T09:00:00Z entries=()
	entries+=("$(run_entry 101 "$both_sha" 1 success "$at")")
	entries+=("$(run_entry 102 "$boot_sha" 1 success "$at")")
	entries+=("$(run_entry 108 "$boot_sha" 2 success "$at")")
	entries+=("$(run_entry 109 "$both_sha" 1 failure "$at")")
	entries+=("$(run_entry 105 "$both_sha" 2 success "$at")")
	if [[ $1 == full ]]; then
		entries+=("$(run_entry 103 "$runtime_sha" 1 success "$at")")
		entries+=("$(run_entry 106 "$neither_sha" 1 success "$at" workflow_dispatch)")
	fi
	printf '%s\n' "${entries[@]}" | jq -s '.' >"$fix/run-list.json"
	for pair in 101:skipped 102:success 103:success 105:success 106:success \
		108:success 109:failure; do
		# `gh` names the job after the definition, sometimes behind the
		# caller's key; both shapes are real and both are seeded.
		name='build, push, sign, verify'
		case ${pair%%:*} in
			101 | 105) name="publish / $name" ;;
		esac
		printf '{"jobs":[{"name":"classify","conclusion":"success"},{"name":"%s","conclusion":"%s"}]}\n' \
			"$name" "${pair#*:}" >"$fix/jobs-${pair%%:*}.json"
	done
}

run_entry() {
	jq -nc --argjson id "$1" --arg sha "$2" --argjson attempt "$3" \
		--arg conclusion "$4" --arg at "$5" --arg event "${6:-push}" \
		'{attempt: $attempt, conclusion: $conclusion, createdAt: $at,
		  databaseId: $id, event: $event, headSha: $sha,
		  url: ("https://example.invalid/runs/" + ($id | tostring))}'
}

# stub_gh: the calls the report makes, answered from the fixture. The issue
# calls mutate the fixture's issue list, so a rerun sees what the last one did.
stub_gh() {
	cat >"$BATS_TEST_TMPDIR/bin/gh" <<'STUB'
#!/usr/bin/env bash
set -uo pipefail
dir=${GH_FIXTURES:?}
printf '%s\n' "$*" >>"$dir/calls"
cmd=${1:-} sub=${2:-}
(($# >= 2)) && shift 2
case $cmd-$sub in
	api-user) printf '%s\n' "${GH_ACTOR:-stub-actor}" ;;
	run-list) cat "$dir/run-list.json" ;;
	run-view) cat "$dir/jobs-$1.json" ;;
	issue-list) cat "$dir/issues.json" ;;
	issue-create)
		title='' body=''
		while (($#)); do
			case $1 in
				--title) title=$2; shift 2 ;;
				--body-file) body=$(cat "$2"); shift 2 ;;
				--body) body=$2; shift 2 ;;
				*) shift ;;
			esac
		done
		num=$(jq 'length + 1' "$dir/issues.json")
		jq --arg t "$title" --arg b "$body" --argjson n "$num" \
			--arg a "${GH_ACTOR:-stub-actor}" \
			'. + [{number: $n, title: $t, body: $b, author: {login: $a}}]' \
			"$dir/issues.json" >"$dir/issues.new"
		mv "$dir/issues.new" "$dir/issues.json"
		printf 'https://example.invalid/issues/%s\n' "$num"
		;;
	issue-edit)
		num=$1 body='' title=''
		while (($#)); do
			case $1 in
				--body-file) body=$(cat "$2"); shift 2 ;;
				--body) body=$2; shift 2 ;;
				*) shift ;;
			esac
		done
		jq --argjson n "$num" --arg b "$body" \
			'map(if .number == $n then .body = $b else . end)' \
			"$dir/issues.json" >"$dir/issues.new"
		mv "$dir/issues.new" "$dir/issues.json"
		;;
	issue-close)
		num=$1
		jq --argjson n "$num" 'map(select(.number != $n))' "$dir/issues.json" >"$dir/issues.new"
		mv "$dir/issues.new" "$dir/issues.json"
		;;
	*)
		printf 'gh stub: unhandled: %s %s\n' "$cmd" "$sub" >&2
		exit 2
		;;
esac
STUB
	chmod +x "$BATS_TEST_TMPDIR/bin/gh"
}
