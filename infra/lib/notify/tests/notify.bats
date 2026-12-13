#!/usr/bin/env bats
# bats file_tags=secrets
# The declaration check behind SDLC #1220: a check nobody declared, a check whose
# pinger is gone, and a host told to page a check that does not exist all fail the
# pull request instead of aging red in a dashboard.
#
#   bats infra/lib/notify/tests/notify.bats
load ../../../../tests/helpers

checker=infra/scripts/check/notify.sh
repo_root=$BATS_TEST_DIRNAME/../../../..

setup() {
	work=$BATS_TEST_TMPDIR/repo
	fixture "$work"
}

# The rules only read these files, so the fixture carries those and nothing else:
# a check that needs the whole tree to run is a check people stop running.
fixture() { # <dir>
	local dir=$1
	mkdir -p "$dir/infra/lib/notify" "$dir/infra/lib/hosts.d" "$dir/infra/lib/shell" "$dir/infra/scripts/lib" "$dir/infra/scripts/check" \
		"$dir/hosts/server/scripts" "$dir/hosts/server/rootfs/usr/share/homelab" \
		"$dir/hosts/edge" "$dir/secrets" "$dir/docs" "$dir/.github/workflows"
	cp "$repo_root/infra/lib/notify/checks.tsv" "$dir/infra/lib/notify/"
	cp "$repo_root/infra/lib/shell/tsv.bash" "$dir/infra/lib/shell/"
	cp "$repo_root/infra/lib/hosts.d/"*.env "$dir/infra/lib/hosts.d/"
	cp "$repo_root/infra/scripts/lib/notify.sh" "$dir/infra/scripts/lib/"
	cp "$repo_root/infra/scripts/secrets-bundles.json" "$dir/infra/scripts/"
	cp "$repo_root/infra/scripts/check/notify.sh" "$repo_root/infra/scripts/check/lib.sh" "$dir/infra/scripts/check/"
	cp "$repo_root/hosts/server/scripts/restic-verify.sh" "$repo_root/hosts/server/scripts/data-health.sh" "$dir/hosts/server/scripts/"
	cp "$repo_root/hosts/server/rootfs/usr/share/homelab/secrets.manifest" \
		"$dir/hosts/server/rootfs/usr/share/homelab/"
	cp "$repo_root/.github/workflows/verify-fleet.yml" "$dir/.github/workflows/"
	cp "$repo_root/secrets/index.json" "$dir/secrets/"
	cp "$repo_root/docs/secrets.md" "$dir/docs/"
}

run_checker() { # <dir>
	bash "$1/infra/scripts/check/notify.sh"
}

mutation_fails() { # <fragment> <mutation...>
	local fragment=$1 dir=$BATS_TEST_TMPDIR/mutated
	shift
	rm -rf "$dir"
	fixture "$dir"
	(cd "$dir" && "$@")
	run run_checker "$dir"
	assert_failure
	assert_output --partial "$fragment"
}

@test "the tree as it stands passes" {
	run run_checker "$repo_root"
	assert_success
	assert_output --partial "0 problems"
}

@test "the fixture passes: the check reads these files and no others" {
	run run_checker "$work"
	assert_success
	assert_output --partial "0 problems"
}

# A task worktree lives inside the checkout and carries the same files: a
# retired identifier deleted on this branch still reads as present in the other
# checkout, so the check must not walk into it.
@test "a worktree inside the checkout is not part of the tree" {
	mkdir -p "$work/.worktrees/ghost"
	printf 'restic-ping-url\n' >"$work/.worktrees/ghost/deploy-ping-url.md"
	printf 'notify_ping ghost-check success\n' >"$work/.worktrees/ghost/other.sh"
	run run_checker "$work"
	assert_success
	assert_output --partial "0 problems"
}

@test "a call site naming an undeclared check fails" {
	mutation_fails 'every pinger names a declared check' \
		sed -i 's/notify_ping smortress-data success/notify_ping ghost-check success/' \
		hosts/server/scripts/data-health.sh
}

@test "a host told to page an undeclared check fails" {
	mutation_fails 'every host pages a declared check' \
		sed -i 's/^PLANE_PING_KEY=.*/PLANE_PING_KEY=ghost-check/' infra/lib/hosts.d/edge.env
}

@test "a declaration whose pinger never names it fails" {
	mutation_fails 'every declared check has a pinger' \
		sed -i 's/notify_ping smortress-restic/notify_ping other-check/' \
		hosts/server/scripts/restic-verify.sh
}

@test "a declaration whose pinger is gone fails" {
	mutation_fails 'every declared check has a pinger' \
		rm hosts/server/scripts/restic-verify.sh
}

@test "a pinger that only mentions the check in a comment fails" {
	mutation_fails 'never calls notify_ping' \
		sed -i 's/^\( *\)notify_ping smortress-data/\1# notify_ping smortress-data/' \
		hosts/server/scripts/data-health.sh
}

@test "a check that lost its second transport fails" {
	mutation_fails 'every check has a second transport' \
		sed -i 's/pushover:high,email/pushover:high/' infra/lib/notify/checks.tsv
}

@test "an unknown integration fails" {
	mutation_fails 'the declaration parses' \
		sed -i 's/pushover:high,email/pushover:loud,email/' infra/lib/notify/checks.tsv
}

@test "a period that is not a duration fails" {
	mutation_fails 'the declaration parses' \
		sh -c 'awk -F"\t" "BEGIN{OFS=\"\t\"} \$1==\"smortress-deploy\"{\$2=\"every-five-minutes\"} {print}" infra/lib/notify/checks.tsv >t && mv t infra/lib/notify/checks.tsv'
}

@test "one check declared twice fails" {
	mutation_fails 'the declaration parses' \
		sh -c 'grep "^smoresnet-fleet" infra/lib/notify/checks.tsv >t && cat t >>infra/lib/notify/checks.tsv'
}

@test "a retired identifier cannot come back" {
	mutation_fails 'no retired identifier survives' \
		sh -c 'printf "# FLEET_PING_URL\n" >>.github/workflows/verify-fleet.yml'
}

@test "a document the manifest does not stage fails" {
	mutation_fails 'the document is declared' \
		sed -i '/notifications\.yaml/d' \
		hosts/server/rootfs/usr/share/homelab/secrets.manifest
}

@test "the checker exits non-zero when the declaration is missing" {
	rm -rf "$work"
	fixture "$work"
	rm "$work/infra/lib/notify/checks.tsv"
	run run_checker "$work"
	assert_failure
	assert_output --partial "the declaration exists"
}
